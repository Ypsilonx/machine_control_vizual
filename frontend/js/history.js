/**
 * @module history
 * @description Globální pohled Historie — zobrazuje chronologický přehled testovacích běhů
 * ze všech stanic. Obsahuje filtr dle stanice a stránkování (akumulace záznamů).
 *
 * Modul je lazy-inicializovaný — data se načtou až při prvním zobrazení pohledu.
 */

import { fetchAllRuns } from './api.js';

// =============================================================================
// CONSTANTS
// =============================================================================

const PAGE_SIZE = 50;

// Status → label + CSS třída
const STATUS_CONFIG = {
    RUNNING:   { label: 'Probíhá',  cls: 'channel-badge--running'   },
    STOPPED:   { label: 'Zastaveno', cls: 'channel-badge--stopped'  },
    FAULT:     { label: 'Porucha',   cls: 'channel-badge--fault'    },
    COMPLETED: { label: 'Hotovo',    cls: 'channel-badge--completed' },
};

// =============================================================================
// STATE
// =============================================================================

/** @type {boolean} Příznak prvního načtení dat */
let _initialized = false;

/** @type {string|null} Aktuální filtr dle machine_id */
let _filterMachineId = null;

/** @type {number} Aktuální offset pro stránkování */
let _offset = 0;

/** @type {number} Celkový počet záznamů na serveru */
let _total = 0;

/** @type {boolean} Probíhá načítání dat */
let _loading = false;

// =============================================================================
// PUBLIC API
// =============================================================================

/**
 * Inicializuje pohled Historie — naplní dropdown stanic, připojí event handlery.
 * Volá se z dashboard.js jednou při startu, před prvním zobrazením pohledu.
 *
 * @param {Array<{id: string, label: string}>} machineOptions - Pole stanic pro dropdown.
 * @returns {void}
 */
export function init(machineOptions) {
    _populateStationFilter(machineOptions);
    _attachFilterHandlers();
    _attachLoadMoreHandler();
}

/**
 * Zobrazí pohled Historie. Při prvním volání spustí initial load.
 *
 * @returns {void}
 */
export function show() {
    document.getElementById('history-view')?.classList.remove('history-view--hidden');
    if (!_initialized) {
        _initialized = true;
        _load(true);
    }
}

/**
 * Skryje pohled Historie.
 *
 * @returns {void}
 */
export function hide() {
    document.getElementById('history-view')?.classList.add('history-view--hidden');
}

// =============================================================================
// INITIALIZATION HELPERS
// =============================================================================

/**
 * Naplní select element dostupnými stanicemi.
 *
 * @param {Array<{id: string, label: string}>} options
 * @returns {void}
 */
function _populateStationFilter(options) {
    const select = document.getElementById('history-filter-station');
    if (!select) return;

    for (const { id, label } of options) {
        const opt = document.createElement('option');
        opt.value = id;
        opt.textContent = label;
        select.appendChild(opt);
    }
}

/**
 * Připojí handlery pro filtr stanic.
 *
 * @returns {void}
 */
function _attachFilterHandlers() {
    const select = document.getElementById('history-filter-station');
    const resetBtn = document.getElementById('history-filter-reset');

    select?.addEventListener('change', () => {
        _filterMachineId = select.value || null;
        _load(true);
    });

    resetBtn?.addEventListener('click', () => {
        if (select) select.value = '';
        _filterMachineId = null;
        _load(true);
    });
}

/**
 * Připojí handler pro tlačítko "Načíst další".
 *
 * @returns {void}
 */
function _attachLoadMoreHandler() {
    document.getElementById('history-load-more')?.addEventListener('click', () => {
        _load(false);
    });
}

// =============================================================================
// DATA LOADING
// =============================================================================

/**
 * Načte data z API a vykreslí je do tabulky.
 *
 * @param {boolean} reset - True = vymaže stávající záznamy a začne od offsetu 0.
 * @returns {Promise<void>}
 */
async function _load(reset) {
    if (_loading) return;
    _loading = true;

    if (reset) {
        _offset = 0;
        _clearTable();
    }

    _setLoadingState(true);

    try {
        const result = await fetchAllRuns(_filterMachineId, PAGE_SIZE, _offset);
        _total = result.total;
        _offset += result.runs.length;

        if (reset && result.runs.length === 0) {
            _showEmptyState();
        } else {
            _appendRows(result.runs);
        }

        _updateTotalLabel();
        _updateLoadMoreButton();
    } catch (err) {
        console.error('[history] Chyba při načítání dat:', err);
        _showErrorState();
    } finally {
        _loading = false;
        _setLoadingState(false);
    }
}

// =============================================================================
// TABLE RENDERING
// =============================================================================

/**
 * Přidá řádky do tabulky (akumulativně — nepřepisuje existující).
 *
 * @param {Array<Object>} runs - Pole běhů z API.
 * @returns {void}
 */
