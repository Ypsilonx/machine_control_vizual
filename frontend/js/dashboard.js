/**
 * @module dashboard
 * @description Hlavní logika dashboardu — inicializace, správa karet strojů,
 * drag & drop, WebSocket aktualizace, header statistiky.
 *
 * Závislosti: state.js (data), api.js (síť), components.js (DOM).
 */

import * as State   from './state.js';
import * as Api     from './api.js';
import * as History from './history.js';
import { createMachineCard, updateMachineCard, showDetailModal } from './components.js';

// -------------------------------------------------------------------------
// Modulární stav — blíkající titulek + zámek poloh
// -------------------------------------------------------------------------

/** @type {number|null} Interval pro blikání titulku při FAULT. */
let _blinkInterval = null;

/** @type {boolean} Aktuální stav zámku poloh. */
let _positionsLocked = false;

// -------------------------------------------------------------------------
// Inicializace
// -------------------------------------------------------------------------

/**
 * Spustí dashboard — načte data, vykreslí karty, připojí WebSocket.
 * Volá se jednou po načtení stránky.
 *
 * @returns {Promise<void>}
 */
export async function init() {
    // Snapshot z REST API (pos_x, pos_y, aktuální stav)
    const machines = await Api.fetchMachines();
    State.loadSnapshot(machines);

    _renderAllCards();
    _updateHeaderStats();

    // WebSocket — real-time updaty
    Api.initWebSocket({
        onConnected:    _onWsConnected,
        onDisconnected: _onWsDisconnected,
        onStatusUpdate: _onStatusUpdate,
    });

    // Zámek poloh — obnov stav z localStorage
    _initLock();

    // Push notifikace — požádej o souhlas (nečeká, jen uloží permission)
    _requestNotificationPermission();

    // Pohled Historie — inicializuj filtr se seznamem stanic
    History.init(machines.map(m => ({ id: m.id, label: m.display_name ?? m.id })));
    _initViewSwitcher();

    // Zavření modalu kliknutím mimo
    document.getElementById('modal-overlay')?.addEventListener('click', (e) => {
        if (e.target.id === 'modal-overlay') {
            document.getElementById('modal-overlay').classList.remove('visible');
        }
    });

    // Escape zavře modal
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            document.getElementById('modal-overlay')?.classList.remove('visible');
        }
    });
}

// -------------------------------------------------------------------------
// Přepínač pohledů (Mapa / Historie)
// -------------------------------------------------------------------------

/**
 * Inicializuje tlačítka přepínání mezi mapou a pohledem Historie.
 *
 * @returns {void}
 */
function _initViewSwitcher() {
    document.getElementById('btn-view-map')?.addEventListener('click', () => _switchView('map'));
    document.getElementById('btn-view-history')?.addEventListener('click', () => _switchView('history'));
}

/**
 * Přepne aktivní pohled — aktualizuje tlačítka i viditelnost sekcí.
 *
 * @param {'map'|'history'} view - Cílový pohled.
 * @returns {void}
 */
function _switchView(view) {
    const btnMap     = document.getElementById('btn-view-map');
    const btnHistory = document.getElementById('btn-view-history');
    const mapWrapper = document.querySelector('.map-wrapper');

    const isHistory = view === 'history';

    btnMap?.classList.toggle('view-btn--active', !isHistory);
    btnMap?.setAttribute('aria-pressed', String(!isHistory));
    btnHistory?.classList.toggle('view-btn--active', isHistory);
    btnHistory?.setAttribute('aria-pressed', String(isHistory));

    // Mapa schovat/ukázat
    if (mapWrapper) mapWrapper.style.display = isHistory ? 'none' : '';

    if (isHistory) {
        History.show();
    } else {
        History.hide();
    }
}

// -------------------------------------------------------------------------
// Vykreslení karet
// -------------------------------------------------------------------------

/**
 * Vykreslí všechny karty strojů na mapu.
 *
 * @returns {void}
 */
function _renderAllCards() {
    const map = document.getElementById('hall-map');
    if (!map) return;

    // Odstraní staré karty (při případném re-renderu)
    map.querySelectorAll('.machine-card').forEach(c => c.remove());

    for (const machine of State.getAllMachines()) {
        const card = createMachineCard(machine);
        _attachCardEvents(card, machine.id);
        map.appendChild(card);
    }
}

