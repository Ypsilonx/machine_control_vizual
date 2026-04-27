/**
 * @module components
 * @description Čisté funkce vracející DOM elementy — karta stroje, LED, modal.
 * Žádný stav, žádná komunikace se serverem. Pouze vytváření a aktualizace DOM.
 * Používá textContent místo innerHTML pro bezpečnost (XSS prevence).
 */

/**
 * Mapování stavu stroje na CSS třídu LED indikátoru.
 * @type {Object.<string, string>}
 */
const STATE_TO_LED = {
    RUNNING:     'led--running',
    STOPPED:     'led--stopped',
    FAULT:       'led--fault',
    MAINTENANCE: 'led--maintenance',
    OFFLINE:     'led--offline',
};

/**
 * Mapování stavu na čitelný český popis.
 * @type {Object.<string, string>}
 */
const STATE_LABELS = {
    RUNNING:     'Vyrábí',
    STOPPED:     'Zastaven',
    FAULT:       'Porucha',
    MAINTENANCE: 'Údržba',
    OFFLINE:     'Offline',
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
    card.dataset.state = machine.state ?? 'OFFLINE';

    // Pozice na mapě
    card.style.left = `${machine.pos_x ?? 50}%`;
    card.style.top  = `${machine.pos_y ?? 50}%`;
    card.style.transform = 'translate(-50%, -50%)';

    // Přístupnost
    card.setAttribute('role', 'button');
    card.setAttribute('tabindex', '0');
    card.setAttribute('aria-label', `${machine.display_name}, stav: ${STATE_LABELS[machine.state] ?? machine.state}`);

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
    const state = machine.state ?? 'OFFLINE';
    card.dataset.state = state;
    card.setAttribute('aria-label', `${machine.display_name}, stav: ${STATE_LABELS[state] ?? state}`);

    // LED
    const led = card.querySelector('.led');
    if (led) {
        led.className = `led ${STATE_TO_LED[state] ?? 'led--offline'}`;
        led.setAttribute('aria-label', STATE_LABELS[state] ?? state);
    }

    // Stav text
    const stateEl = card.querySelector('.machine-card__state');
    if (stateEl) {
        stateEl.className = `machine-card__state machine-card__state--${state.toLowerCase()}`;
        stateEl.textContent = STATE_LABELS[state] ?? state;
    }

    // Program
    const programEl = card.querySelector('.machine-card__program');
    if (programEl) {
        programEl.textContent = machine.program_name ?? '';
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
    const state = machine.state ?? 'OFFLINE';
    led.className = `led ${STATE_TO_LED[state] ?? 'led--offline'}`;
    led.setAttribute('aria-label', STATE_LABELS[state] ?? state);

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

    const state = machine.state ?? 'OFFLINE';

    const stateEl = document.createElement('span');
    stateEl.className = `machine-card__state machine-card__state--${state.toLowerCase()}`;
    stateEl.textContent = STATE_LABELS[state] ?? state;

    const programEl = document.createElement('span');
    programEl.className = 'machine-card__program';
    programEl.textContent = machine.program_name ?? '';

    footer.appendChild(stateEl);
    footer.appendChild(programEl);
    return footer;
}

// -------------------------------------------------------------------------
// FAULT Modal
// -------------------------------------------------------------------------

/**
 * Zobrazí modal pro reset FAULT stavu stroje.
 *
 * @param {import('./state.js').MachineData} machine - Stroj ve stavu FAULT.
 * @param {function(): void} onConfirm - Callback při potvrzení resetu.
 * @returns {void}
 */
export function showFaultModal(machine, onConfirm) {
    const overlay = document.getElementById('modal-overlay');
    const title   = document.getElementById('modal-title');
    const body    = document.getElementById('modal-body');
    const btnConfirm = document.getElementById('modal-confirm');
    const btnCancel  = document.getElementById('modal-cancel');

    if (!overlay || !title || !body || !btnConfirm || !btnCancel) return;

    title.textContent = `Porucha: ${machine.display_name}`;
    body.textContent  = machine.note
        ? `Hlášení: ${machine.note}\n\nChceš resetovat stroj do stavu ZASTAVEN?`
        : 'Stroj hlásí poruchu. Chceš ho resetovat do stavu ZASTAVEN?';

    // Klonování tlačítka odstraní staré event listenery
    const newConfirm = btnConfirm.cloneNode(true);
    btnConfirm.replaceWith(newConfirm);
    const newCancel = btnCancel.cloneNode(true);
    btnCancel.replaceWith(newCancel);

    newConfirm.addEventListener('click', () => {
        hideModal();
        onConfirm();
    });
    newCancel.addEventListener('click', hideModal);

    overlay.classList.add('visible');
    newConfirm.focus();
}

/**
 * Skryje modal overlay.
 *
 * @returns {void}
 */
export function hideModal() {
    document.getElementById('modal-overlay')?.classList.remove('visible');
}
