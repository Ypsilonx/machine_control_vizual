---
description: "Use when writing unit tests, integration tests, or test fixtures for MachineViz. Covers naming conventions, test isolation, fixture patterns, MQTT simulation mocking, and API endpoint testing."
applyTo: "tests/**"
---

# Testování — konvence a pravidla

## Struktura testů

```
tests/
  unit/
    test_machine_models.py      # core/ modely a validace
    test_simulator.py           # simulátor generuje správná data
    test_state_machine.py       # přechody stavů
    test_db_repository.py       # DB vrstva (s in-memory SQLite)
  integration/
    test_api_machines.py        # GET /api/machines
    test_api_history.py         # GET /api/machines/{id}/history
    test_websocket.py           # WebSocket push při změně stavu
  conftest.py                   # sdílené fixtures
```

## Pojmenování testů

Název musí popisovat co testuje, za jaké podmínky a co očekává:

```python
# Správně
def test_machine_state_transitions_to_offline_after_heartbeat_timeout():
def test_api_returns_404_for_unknown_machine_id():
def test_simulator_payload_matches_mqtt_schema():
def test_fault_state_persists_until_explicit_reset():

# Špatně
def test_machine():
def test_api_error():
def test_1():
```

## Test isolation — povinné

- Každý test musí být nezávislý na pořadí spouštění.
- Databáze: in-memory SQLite, nová instance pro každý test (fixture scope=`function`).
- Simulátor: mockovaný seed pro deterministické výsledky.
- Žádné globální proměnné mutované mezi testy.

```python
# conftest.py
import pytest
from backend.db.database import create_db_engine

@pytest.fixture
def db_engine():
    """In-memory SQLite engine — izolovaný pro každý test."""
    engine = create_db_engine(":memory:")
    yield engine
    engine.dispose()

@pytest.fixture
def api_client(db_engine):
    """FastAPI TestClient s izolovanou DB."""
    from backend.main import create_app
    app = create_app(db_engine=db_engine)
    from fastapi.testclient import TestClient
    return TestClient(app)
```

## Unit testy — pravidla

- Testují čistou logiku bez I/O (žádná síť, žádná DB, žádný filesystem).
- Simulátor a MQTT klient jsou mockované pomocí `unittest.mock.MagicMock`.
- Každý test má sekce: Arrange → Act → Assert (odděleny prázdnou řádkou).

```python
def test_simulator_generates_valid_machine_state():
    """Simulátor musí generovat payload odpovídající MQTTSchema."""
    # Arrange
    simulator = MachineSimulator(machine_id="test-01", seed=42)

    # Act
    payload = simulator.generate_status_payload()

    # Assert
    assert payload["machine_id"] == "test-01"
    assert payload["state"] in [s.value for s in MachineStatus]
    assert "state_since" in payload
```

## Integrační testy — pravidla

- Používají `fastapi.testclient.TestClient` (synchronní, žádný subprocess).
- Vždy testují: happy path + chybový případ (neexistující ID, chybná data).
- WebSocket testy používají `TestClient` jako context manager.

```python
def test_get_machines_returns_empty_list_on_fresh_db(api_client):
    """Čerstvá DB musí vracet prázdný seznam strojů."""
    response = api_client.get("/api/machines")
    assert response.status_code == 200
    assert response.json()["data"] == []

def test_get_machine_returns_404_for_unknown_id(api_client):
    """Neexistující machine_id musí vrátit 404, ne 500."""
    response = api_client.get("/api/machines/neexistuje-999")
    assert response.status_code == 404
```

## Co MUSÍ mít testy pokryté

- [ ] Všechny přechody stavů strojů (RUNNING → FAULT, OFFLINE atd.)
- [ ] Validace MQTT payload schématu (povinná pole, typy, enum hodnoty)
- [ ] Watchdog: stroj přejde do OFFLINE po vypršení heartbeat timeoutu
- [ ] Každý REST endpoint: happy path + 404 + neplatný vstup
- [ ] WebSocket: příjem zprávy při změně stavu stroje
- [ ] DB repozitory: uložení, načtení, duplicitní záznam

## Spouštění testů

```bash
# Všechny testy
pytest tests/ -v

# Jen unit testy
pytest tests/unit/ -v

# S pokrytím
pytest tests/ --cov=backend --cov-report=term-missing

# Konkrétní soubor
pytest tests/unit/test_simulator.py -v
```
