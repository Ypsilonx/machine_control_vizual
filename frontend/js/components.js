/**
 * @module components
 * @description Čisté funkce vracející DOM elementy — karta stroje, LED, modal.
 * Žádný stav, žádná komunikace se serverem. Pouze vytváření a aktualizace DOM.
 * Používá textContent místo innerHTML pro bezpečnost (XSS prevence).
 */

import { fetchChannelRuns } from './api.js';

/**
 * Mapování stavu stanice na CSS třídu LED indikátoru.
 * @type {Object.<string, string>}
 */
const STATE_TO_LED = {
    ONLINE:      'led--online',
    OFFLINE:     'led--offline',
    MAINTENANCE: 'led--maintenance',
};

/**
 * Mapování stavu stanice na čitelný český popis.
 * @type {Object.<string, string>}
 */
const STATE_LABELS = {
    ONLINE:      'Online',
    OFFLINE:     'Offline',
    MAINTENANCE: 'Údržba',
};

/**
 * Mapování stavu kanálu na čitelný český popis.
 * @type {Object.<string, string>}
 */
const CHANNEL_LABELS = {
    RUNNING:   'Probíhá',
    STOPPED:   'Zastaven',
    FAULT:     'Porucha',
    COMPLETED: 'Dokončen',
};

// -------------------------------------------------------------------------
// Karta stroje
// -------------------------------------------------------------------------

/**
 * Vytvoří DOM element karty stroje a umístí ho na mapě.
 *
 * @param {import('./state.js').MachineData} machine - Data stroje.
 * @returns {HTMLElement} Karta stroje připravená k vložení do mapy.
 */
export function createMachineCard(machine) {
    const card = document.createElement('div');
    card.className = 'machine-card';
    card.dataset.machineId = machine.id;

    const status = machine.station_status ?? 'OFFLINE';
    const hasFault = (machine.channels ?? []).some(ch => ch.status === 'FAULT');
    card.dataset.state = status;
    if (hasFault) card.classList.add('has-fault');

    // Pozice na mapě
    card.style.left = `${machine.pos_x ?? 50}%`;
    card.style.top  = `${machine.pos_y ?? 50}%`;
    card.style.transform = 'translate(-50%, -50%)';

    // Přístupnost
    card.setAttribute('role', 'button');
    card.setAttribute('tabindex', '0');
    card.setAttribute('aria-label', `${machine.display_name}, stav: ${STATE_LABELS[status] ?? status}`);

    card.appendChild(_buildDragHint());
    card.appendChild(_buildHeader(machine));
    card.appendChild(_buildFooter(machine));

    return card;
}

/**
 * Aktualizuje existující kartu stroje novými daty.
 * Nemění pozici ani DOM strukturu — jen hodnoty.
 *
 * @param {HTMLElement} card - Existující DOM element karty.
 * @param {import('./state.js').MachineData} machine - Nová data stroje.
 * @returns {void}
 */
export function updateMachineCard(card, machine) {
    const status = machine.station_status ?? 'OFFLINE';
    const hasFault = (machine.channels ?? []).some(ch => ch.status === 'FAULT');

    card.dataset.state = status;
    card.classList.toggle('has-fault', hasFault);
    card.setAttribute('aria-label', `${machine.display_name}, stav: ${STATE_LABELS[status] ?? status}`);

    // LED
    const led = card.querySelector('.led');
    if (led) {
        led.className = `led ${STATE_TO_LED[status] ?? 'led--offline'}`;
        led.setAttribute('aria-label', STATE_LABELS[status] ?? status);
    }

    // Stav text
    const stateEl = card.querySelector('.machine-card__state');
    if (stateEl) {
        stateEl.className = `machine-card__state machine-card__state--${status.toLowerCase()}`;
        stateEl.textContent = STATE_LABELS[status] ?? status;
    }

    // Kanálové indikátory — přestavit při každé aktualizaci
    const existing = card.querySelector('.machine-card__channels');
    if (existing) existing.remove();
    const channelEl = _buildChannelIndicators(machine);
    if (channelEl) {
        const footer = card.querySelector('.machine-card__footer');
        if (footer) footer.appendChild(channelEl);
    }
}

