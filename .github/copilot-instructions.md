# MachineViz — Project Guidelines

> Interní monitorovací dashboard pro průmyslové sítě. Firemní software — musí být robustní,
> vizuálně přitažlivý a srozumitelný i pro netechnické uživatele.
> Viz `docs/ARCHITECTURE.md` pro systémový přehled a `ROADMAP.md` pro plán fází.

---

## Pracovní pravidla — POVINNÉ pro Copilota

- **Krok za krokem.** Nikdy nepřeskakuj fáze. Každý krok musí být hotov a otestován,
  než začne další.
- **Žádné vymýšlení bez souhlasu.** Nevytváří se žádný kód, soubor ani feature,
  které uživatel explicitně neschválil.
- **Vždy nejdřív vysvětli, pak dělej.** Před každou implementací popiš co a proč —
  uživatel musí souhlasit.
- **Po každém kroku = ověření.** Spusť server / testy / zobraz výstup, aby uživatel
  viděl že věc funguje, než půjdeme dál.
- **Jeden commit = jeden logický celek.** Nepushuj rozestavěný kód.

---

## Architecture — pevná pravidla

- **GUI a backend jsou přísně odděleny.** Frontend komunikuje výhradně přes REST API a WebSocket.
  Žádný business logic, přístup k DB ani MQTT kód nesmí být ve frontendu.
- **MQTT je za rozhraním.** `MQTTClientInterface` definuje kontrakt. Simulátor i reálný klient
  implementují stejné rozhraní — swap bez dotyku ostatního kódu.
- **Každý soubor = jedna odpovědnost.** Žádné monolitické moduly.
- **Nová feature = nový modul.** Nerozšiřuj existující soubory za jejich odpovědnost.

---

## Struktura projektu

```
backend/
  core/          # Doménové modely, enums, typy — žádné side-effecty
  simulation/    # Simulátor stavů strojů (implementuje MQTTClientInterface)
  mqtt/          # MQTT interface + budoucí reálný klient
  api/           # FastAPI routery, WebSocket endpointy
  db/            # Databázová vrstva (SQLite) — repozitory pattern
  config.py      # Konfigurace aplikace (env + defaults)
  main.py        # Entry point — pouze kompozice, žádná logika
frontend/
  index.html
  css/           # Styly oddělené dle komponent
  js/            # Každý modul = jeden soubor
tests/
  unit/          # Testování business logiky bez I/O
  integration/   # Testování API endpoints
```

---

## Konvence pro Python soubory (backend)

Každý Python modul musí mít tyto sekce v tomto pořadí (přidej jen relevantní):

```python
# =============================================================================
# IMPORTS
# =============================================================================

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

# =============================================================================
# MODELS / TYPES
# =============================================================================

# =============================================================================
# CORE LOGIC
# =============================================================================

# =============================================================================
# HELPERS / UTILITIES
# =============================================================================
```

---

## Dokumentace — povinná

- **Python:** Každá veřejná funkce, třída a modul musí mít docstring.
  Formát: účel, parametry (`Args:`), návratová hodnota (`Returns:`), výjimky (`Raises:`).
- **JavaScript:** JSDoc pro každou exportovanou funkci a třídu.
- **Komentáře v kódu:** popisují ZÁMĚR (proč), nikoli mechaniku (co).

---

## Error handling — firemní standard

Jedná se o software pro nevytechnické uživatele v průmyslovém prostředí.

- **Všechny systémové hranice** (síť, I/O, DB, parsování vstupu) musí mít explicitní ošetření chyb.
- **Uživatel nesmí nikdy vidět stack trace.** UI zobrazuje přívětivé chybové hlášky.
- **Každá chyba musí být zalogována** s kontextem (co se dělalo, s jakými daty).
- **Graceful degradation:** chyba jednoho stroje nesmí rozbít celý dashboard.
- **Timeout handling:** síťové operace mají vždy explicitní timeout.

---

## UI/UX — design principy

Cíl: dashboard který zaujme i nevytechnické uživatele, ale zůstane přehledný.

- **Industriální dark theme** — tmavé pozadí, výrazné barevné LED indikátory s glow efektem.
- **Smooth animace** pro přechody stavů (CSS transitions, ne přepínání tříd bez animace).
- **Žádné externí CSS frameworky** — vanilla CSS s CSS custom properties (proměnnými).
- **Responsivní grid** — funguje na monitoru v hale i na laptopů technika.
- **Stav je vždy viditelný** — barva, ikona i text popisují stav (ne jen barva).
- **Chybové stavy v UI** jsou červeně zvýrazněny s jasným textem akce (ne jen "Error").

---

## Testování

- **Unit testy** pro veškerou business logiku v `backend/core/` a `backend/simulation/`.
- **Integrační testy** pro každý API endpoint (alespoň happy path + error case).
- **Testy simulátoru** ověřují, že generovaná data odpovídají schématu (stejný formát jako MQTT).
- Testy nesmí záviset na pořadí spouštění.
- Každý test má jasný popis co testuje (`def test_machine_state_transitions_to_offline_on_timeout`).

---

## Rozšiřitelnost — budoucí features

Systém je navržen pro postupné přidávání funkcí. Při každé nové feature:

1. Definuj rozhraní/kontrakt PŘED implementací.
2. Backend feature = nový router + nová DB vrstva + nový modul v `core/`.
3. Frontend feature = nová JS komponenta + rozšíření `api.js` o nové volání.
4. Každá nová feature musí mít testy.

**Plánované budoucí funkce** (viz ROADMAP.md):
- Reálný MQTT klient (výměna simulátoru)
- Autentizace a uživatelské role
- Email/webhook alerting při FAULT stavu
- Historie stavů s grafy
- Konfigurace strojů přes UI

---

## Virtuální prostředí — POVINNÉ pravidlo pro Copilota

Projekt používá `.venv` v kořenové složce. **Copilot MUSÍ vždy používat Python a nástroje z `.venv`.**

```powershell
# Aktivace venv (PowerShell — Windows)
.\.venv\Scripts\Activate.ps1

# Pokud aktivace selže, použij přímou cestu — nikdy systémový Python:
.\.venv\Scripts\python.exe   # místo python
.\.venv\Scripts\pip.exe      # místo pip
.\.venv\Scripts\pytest.exe   # místo pytest
.\.venv\Scripts\uvicorn.exe  # místo uvicorn
```

**Proč:** Systémový Python nemusí mít nainstalované závislosti projektu.
Každý příkaz spouštěný Copilotem v terminálu musí používat binárky z `.venv\Scripts\`.

---

## Build & spuštění

```powershell
# Aktivace prostředí (jednou na sezení)
.\.venv\Scripts\Activate.ps1

# Instalace / aktualizace závislostí
.\.venv\Scripts\pip install -r requirements.txt

# Spuštění vývojového serveru
.\.venv\Scripts\uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# Testy
.\.venv\Scripts\pytest tests/ -v

# Testy s pokrytím
.\.venv\Scripts\pytest tests/ --cov=backend --cov-report=term-missing
```
