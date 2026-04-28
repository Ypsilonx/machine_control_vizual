/**
 * @module api
 * @description WebSocket připojení, REST volání a reconnect logika.
 * Tento modul je jediný který komunikuje se serverem — žádný jiný modul nesmí volat fetch přímo.
 */

const API_BASE = '';  // relativní URL — server servíruje frontend i API
const WS_URL = `ws://${location.host}/ws`;

const RECONNECT_DELAY_MS = 3000;
const RECONNECT_MAX_DELAY_MS = 30000;
const SAVE_POSITION_DEBOUNCE_MS = 600;

/** @type {WebSocket|null} */
let _ws = null;
let _reconnectDelay = RECONNECT_DELAY_MS;
let _reconnectTimer = null;

/**
 * @typedef {Object} ApiCallbacks
 * @property {function(Object): void} onStatusUpdate - Volá se při každé WS zprávě typu status_update.
 * @property {function(): void} onConnected    - Volá se při úspěšném připojení WS.
 * @property {function(): void} onDisconnected - Volá se při výpadku WS.
 */

/** @type {ApiCallbacks|null} */
let _callbacks = null;

// -------------------------------------------------------------------------
// WebSocket
// -------------------------------------------------------------------------

/**
 * Inicializuje WebSocket připojení a nastaví handlery.
 * Automaticky se reconnectuje při výpadku.
 *
 * @param {ApiCallbacks} callbacks
 * @returns {void}
 */
export function initWebSocket(callbacks) {
    _callbacks = callbacks;
    _connect();
}

function _connect() {
    if (_ws) {
        _ws.onclose = null;  // Zamezí vícenásobnému reconnectu
        _ws.close();
    }

    _ws = new WebSocket(WS_URL);

    _ws.onopen = () => {
        _reconnectDelay = RECONNECT_DELAY_MS;
        if (_reconnectTimer) {
            clearTimeout(_reconnectTimer);
            _reconnectTimer = null;
        }
        _callbacks?.onConnected();
    };

    _ws.onmessage = (event) => {
        let msg;
        try {
            msg = JSON.parse(event.data);
        } catch {
            // Poškozená zpráva — ignorujeme, nepadáme
            return;
        }
        if (msg.type === 'status_update' && msg.data) {
            _callbacks?.onStatusUpdate(msg.data);
        }
    };

    _ws.onclose = () => {
        _callbacks?.onDisconnected();
        _scheduleReconnect();
    };

    _ws.onerror = () => {
        // onerror je vždy následováno onclose — stačí reagovat tam
    };
}

function _scheduleReconnect() {
    if (_reconnectTimer) return;
    _reconnectTimer = setTimeout(() => {
        _reconnectTimer = null;
        _connect();
    }, _reconnectDelay);

    // Exponential backoff — max 30s
    _reconnectDelay = Math.min(_reconnectDelay * 1.5, RECONNECT_MAX_DELAY_MS);
}

// -------------------------------------------------------------------------
// REST API
// -------------------------------------------------------------------------

/**
 * Načte kompletní snapshot všech strojů z REST API.
 *
 * @returns {Promise<Array>} Pole strojů nebo prázdné pole při chybě.
 */
export async function fetchMachines() {
    try {
        const response = await fetch(`${API_BASE}/api/machines`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const body = await response.json();
        return body.data ?? [];
    } catch (err) {
        console.error('[api] fetchMachines selhal:', err);
        return [];
    }
}

/**
 * Resetuje stroj ze stavu FAULT do STOPPED.
 *
 * @param {string} machineId
 * @param {string} [note='Reset operátorem']
 * @returns {Promise<boolean>} True pokud reset proběhl úspěšně.
 */
export async function resetFault(machineId, note = 'Reset operátorem') {
    try {
        const response = await fetch(
            `${API_BASE}/api/machines/${encodeURIComponent(machineId)}/reset-fault`,
            {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ note }),
            }
        );
        return response.ok;
    } catch (err) {
        console.error('[api] resetFault selhal:', err);
        return false;
    }
}

// -------------------------------------------------------------------------
// Ukládání pozice — debounced aby nevznikal flood při rychlém tažení
// -------------------------------------------------------------------------

/** @type {Map<string, ReturnType<typeof setTimeout>>} */
const _positionTimers = new Map();

/**
 * Uloží pozici stroje na server s debouncingem.
 * Rychlé opakované volání (při drag) pošle jen finální pozici.
 *
 * @param {string} machineId
 * @param {number} posX - Procenta šířky mapy (0–100).
 * @param {number} posY - Procenta výšky mapy (0–100).
 * @returns {void}
 */
export function savePosition(machineId, posX, posY) {
    if (_positionTimers.has(machineId)) {
        clearTimeout(_positionTimers.get(machineId));
    }

    const timer = setTimeout(async () => {
        _positionTimers.delete(machineId);
        try {
            await fetch(
                `${API_BASE}/api/machines/${encodeURIComponent(machineId)}/position`,
                {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ pos_x: posX, pos_y: posY }),
                }
            );
        } catch (err) {
            console.error('[api] savePosition selhal pro', machineId, err);
        }
    }, SAVE_POSITION_DEBOUNCE_MS);

    _positionTimers.set(machineId, timer);
}

/**
 * Načte historii testovacích běhů pro jeden kanál stanice.
 *
 * @param {string} machineId - ID stanice.
 * @param {string} channelId - ID kanálu.
 * @returns {Promise<Array>} Pole běhů od nejnovějšího, nebo prázdné pole při chybě.
 */
export async function fetchChannelRuns(machineId, channelId) {
    try {
        const response = await fetch(
            `${API_BASE}/api/machines/${encodeURIComponent(machineId)}/channels/${encodeURIComponent(channelId)}/runs`
        );
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const body = await response.json();
        return body.data?.runs ?? [];
    } catch (err) {
        console.error('[api] fetchChannelRuns selhal:', err);
        return [];
    }
}

/**
 * Načte globální přehled testovacích běhů přes všechny stanice — pro pohled Historie.
 *
 * @param {string|null} [machineId=null] - Filtrovat na konkrétní stanici (null = vše).
 * @param {number} [limit=50]            - Počet záznamů na stránku.
 * @param {number} [offset=0]            - Přeskočit prvních N záznamů (stránkování).
 * @returns {Promise<{runs: Array, total: number, limit: number, offset: number}>}
 *   Objekt s poli runs a celkovým počtem pro stránkování. Při chybě vrátí prázdné runs.
 */
export async function fetchAllRuns(machineId = null, limit = 50, offset = 0) {
    try {
        const params = new URLSearchParams({ limit, offset });
        if (machineId) params.set('machine_id', machineId);
        const response = await fetch(`${API_BASE}/api/runs?${params}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const body = await response.json();
        return body.data ?? { runs: [], total: 0, limit, offset };
    } catch (err) {
        console.error('[api] fetchAllRuns selhal:', err);
        return { runs: [], total: 0, limit, offset };
    }
}