// -------------------------------------------------------------------------
// Privátní pomocné funkce — stavební bloky karty
// -------------------------------------------------------------------------

/**
 * @returns {HTMLElement}
 */
function _buildDragHint() {
    const hint = document.createElement('div');
    hint.className = 'machine-card__drag-hint';
    hint.setAttribute('aria-hidden', 'true');
    return hint;
}

/**
 * @param {import('./state.js').MachineData} machine
 * @returns {HTMLElement}
 */
function _buildHeader(machine) {
    const header = document.createElement('div');
    header.className = 'machine-card__header';

    const name = document.createElement('span');
    name.className = 'machine-card__name';
    name.textContent = machine.display_name;

    const led = document.createElement('div');
    const status = machine.station_status ?? 'OFFLINE';
    led.className = `led ${STATE_TO_LED[status] ?? 'led--offline'}`;
    led.setAttribute('aria-label', STATE_LABELS[status] ?? status);

    header.appendChild(name);
    header.appendChild(led);
    return header;
}

/**
 * @param {import('./state.js').MachineData} machine
 * @returns {HTMLElement}
 */
function _buildFooter(machine) {
    const footer = document.createElement('div');
    footer.className = 'machine-card__footer';

    const status = machine.station_status ?? 'OFFLINE';

    const stateEl = document.createElement('span');
    stateEl.className = `machine-card__state machine-card__state--${status.toLowerCase()}`;
    stateEl.textContent = STATE_LABELS[status] ?? status;
    footer.appendChild(stateEl);

    const channelEl = _buildChannelIndicators(machine);
    if (channelEl) footer.appendChild(channelEl);

    return footer;
}

/**
 * Vytvoří mini indikátory kanálů — tečka + název DUT + progress bar.
 *
 * @param {import('./state.js').MachineData} machine
 * @returns {HTMLElement|null} Kontejner s kanály nebo null pokud nejsou žádné kanály.
 */
function _buildChannelIndicators(machine) {
    const channels = machine.channels ?? [];
    if (channels.length === 0) return null;

    const container = document.createElement('div');
    container.className = 'machine-card__channels';

    for (const ch of channels) {
        const row = document.createElement('div');
        row.className = 'channel-row';

        const dot = document.createElement('div');
        dot.className = `channel-dot channel-dot--${ch.status.toLowerCase()}`;

        const label = document.createElement('span');
        label.className = 'channel-row__name';
        label.textContent = ch.dut_name ?? ch.channel_id;

        const progressWrap = document.createElement('div');
        progressWrap.className = 'channel-progress';
        const bar = document.createElement('div');
        bar.className = `channel-progress__bar channel-progress__bar--${ch.status.toLowerCase()}`;
        bar.style.width = `${ch.progress_pct ?? 0}%`;
        progressWrap.appendChild(bar);

        row.appendChild(dot);
        row.appendChild(label);
        row.appendChild(progressWrap);
        container.appendChild(row);
    }

    return container;
}

// -------------------------------------------------------------------------
// Detail Modal — stanice s tabulkou kanálů + záložka historie běhů
// -------------------------------------------------------------------------

/**
 * Zobrazí detail modal stanice s tabulkou testovacích kanálů a historií běhů.
 * Záložka "Detail" je výchozí, záložka "Historie" načte data z API asynchronně.
 *
 * @param {import('./state.js').MachineData} machine - Data stanice.
 * @returns {void}
 */
