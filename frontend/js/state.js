/**
 * @module state
 * @description Lokální stav aplikace — data strojů, filtrování, správa in-memory snapshotu.
 * Tento modul je jediný zdroj pravdy pro UI. Ostatní moduly čtou stav odtud.
 * Data sem přicházejí z api.js (REST snapshot + WebSocket updaty).
 */

/** @typedef {{ id: string, display_name: string, state: string, program_name: string|null, note: string|null, state_since: string, last_seen: string, pos_x: number|null, pos_y: number|null }} MachineData */

/**
 * In-memory mapa strojů. Klíč = machine_id.
 * @type {Map<string, MachineData>}
 */
const _machines = new Map();

/**
 * Výchozí rozložení strojů na mapě (% plochy) — použije se pokud DB nemá uloženou pozici.
 * Hodnoty jsou rozmístěny tak, aby stroje začínaly ve svých zónách.
 * @type {Object.<string, {x: number, y: number}>}
 */
const DEFAULT_POSITIONS = {
    'linkaA-pc01': { x: 8,  y: 12 },
    'linkaA-pc02': { x: 22, y: 12 },
    'linkaA-pc03': { x: 36, y: 12 },
    'linkaB-pc01': { x: 8,  y: 60 },
    'linkaB-pc02': { x: 22, y: 60 },
    'linkaB-pc03': { x: 36, y: 60 },
    'hala3-pc01':  { x: 58, y: 10 },
    'hala3-pc02':  { x: 72, y: 10 },
    'hala3-pc03':  { x: 58, y: 28 },
    'hala3-pc04':  { x: 72, y: 28 },
    'sklad-pc01':  { x: 58, y: 70 },
    'sklad-pc02':  { x: 72, y: 70 },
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
 * Aktualizuje stav jednoho stroje (přijato přes WebSocket).
 * Zachovává pos_x/pos_y — WebSocket payload je neobsahuje.
 *
 * @param {{ machine_id: string, status: string, program_name: string|null, note: string|null, state_since: string, timestamp: string }} wsPayload
 * @returns {MachineData|null} Aktualizovaný stroj nebo null pokud není znám.
 */
export function applyStatusUpdate(wsPayload) {
    const machine = _machines.get(wsPayload.machine_id);
    if (!machine) return null;

    machine.state = wsPayload.status;
    machine.program_name = wsPayload.program_name;
    machine.note = wsPayload.note;
    machine.state_since = wsPayload.state_since;
    machine.last_seen = wsPayload.timestamp;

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
 * Vrátí počty strojů pro každý stav — pro header statistiku.
 *
 * @returns {{ RUNNING: number, STOPPED: number, FAULT: number, MAINTENANCE: number, OFFLINE: number }}
 */
export function getStateCounts() {
    const counts = { RUNNING: 0, STOPPED: 0, FAULT: 0, MAINTENANCE: 0, OFFLINE: 0 };
    for (const machine of _machines.values()) {
        if (machine.state && counts[machine.state] !== undefined) {
            counts[machine.state]++;
        }
    }
    return counts;
}