// -------------------------------------------------------------------------
// Drag & Drop
// -------------------------------------------------------------------------

/**
 * Připojí drag & drop a click handlery na kartu stroje.
 *
 * @param {HTMLElement} card - DOM element karty.
 * @param {string} machineId - ID stroje.
 * @returns {void}
 */
function _attachCardEvents(card, machineId) {
    let isDragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    let cardStartX = 0;
    let cardStartY = 0;

    // ----- Myš -----
    card.addEventListener('mousedown', (e) => {
        // Ignoruj pravé tlačítko
        if (e.button !== 0) return;

        // Pokud jsou polohy zamčeny, ignoruj drag (ale ne click)
        if (_positionsLocked) return;

        e.preventDefault();

        isDragging = false;
        dragStartX = e.clientX;
        dragStartY = e.clientY;

        const map = card.parentElement;
        const rect = map.getBoundingClientRect();
        cardStartX = ((parseFloat(card.style.left) / 100) * rect.width);
        cardStartY = ((parseFloat(card.style.top)  / 100) * rect.height);

        const onMouseMove = (ev) => {
            const dx = ev.clientX - dragStartX;
            const dy = ev.clientY - dragStartY;

            // Tah delší než 5px = drag (ne click)
            if (!isDragging && (Math.abs(dx) > 5 || Math.abs(dy) > 5)) {
                isDragging = true;
                card.classList.add('dragging');
                card.style.zIndex = '50';
            }

            if (!isDragging) return;

            const mapRect = map.getBoundingClientRect();
            const newX = ((cardStartX + dx) / mapRect.width)  * 100;
            const newY = ((cardStartY + dy) / mapRect.height) * 100;

            // Omez na 0–98 % (karta nesmí vylézt mimo mapu)
            const clampedX = Math.max(1, Math.min(98, newX));
            const clampedY = Math.max(1, Math.min(98, newY));

            card.style.left = `${clampedX}%`;
            card.style.top  = `${clampedY}%`;
        };

        const onMouseUp = (ev) => {
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup',   onMouseUp);
            card.classList.remove('dragging');
            card.style.zIndex = '';

            if (isDragging) {
                // Uložíme finální pozici
                const finalX = parseFloat(card.style.left);
                const finalY = parseFloat(card.style.top);
                State.updatePosition(machineId, finalX, finalY);
                Api.savePosition(machineId, finalX, finalY);
            } else {
                // Bylo to kliknutí — zpracuj click akci
                _onCardClick(machineId);
            }
        };

        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup',   onMouseUp);
    });

    // Klávesová aktivace (Enter/Space) — přístupnost
    card.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            _onCardClick(machineId);
        }
    });
}

/**
 * Zpracuje kliknutí na kartu stanice — zobrazí detail s tabulkou kanálů.
 *
 * @param {string} machineId
 * @returns {void}
 */
function _onCardClick(machineId) {
    const machine = State.getMachine(machineId);
    if (!machine) return;
    showDetailModal(machine);
}

// -------------------------------------------------------------------------
// WebSocket callbacky
// -------------------------------------------------------------------------

/**
 * Aktualizuje jednu kartu po příchodu WS zprávy.
 * Detekuje nové FAULT události a spustí alarm.
 *
 * @param {Object} payload - WS payload ze serveru.
 * @returns {void}
 */
function _onStatusUpdate(payload) {
    // Detekuj nový FAULT před aktualizací stavu (porovnáváme s předchozím stavem)
    const isNewFault = State.isNewFaultEvent(payload);

    const machine = State.applyStatusUpdate(payload);
    if (!machine) return;

    const card = document.querySelector(`.machine-card[data-machine-id="${CSS.escape(machine.id)}"]`);
    if (card) {
        updateMachineCard(card, machine);
    }

    if (isNewFault) {
        _triggerFaultAlarm(machine.display_name);
    }

    _updateHeaderStats();
}

function _onWsConnected() {
    document.getElementById('connection-banner')?.classList.remove('visible');
}

function _onWsDisconnected() {
    document.getElementById('connection-banner')?.classList.add('visible');
}

// -------------------------------------------------------------------------
// Header statistiky
// -------------------------------------------------------------------------

/**
 * Aktualizuje počty stanic per stav v hlavičce dashboardu.
 *
 * @returns {void}
 */