export function showDetailModal(machine) {
    const overlay  = document.getElementById('modal-overlay');
    const title    = document.getElementById('modal-title');
    const statusEl = document.getElementById('modal-status');
    const channels = document.getElementById('modal-channels');
    const btnClose = document.getElementById('modal-close');

    if (!overlay || !title || !channels) return;

    title.textContent = machine.display_name;

    if (statusEl) {
        const st = machine.station_status ?? 'OFFLINE';
        statusEl.textContent = STATE_LABELS[st] ?? st;
        statusEl.className = `modal__status modal__status--${st.toLowerCase()}`;
    }

    // Sestavíme záložky — Detail + Historia
    while (channels.firstChild) channels.removeChild(channels.firstChild);
    channels.appendChild(_buildTabPanel(machine));

    // Tlačítko zavřít — klonovací trik odstraňuje staré listenery
    if (btnClose) {
        const fresh = btnClose.cloneNode(true);
        btnClose.replaceWith(fresh);
        fresh.addEventListener('click', hideModal);
    }

    overlay.classList.add('visible');
}

/**
 * Sestaví záložkový panel s obsahem detailu stanice.
 *
 * @param {import('./state.js').MachineData} machine
 * @returns {HTMLElement}
 */
function _buildTabPanel(machine) {
    const wrapper = document.createElement('div');
    wrapper.className = 'modal__tabs';

    // --- Záložky (tab nav) ---
    const tabNav = document.createElement('div');
    tabNav.className = 'modal__tab-nav';
    tabNav.setAttribute('role', 'tablist');

    const btnDetail  = _makeTabButton('Detail',   'tab-detail',  true);
    const btnHistory = _makeTabButton('Historie', 'tab-history', false);
    tabNav.appendChild(btnDetail);
    tabNav.appendChild(btnHistory);

    // --- Panel Detail ---
    const panelDetail = document.createElement('div');
    panelDetail.className = 'modal__tab-panel';
    panelDetail.id = 'panel-detail';
    panelDetail.setAttribute('role', 'tabpanel');

    const channelList = machine.channels ?? [];
    if (channelList.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'modal__empty';
        empty.textContent = 'Tato stanice nemá žádné aktivní kanály.';
        panelDetail.appendChild(empty);
    } else {
        panelDetail.appendChild(_buildChannelTable(channelList));
    }

    // --- Panel Historie ---
    const panelHistory = document.createElement('div');
    panelHistory.className = 'modal__tab-panel modal__tab-panel--hidden';
    panelHistory.id = 'panel-history';
    panelHistory.setAttribute('role', 'tabpanel');

    // Lazy loading — spustí se až při přepnutí na záložku Historie
    let historyLoaded = false;

    // --- Přepínání záložek ---
    function activate(tab) {
        if (tab === 'detail') {
            btnDetail.classList.add('is-active');
            btnHistory.classList.remove('is-active');
            panelDetail.classList.remove('modal__tab-panel--hidden');
            panelHistory.classList.add('modal__tab-panel--hidden');
        } else {
            btnDetail.classList.remove('is-active');
            btnHistory.classList.add('is-active');
            panelDetail.classList.add('modal__tab-panel--hidden');
            panelHistory.classList.remove('modal__tab-panel--hidden');

            if (!historyLoaded) {
                historyLoaded = true;
                _loadRunHistory(machine, panelHistory);
            }
        }
    }

    btnDetail.addEventListener('click',  () => activate('detail'));
    btnHistory.addEventListener('click', () => activate('history'));

    wrapper.appendChild(tabNav);
    wrapper.appendChild(panelDetail);
    wrapper.appendChild(panelHistory);
    return wrapper;
}

/**
 * Vytvoří jedno tlačítko záložky.
 *
 * @param {string} label - Text záložky.
 * @param {string} id    - ID elementu.
 * @param {boolean} active - Zda je záložka aktivní.
 * @returns {HTMLButtonElement}
 */
function _makeTabButton(label, id, active) {
    const btn = document.createElement('button');
    btn.className = `modal__tab-btn${active ? ' is-active' : ''}`;
    btn.id = id;
    btn.setAttribute('role', 'tab');
    btn.setAttribute('aria-selected', String(active));
    btn.textContent = label;
    return btn;
}

