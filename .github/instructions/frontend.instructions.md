---
description: "Use when creating or editing frontend files: HTML, CSS, JavaScript dashboard components, WebSocket client, API calls. Covers industrial dark theme design system, vanilla CSS conventions, real-time UI updates, and accessibility rules."
applyTo: "frontend/**"
---

# Frontend — Vanilla HTML/CSS/JS konvence

## Design systém — industriální dark theme

Všechny barvy, spacing a efekty jsou definovány jako CSS custom properties v `css/variables.css`.
**Nikdy nepoužívej hardcoded hodnoty barev nebo rozměrů v komponentách.**

### Barevná paleta stavů strojů
```css
--state-running:     #00e676;   /* zelená — stroj vyrábí */
--state-stopped:     #90a4ae;   /* šedá — zastaven */
--state-fault:       #ff1744;   /* červená — porucha */
--state-maintenance: #ffab00;   /* žlutá — údržba */
--state-offline:     #455a64;   /* tmavá — nedostupný */

/* Glow efekty pro LED indikátory */
--glow-running:      0 0 12px #00e676, 0 0 24px #00e67640;
--glow-fault:        0 0 12px #ff1744, 0 0 24px #ff174440;
--glow-maintenance:  0 0 12px #ffab00, 0 0 24px #ffab0040;
```

### Struktura pozadí
```css
--bg-primary:   #0d1117;   /* hlavní pozadí */
--bg-surface:   #161b22;   /* karty, panely */
--bg-elevated:  #21262d;   /* hover, modal */
--border:       #30363d;   /* ohraničení */
--text-primary: #e6edf3;
--text-muted:   #8b949e;
```

## JavaScript — struktura souborů

Každý JS soubor musí začínat JSDoc komentářem modulu:

```javascript
/**
 * @module dashboard
 * @description Hlavní logika dashboardu — inicializace, update cyklu, správa karet strojů.
 * Komunikuje s api.js, renderuje komponenty z components.js.
 */
```

### JSDoc pro každou exportovanou funkci
```javascript
/**
 * Aktualizuje vizuální stav karty stroje na základě příchozích dat.
 *
 * @param {string} machineId - ID stroje (např. "linkaA-pc01")
 * @param {MachineState} state - Nový stav stroje
 * @returns {void}
 */
function updateMachineCard(machineId, state) { ... }
```

### Modulové soubory a jejich odpovědnosti
| Soubor | Odpovědnost |
|--------|-------------|
| `api.js` | WebSocket připojení, REST volání, reconnect logika |
| `dashboard.js` | Inicializace UI, správa stavu aplikace, event handlery |
| `components.js` | Čisté funkce vracející DOM elementy (karty, LED, modal) |
| `state.js` | Lokální stav aplikace (aktuální data strojů, filtrování) |

## Animace — pravidla

- **Vždy CSS transitions**, ne JavaScript `setInterval` pro vizuální efekty.
- Přechod stavu: `transition: background-color 0.4s ease, box-shadow 0.4s ease`.
- Stav FAULT: CSS `@keyframes` pulse animace (blikání LED) — NE JavaScript.
- Nové položky v historii: `animation: slideIn 0.3s ease`.
- Nepoužívej `transition: all` — specifikuj konkrétní vlastnosti.

## Responsivní grid

```css
/* Automaticky přizpůsobí počet sloupců dle dostupné šířky */
.machines-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: var(--spacing-md);
}
```

## Error handling v UI

- Nikdy nezobrazuj technické chybové zprávy uživateli.
- WebSocket disconnect → viditelný status banner nahoře s textem "Připojování...".
- Chybějící data stroje → karta zůstane zobrazena se stavem OFFLINE, ne odstraněna.
- Timeout volání API → uživatelsky přívětivá hláška + tlačítko "Zkusit znovu".

```javascript
// Správně — přívětivá hláška
showError("Nepodařilo se načíst data. Zkontrolujte připojení.");

// Špatně — nikdy
console.error(err); // bez uživatelského feedbacku
alert(err.message); // surová technická zpráva
```

## Přístupnost (základní)

- Každý stavový indikátor musí mít `aria-label` s textovým popisem stavu.
- Barevné rozlišení stavu VŽDY doplněno textem nebo ikonou (barvoslepost).
- Klávesová navigace na interaktivních prvcích (`tabindex`, `role="button"`).
- Kontrastní poměr textu min. 4.5:1 (WCAG AA).

## Zakázáno

- Žádné externí CSS frameworky (Bootstrap, Tailwind, Material UI).
- Žádné JS frameworky (React, Vue, Angular) — vanilla JS + DOM API.
- Žádné inline styly v HTML nebo JS (výjimka: dynamicky vypočítané hodnoty).
- `document.write()`, `innerHTML` s nevalidovanými daty (XSS riziko — vždy `textContent`).