function _updateHeaderStats() {
    const counts = State.getStateCounts();
    const ids = {
        ONLINE:      'stat-online',
        FAULT:       'stat-fault',
        MAINTENANCE: 'stat-maintenance',
        OFFLINE:     'stat-offline',
    };
    for (const [state, elId] of Object.entries(ids)) {
        const el = document.getElementById(elId);
        if (el) el.textContent = counts[state] ?? 0;
    }

    // Dokončené testy — součet COMPLETED kanálů
    const completedEl = document.getElementById('stat-completed');
    if (completedEl) completedEl.textContent = State.getCompletedCount();

    // Blikání titulku — spustí/zastaví podle aktivích FAULT
    _updateBlinkTitle(counts.FAULT > 0);
}

// -------------------------------------------------------------------------
// Blikající titulek
// -------------------------------------------------------------------------

/** Výchozí titulek stránky — uložen při startu. */
const _defaultTitle = document.title;

/**
 * Spustí nebo zastaví blikání titulku podle aktuálního stavu FAULT.
 * Pokud nejsou žádné poruchy, obnoví výchozí titulek.
 *
 * @param {boolean} hasFault - true pokud existuje alespoň jedna FAULT stanice.
 * @returns {void}
 */
function _updateBlinkTitle(hasFault) {
    if (hasFault && _blinkInterval === null) {
        let visible = true;
        _blinkInterval = setInterval(() => {
            document.title = visible ? '⚠ PORUCHA — MachineViz' : _defaultTitle;
            visible = !visible;
        }, 1000);
    } else if (!hasFault && _blinkInterval !== null) {
        clearInterval(_blinkInterval);
        _blinkInterval = null;
        document.title = _defaultTitle;
    }
}

// -------------------------------------------------------------------------
// Push notifikace
// -------------------------------------------------------------------------

/**
 * Vyžádá souhlas s push notifikacemi při startu dashboardu.
 * Prohlížeč ukáže dialog jen pokud ještě nebyl udělen/odmítnut souhlas.
 *
 * @returns {void}
 */
function _requestNotificationPermission() {
    if ('Notification' in window && Notification.permission === 'default') {
        Notification.requestPermission();
    }
}

/**
 * Spustí FAULT alarm: zobrazí push notifikaci.
 * Volá se pouze při přechodu kanálu do FAULT (ne při každém update).
 *
 * @param {string} machineName - Zobrazovaný název stanice.
 * @returns {void}
 */
function _triggerFaultAlarm(machineName) {
    if ('Notification' in window && Notification.permission === 'granted') {
        new Notification('⚠ Porucha stanice', {
            body: `Stanice ${machineName} hlásí poruchu kanálu.`,
            icon: '/favicon.ico',
            tag:  `fault-${machineName}`,   // deduplikuje opakované notifikace pro stejnou stanici
        });
    }
}

// -------------------------------------------------------------------------
// Globální zámek poloh
// -------------------------------------------------------------------------

/** Klíč pro localStorage — přežije reload stránky. */
const _LOCK_KEY = 'machinviz_map_locked';

/**
 * Inicializuje zámek poloh z localStorage a připojí click handler na tlačítko.
 * Volá se jednou při startu v init().
 *
 * @returns {void}
 */
function _initLock() {
    // Obnov stav ze storage
    _positionsLocked = localStorage.getItem(_LOCK_KEY) === 'true';
    _applyLockState();

    const btn = document.getElementById('lock-btn');
    if (!btn) return;

    btn.addEventListener('click', () => {
        _positionsLocked = !_positionsLocked;
        localStorage.setItem(_LOCK_KEY, String(_positionsLocked));
        _applyLockState();
    });
}

/**
 * Aplikuje aktuální stav zámku do DOM (CSS třída + ikonka + aria-pressed).
 *
 * @returns {void}
 */
function _applyLockState() {
    const map = document.getElementById('hall-map');
    const btn = document.getElementById('lock-btn');

    map?.classList.toggle('is-locked', _positionsLocked);

    if (btn) {
        btn.classList.toggle('is-locked', _positionsLocked);
        btn.setAttribute('aria-pressed', String(_positionsLocked));

        const icon = btn.querySelector('.lock-btn__icon');
        if (icon) icon.textContent = _positionsLocked ? '🔒' : '🔓';
    }
}