/**
 * Načte historii testovacích běhů z API a vykreslí ji do panelu.
 * Zobrazí spinner dokud data nepřijdou.
 *
 * @param {import('./state.js').MachineData} machine
 * @param {HTMLElement} panel - Cílový panel pro výsledek.
 * @returns {void}
 */
function _loadRunHistory(machine, panel) {
    // Spinner
    const loading = document.createElement('p');
    loading.className = 'modal__loading';
    loading.textContent = 'Načítám historii…';
    panel.appendChild(loading);

    const channelList = machine.channels ?? [];
    if (channelList.length === 0) {
        loading.textContent = 'Stanice nemá žádné kanály.';
        return;
    }

    // Načteme historii pro každý kanál paralelně
    Promise.all(
        channelList.map(ch =>
            fetchChannelRuns(machine.id, ch.channel_id).then(runs => ({
                channel: ch,
                runs,
            }))
        )
    ).then(results => {
        panel.removeChild(loading);

        for (const { channel, runs } of results) {
            const section = document.createElement('div');
            section.className = 'run-history__section';

            const heading = document.createElement('h4');
            heading.className = 'run-history__channel-title';
            heading.textContent = `${channel.dut_name ?? channel.channel_id}`;
            section.appendChild(heading);

            if (runs.length === 0) {
                const empty = document.createElement('p');
                empty.className = 'modal__empty';
                empty.textContent = 'Žádné záznamy.';
                section.appendChild(empty);
            } else {
                section.appendChild(_buildRunTable(runs));
            }

            panel.appendChild(section);
        }
    }).catch(() => {
        loading.textContent = 'Nepodařilo se načíst historii testů.';
    });
}

/**
 * Sestaví tabulku testovacích běhů pro jeden kanál.
 *
 * @param {Array} runs - Záznamy testovacích běhů.
 * @returns {HTMLTableElement}
 */