function _appendRows(runs) {
    const tbody = document.getElementById('history-tbody');
    if (!tbody) return;

    // Odstraň skeleton "Načítám…" pokud ještě je
    const skeleton = tbody.querySelector('.history-table__empty');
    if (skeleton) skeleton.remove();

    for (const run of runs) {
        tbody.appendChild(_buildRow(run));
    }
}

/**
 * Sestaví TR element pro jeden testovací běh.
 *
 * @param {Object} run - Data jednoho běhu z API.
 * @returns {HTMLTableRowElement}
 */
function _buildRow(run) {
    const tr = document.createElement('tr');
    const isActive = !run.ended_at;

    if (isActive) tr.classList.add('history-table__row--active');

    const statusCfg = STATUS_CONFIG[run.final_status] ?? { label: run.final_status ?? '–', cls: '' };
    const cycles = _formatCycles(run.cycle_count_start, run.cycle_count_end);
    const duration = _formatDuration(run.duration_running_s);

    tr.innerHTML = `
        <td>${_esc(run.display_name ?? run.machine_id)}</td>
        <td>${_esc(run.channel_id)}</td>
        <td>${_esc(run.project_number ?? '–')}</td>
        <td>${_esc(run.dut_name ?? '–')}</td>
        <td><span class="channel-badge ${statusCfg.cls}">${statusCfg.label}</span></td>
        <td>${_formatDatetime(run.started_at)}</td>
        <td>${run.ended_at ? _formatDatetime(run.ended_at) : '<em style="color:var(--state-running)">Probíhá</em>'}</td>
        <td>${duration}</td>
        <td>${cycles}</td>
    `;

    return tr;
}

// =============================================================================
// UI STATE HELPERS
// =============================================================================

/** Vymaže obsah tbody a zobrazí "Načítám…". */
function _clearTable() {
    const tbody = document.getElementById('history-tbody');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="9" class="history-table__empty">Načítám…</td></tr>';
}

/** Zobrazí prázdný stav tabulky. */
function _showEmptyState() {
    const tbody = document.getElementById('history-tbody');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="9" class="history-table__empty">Žádné záznamy pro vybranou stanici.</td></tr>';
}

/** Zobrazí chybový stav tabulky. */
function _showErrorState() {
    const tbody = document.getElementById('history-tbody');
    if (!tbody) return;
    // Nepřepíše existující data — přidá chybový řádek
    const tr = document.createElement('tr');
    tr.innerHTML = '<td colspan="9" class="history-table__empty" style="color:var(--state-fault)">Nepodařilo se načíst historii. Zkuste obnovit stránku.</td>';
    tbody.appendChild(tr);
}

/**
 * Aktualizuje popisek celkového počtu záznamů.
 *
 * @returns {void}
 */
function _updateTotalLabel() {
    const el = document.getElementById('history-total');
    if (!el) return;
    el.textContent = `Celkem: ${_total} záznamů`;
}

/**
 * Zobrazí/skryje tlačítko "Načíst další" dle dostupnosti dalších dat.
 *
 * @returns {void}
 */
function _updateLoadMoreButton() {
    const btn = document.getElementById('history-load-more');
    if (!btn) return;
    btn.hidden = _offset >= _total;
}

/**
 * Přepíná vizuální stav načítání tlačítka "Načíst další".
 *
 * @param {boolean} loading
 * @returns {void}
 */
function _setLoadingState(loading) {
    const btn = document.getElementById('history-load-more');
    if (btn) {
        btn.disabled = loading;
        if (!btn.hidden) btn.textContent = loading ? 'Načítám…' : 'Načíst další';
    }
}

// =============================================================================
// FORMATTERS
// =============================================================================

/**
 * Formátuje ISO datetime string do lokálního formátu cs-CZ.
 *
 * @param {string|null} isoString
 * @returns {string}
 */
function _formatDatetime(isoString) {
    if (!isoString) return '–';
    try {
        return new Date(isoString).toLocaleString('cs-CZ', {
            day: '2-digit', month: '2-digit', year: '2-digit',
            hour: '2-digit', minute: '2-digit',
        });
    } catch {
        return isoString;
    }
}

/**
 * Formátuje trvání chodu v sekundách do čitelného formátu.
 *
 * @param {number|null} seconds
 * @returns {string} Např. "2 h 30 min" nebo "45 s".
 */
function _formatDuration(seconds) {
    if (seconds == null || seconds < 0) return '–';
    if (seconds < 60) return `${Math.round(seconds)} s`;
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    if (h > 0) return `${h} h ${m > 0 ? m + ' min' : ''}`.trim();
    return `${m} min`;
}

/**
 * Formátuje rozsah cyklů (start–end nebo jen diff).
 *
 * @param {number|null} start
 * @param {number|null} end
 * @returns {string}
 */
function _formatCycles(start, end) {
    if (start == null) return '–';
    if (end == null) return `${start} (probíhá)`;
    const diff = end - start;
    return `${diff >= 0 ? '+' : ''}${diff}`;
}

/**
 * Bezpečný HTML escape pro textové hodnoty — brání XSS.
 *
 * @param {string} str
 * @returns {string}
 */
function _esc(str) {
    return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}
