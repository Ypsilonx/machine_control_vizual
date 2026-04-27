---
description: "Use when creating or editing Python backend files: API endpoints, models, database layer, simulation, MQTT interface, config. Covers module structure, error handling, docstring format, and extensibility patterns."
applyTo: "backend/**"
---

# Backend — Python / FastAPI konvence

## Struktura každého modulu

Každý `.py` soubor musí mít tyto sekce v pořadí (vynech nepotřebné):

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

## Docstring formát

```python
def process_machine_state(machine_id: str, raw_payload: dict) -> MachineState:
    """
    Zpracuje příchozí MQTT payload a vrátí validovaný stav stroje.

    Args:
        machine_id: Identifikátor stroje (např. "linkaA-pc01").
        raw_payload: Surový JSON dict z MQTT zprávy.

    Returns:
        Validovaný objekt MachineState připravený k uložení do DB.

    Raises:
        ValueError: Pokud payload neobsahuje povinná pole nebo stav není platný.
        MachineNotFoundError: Pokud stroj s daným ID neexistuje v databázi.
    """
```

## Pravidla pro API routery (`backend/api/`)

- Každý router = jeden soubor (např. `machines.py`, `websocket.py`).
- Router nikdy nepřistupuje přímo k DB — volá repozitory vrstvu.
- Všechny endpointy vracejí konzistentní JSON strukturu:
  ```json
  { "data": ..., "error": null }
  { "data": null, "error": "Zpráva pro uživatele" }
  ```
- HTTP status kódy: 200 OK, 404 pro neexistující zdroj, 422 pro chybná vstupní data, 500 pro neočekávané chyby.
- Vždy validuj vstupní data přes Pydantic modely.

## Pravidla pro DB vrstvu (`backend/db/`)

- Repository pattern: jedna třída na entitu (`MachineRepository`, `StateRepository`).
- Žádné raw SQL dotazy v routerech — pouze volání repozitory metod.
- Každá metoda repozitory ošetřuje DB výjimky a loguje je.
- Migrace schématu při startu aplikace (CREATE TABLE IF NOT EXISTS).

## MQTT interface (`backend/mqtt/`)

- `MQTTClientInterface` je abstraktní báze — implementuj ji, nevolej přímo.
- Simulátor (`backend/simulation/`) implementuje stejné rozhraní jako reálný klient.
- Výměna simulátor ↔ reálný klient = jedna řádka v `main.py` (dependency injection).
- Zprávy musí vždy odpovídat schématu definovanému v `backend/core/schemas.py`.

## Error handling

```python
import logging
logger = logging.getLogger(__name__)

try:
    result = repository.get_machine(machine_id)
except DatabaseError as e:
    logger.error("Nepodařilo se načíst stroj z DB", extra={"machine_id": machine_id, "error": str(e)})
    raise HTTPException(status_code=500, detail="Nepodařilo se načíst data stroje.")
```

- Nikdy nepropaguj interní výjimky nebo stack trace do HTTP odpovědi.
- Loguj s kontextem: co se dělalo + s jakými daty.
- `logger.warning` pro očekávané situace (stroj offline), `logger.error` pro neočekávané.

## Typy a modely (`backend/core/`)

- Všechny sdílené typy (enums, Pydantic modely, dataclassy) patří do `core/`.
- `core/` nesmí importovat z `api/`, `db/` ani `simulation/` — nulová provázanost.
- Používej `enum.Enum` pro stavy strojů, ne holé stringy.
