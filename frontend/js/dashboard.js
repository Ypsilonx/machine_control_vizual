/**
 * @module dashboard
 * @description Hlavní logika dashboardu — inicializace, správa karet strojů,
 * drag & drop, WebSocket aktualizace, header statistiky.
 *
 * Závislosti: state.js (data), api.js (síť), components.js (DOM).
 */

import * as State from './state.js';
import * as Api   from './api.js';
import { createMachineCard, updateMachineCard, showFaultModal } from './components.js';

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
 * Zpracuje kliknutí na kartu stroje.
 * Pro FAULT stav otevře modal pro reset.
 *
 * @param {string} machineId
 * @returns {void}
 */
function _onCardClick(machineId) {
    const machine = State.getMachine(machineId);
    if (!machine) return;

    if (machine.state === 'FAULT') {
        showFaultModal(machine, async () => {
            const ok = await Api.resetFault(machineId);
            if (!ok) {
                // UI feedback při neúspěchu — stavová zpráva přijde přes WS
                console.warn('[dashboard] Reset FAULT selhal pro', machineId);
            }
        });
    }
}

// -------------------------------------------------------------------------
// WebSocket callbacky
// -------------------------------------------------------------------------

/**
 * Aktualizuje jednu kartu po příchodu WS zprávy.
 *
 * @param {Object} payload - { machine_id, status, program_name, note, ... }
 * @returns {void}
 */
function _onStatusUpdate(payload) {
    const machine = State.applyStatusUpdate(payload);
    if (!machine) return;

    const card = document.querySelector(`.machine-card[data-machine-id="${CSS.escape(machine.id)}"]`);
    if (card) {
        updateMachineCard(card, machine);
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
 * Aktualizuje počty strojů per stav v hlavičce dashboardu.
 *
 * @returns {void}
 */
function _updateHeaderStats() {
    const counts = State.getStateCounts();
    const ids = {
        RUNNING:     'stat-running',
        FAULT:       'stat-fault',
        STOPPED:     'stat-stopped',
        MAINTENANCE: 'stat-maintenance',
        OFFLINE:     'stat-offline',
    };
    for (const [state, elId] of Object.entries(ids)) {
        const el = document.getElementById(elId);
        if (el) el.textContent = counts[state] ?? 0;
    }
}
