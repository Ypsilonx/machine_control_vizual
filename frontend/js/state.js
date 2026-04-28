/**
 * @module state
 * @description Lokální stav aplikace — data strojů, filtrování, správa in-memory snapshotu.
 * Tento modul je jediný zdroj pravdy pro UI. Ostatní moduly čtou stav odtud.
 * Data sem přicházejí z api.js (REST snapshot + WebSocket updaty).
 */

/**
 * @typedef {{
 *   channel_id: string,
 *   status: string,
 *   dut_name: string|null,
 *   project_number: string|null,
 *   cycle_count: number,
 *   cycle_target: number|null,
 *   progress_pct: number|null,
 *   eta_seconds: number|null
 * }} ChannelData
 */

/**
 * @typedef {{
 *   id: string,
 *   display_name: string,
 *   station_status: string,
 *   note: string|null,
 *   state_since: string|null,
 *   last_seen: string|null,
 *   pos_x: number|null,
 *   pos_y: number|null,
 *   channels: ChannelData[]
 * }} MachineData
 */

/**
 * In-memory mapa strojů. Klíč = machine_id.
 * @type {Map<string, MachineData>}
 */
const _machines = new Map();

/**
 * Výchozí rozložení stanic na mapě (% plochy) — použije se pokud DB nemá uloženou pozici.
 * Hodnoty jsou rozmístěny tak, aby stanice začínaly ve svých zónách.
 * @type {Object.<string, {x: number, y: number}>}
 */
const DEFAULT_POSITIONS = {
    'zkusobna-st01': { x: 8,  y: 14 },
    'zkusobna-st02': { x: 22, y: 14 },
    'zkusobna-st03': { x: 36, y: 14 },
    'zkusobna-st04': { x: 8,  y: 32 },
    'zkusobna-st05': { x: 22, y: 32 },
    'zkusobna-st06': { x: 36, y: 32 },
    'zkusobna-st07': { x: 58, y: 14 },
    'zkusobna-st08': { x: 72, y: 14 },
    'zkusobna-st09': { x: 58, y: 32 },
    'zkusobna-st10': { x: 72, y: 32 },
};

/**
 * Nahraje kompletní snapshot strojů do lokálního stavu.
 *
 * @param {MachineData[]} machines - Pole strojů z REST API.
 * @returns {void}
 */
export function loadSnapshot(machines) {
    _machines.clear();
    for (const machine of machines) {
        // REST API vrací pole 'state' (název DB sloupce) — normalizujeme na 'station_status'
        if (machine.state !== undefined && machine.station_status === undefined) {
            machine.station_status = machine.state;
            delete machine.state;
        }
        machine.channels = machine.channels ?? [];

        // Pokud DB nemá uloženou pozici, použij výchozí
        if (machine.pos_x == null || machine.pos_y == null) {
            const def = DEFAULT_POSITIONS[machine.id];
            if (def) {
                machine.pos_x = def.x;
                machine.pos_y = def.y;
            } else {
                machine.pos_x = 50;
                machine.pos_y = 50;
            }
        }
        _machines.set(machine.id, machine);
    }
}

/**
 * Aktualizuje stav jedné stanice (přijato přes WebSocket).
 * Zachovává pos_x/pos_y — WebSocket payload je neobsahuje.
 *
 * @param {{ machine_id: string, station_status: string, note: string|null, state_since: string, timestamp: string, channels: ChannelData[] }} wsPayload
 * @returns {MachineData|null} Aktualizovaná stanice nebo null pokud není známa.
 */
export function applyStatusUpdate(wsPayload) {
    const machine = _machines.get(wsPayload.machine_id);
    if (!machine) return null;

    machine.station_status = wsPayload.station_status;
    machine.note           = wsPayload.note;
    machine.state_since    = wsPayload.state_since;
    machine.last_seen      = wsPayload.timestamp;
    machine.channels       = wsPayload.channels ?? [];

    return machine;
}

/**
 * Aktualizuje pozici stroje v lokálním stavu (po úspěšném PATCH na API).
 *
 * @param {string} machineId
 * @param {number} posX - Procenta šířky mapy.
 * @param {number} posY - Procenta výšky mapy.
 * @returns {void}
 */
export function updatePosition(machineId, posX, posY) {
    const machine = _machines.get(machineId);
    if (machine) {
        machine.pos_x = posX;
        machine.pos_y = posY;
    }
}

/**
 * Vrátí všechny stroje jako pole.
 *
 * @returns {MachineData[]}
 */
export function getAllMachines() {
    return Array.from(_machines.values());
}

/**
 * Vrátí stroj podle ID.
 *
 * @param {string} machineId
 * @returns {MachineData|undefined}
 */
export function getMachine(machineId) {
    return _machines.get(machineId);
}

/**
 * Vrátí počty stanic pro každý stav — pro header statistiku.
 * Stanice s poruchou kanálu je počítána v FAULT bez ohledu na station_status.
 *
 * @returns {{ ONLINE: number, FAULT: number, MAINTENANCE: number, OFFLINE: number }}
 */
export function getStateCounts() {
    const counts = { ONLINE: 0, FAULT: 0, MAINTENANCE: 0, OFFLINE: 0 };
    for (const machine of _machines.values()) {
        const hasFault = (machine.channels ?? []).some(ch => ch.status === 'FAULT');
        if (hasFault) {
            counts.FAULT++;
        } else {
            const st = machine.station_status ?? 'OFFLINE';
            if (st === 'ONLINE')           counts.ONLINE++;
            else if (st === 'MAINTENANCE') counts.MAINTENANCE++;
            else                           counts.OFFLINE++;
        }
    }
    return counts;
}

/**
 * Vrátí celkový počet kanálů ve stavu COMPLETED přes všechny stanice.
 * Používá se pro badge "Hotovo" v headeru.
 *
 * @returns {number}
 */
export function getCompletedCount() {
    let count = 0;
    for (const machine of _machines.values()) {
        for (const ch of machine.channels ?? []) {
            if (ch.status === 'COMPLETED') count++;
        }
    }
    return count;
}

/**
 * Vrátí ID stanic které mají nový FAULT kanál oproti předchozímu stavu.
 * Volá se z dashboard.js před applyStatusUpdate aby detekoval nové poruchy.
 *
 * @param {{ machine_id: string, channels: Array }} wsPayload - Příchozí WS payload.
 * @returns {boolean} true pokud payload přináší alespoň jednu novou FAULT událost.
 */
export function isNewFaultEvent(wsPayload) {
    const machine = _machines.get(wsPayload.machine_id);
    if (!machine) return false;

    const prevFaultIds = new Set(
        (machine.channels ?? [])
            .filter(ch => ch.status === 'FAULT')
            .map(ch => ch.channel_id)
    );

    return (wsPayload.channels ?? []).some(
        ch => ch.status === 'FAULT' && !prevFaultIds.has(ch.channel_id)
    );
}