function _buildRunTable(runs) {
    const table = document.createElement('table');
    table.className = 'channel-table run-table';

    const thead = document.createElement('thead');
    const headRow = document.createElement('tr');
    for (const lbl of ['Projekt', 'DUT', 'Zahájení', 'Ukončení', 'Stav', 'Cykly', 'Čas chodu']) {
        const th = document.createElement('th');
        th.textContent = lbl;
        headRow.appendChild(th);
    }
    thead.appendChild(headRow);
    table.appendChild(thead);

    const tbody = document.createElement('tbody');
    for (const run of runs) {
        const tr = document.createElement('tr');

        const tdProject = document.createElement('td');
        tdProject.textContent = run.project_number ?? '—';

        const tdDut = document.createElement('td');
        tdDut.textContent = run.dut_name ?? '—';

        const tdStart = document.createElement('td');
        tdStart.textContent = _formatDatetime(run.started_at);

        const tdEnd = document.createElement('td');
        tdEnd.textContent = run.ended_at ? _formatDatetime(run.ended_at) : '▶ Probíhá';

        const tdStatus = document.createElement('td');
        if (run.final_status) {
            const badge = document.createElement('span');
            badge.className = `channel-badge channel-badge--${run.final_status.toLowerCase()}`;
            badge.textContent = CHANNEL_LABELS[run.final_status] ?? run.final_status;
            tdStatus.appendChild(badge);
        } else {
            const badge = document.createElement('span');
            badge.className = 'channel-badge channel-badge--running';
            badge.textContent = 'Probíhá';
            tdStatus.appendChild(badge);
        }

        const tdCycles = document.createElement('td');
        const start = run.cycle_count_start ?? 0;
        const end   = run.cycle_count_end;
        tdCycles.textContent = end != null ? `${end - start}` : `${start}+`;

        const tdDuration = document.createElement('td');
        tdDuration.textContent = _formatEta(run.duration_running_s ?? 0);

        tr.appendChild(tdProject);
        tr.appendChild(tdDut);
        tr.appendChild(tdStart);
        tr.appendChild(tdEnd);
        tr.appendChild(tdStatus);
        tr.appendChild(tdCycles);
        tr.appendChild(tdDuration);
        tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    return table;
}

/**
 * Postaví tabulku kanálů pro modal.
 *
 * @param {import('./state.js').ChannelData[]} channelList
 * @returns {HTMLTableElement}
 */
function _buildChannelTable(channelList) {
    const table = document.createElement('table');
    table.className = 'channel-table';

    // Hlavička
    const thead = document.createElement('thead');
    const headRow = document.createElement('tr');
    for (const label of ['Stav', 'DUT', 'Projekt', 'Progress', 'ETA']) {
        const th = document.createElement('th');
        th.textContent = label;
        headRow.appendChild(th);
    }
    thead.appendChild(headRow);
    table.appendChild(thead);

    // Tělo
    const tbody = document.createElement('tbody');
    for (const ch of channelList) {
        const row = document.createElement('tr');

        // Stav — barevný badge
        const tdStatus = document.createElement('td');
        const badge = document.createElement('span');
        badge.className = `channel-badge channel-badge--${ch.status.toLowerCase()}`;
        badge.textContent = CHANNEL_LABELS[ch.status] ?? ch.status;
        tdStatus.appendChild(badge);

        // DUT název
        const tdDut = document.createElement('td');
        tdDut.textContent = ch.dut_name ?? '—';

        // Číslo projektu
        const tdProject = document.createElement('td');
        tdProject.textContent = ch.project_number ?? '—';

        // Progress s vizuálním barem
        const tdProgress = document.createElement('td');
        if (ch.progress_pct != null) {
            const cell = document.createElement('div');
            cell.className = 'progress-cell';
            const track = document.createElement('div');
            track.className = 'progress-cell__track';
            const fill = document.createElement('div');
            fill.className = `progress-cell__fill progress-cell__fill--${ch.status.toLowerCase()}`;
            fill.style.width = `${ch.progress_pct}%`;
            track.appendChild(fill);
            const pct = document.createElement('span');
            pct.textContent = `${ch.progress_pct.toFixed(0)}\u00a0%`;
            cell.appendChild(track);
            cell.appendChild(pct);
            tdProgress.appendChild(cell);
        } else {
            tdProgress.textContent = '—';
        }

        // ETA
        const tdEta = document.createElement('td');
        tdEta.textContent = ch.eta_seconds != null ? _formatEta(ch.eta_seconds) : '—';

        row.appendChild(tdStatus);
        row.appendChild(tdDut);
        row.appendChild(tdProject);
        row.appendChild(tdProgress);
        row.appendChild(tdEta);
        tbody.appendChild(row);
    }
    table.appendChild(tbody);
    return table;
}

/**
 * Formátuje ETA v sekundách na čitelný řetězec.
 *
 * @param {number} seconds
 * @returns {string}
 */
function _formatEta(seconds) {
    if (seconds <= 0) return 'Dokončeno';
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    if (h > 0) return `${h}\u00a0h\u00a0${m}\u00a0min`;
    return `${m}\u00a0min`;
}

/**
 * Formátuje ISO 8601 datetime na krátký lokální formát (datum + čas).
 *
 * @param {string} isoString - ISO 8601 řetězec.
 * @returns {string}
 */
function _formatDatetime(isoString) {
    if (!isoString) return '—';
    const d = new Date(isoString);
    if (isNaN(d.getTime())) return isoString;
    return d.toLocaleString('cs-CZ', {
        day:    '2-digit',
        month:  '2-digit',
        year:   'numeric',
        hour:   '2-digit',
        minute: '2-digit',
    });
}

/**
 * Skryje modal overlay.
 *
 * @returns {void}
 */
export function hideModal() {
    document.getElementById('modal-overlay')?.classList.remove('visible');
}
