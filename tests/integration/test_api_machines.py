"""
Integrační testy pro REST API endpointy strojů.

Testují kompletní cestu: HTTP požadavek → router → repository → SQLite.
Simulátor je inicializován s in-memory DB a dlouhým tick intervalem.
"""

# =============================================================================
# IMPORTS
# =============================================================================

from fastapi.testclient import TestClient

from backend.core.models import MachineStatus

# =============================================================================
# TESTY — GET /api/machines
# =============================================================================


def test_get_machines_returns_200(client: TestClient):
    """GET /api/machines musí vrátit HTTP 200."""
    response = client.get("/api/machines")
    assert response.status_code == 200


def test_get_machines_returns_data_list(client: TestClient):
    """GET /api/machines musí vrátit neprázdný seznam strojů."""
    response = client.get("/api/machines")
    body = response.json()
    assert "data" in body
    assert "error" in body
    assert body["error"] is None
    assert isinstance(body["data"], list)
    assert len(body["data"]) > 0


def test_get_machines_each_has_required_fields(client: TestClient):
    """Každý stroj ve výsledku musí mít povinná pole."""
    response = client.get("/api/machines")
    machines = response.json()["data"]
    required_fields = {"id", "display_name", "state"}
    for machine in machines:
        for field in required_fields:
            assert field in machine, f"Chybí pole '{field}' u stroje {machine.get('id')}"


def test_get_machines_state_values_are_valid(client: TestClient):
    """Všechny stavy strojů musí být platné hodnoty MachineStatus."""
    response = client.get("/api/machines")
    valid_states = {s.value for s in MachineStatus}
    for machine in response.json()["data"]:
        state = machine.get("state")
        assert state in valid_states, f"Neplatný stav '{state}' u stroje {machine['id']}"


# =============================================================================
# TESTY — GET /api/machines/{id}/history
# =============================================================================


def test_get_history_returns_200_for_existing_machine(client: TestClient):
    """GET /api/machines/{id}/history musí vrátit 200 pro existující stroj."""
    machines = client.get("/api/machines").json()["data"]
    machine_id = machines[0]["id"]

    response = client.get(f"/api/machines/{machine_id}/history")
    assert response.status_code == 200


def test_get_history_contains_machine_and_history_keys(client: TestClient):
    """Odpověď musí obsahovat klíče 'machine' a 'history'."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    body = client.get(f"/api/machines/{machine_id}/history").json()

    assert "data" in body
    assert "machine" in body["data"]
    assert "history" in body["data"]
    assert isinstance(body["data"]["history"], list)


def test_get_history_returns_404_for_unknown_machine(client: TestClient):
    """GET /api/machines/{id}/history musí vrátit 404 pro neznámé ID."""
    response = client.get("/api/machines/neexistuje-999/history")
    assert response.status_code == 404


def test_get_history_404_does_not_leak_internal_error(client: TestClient):
    """404 odpověď nesmí obsahovat stack trace ani interní chybové zprávy."""
    response = client.get("/api/machines/neexistuje-999/history")
    body = response.text.lower()
    assert "traceback" not in body
    assert "exception" not in body


# =============================================================================
# TESTY — POST /api/machines/{id}/reset-fault
# =============================================================================


def _get_fault_machine_id(client: TestClient):
    """Helper: najde první stroj ve stavu FAULT."""
    machines = client.get("/api/machines").json()["data"]
    for m in machines:
        if m.get("state") == MachineStatus.FAULT.value:
            return m["id"]
    return None


def _get_running_machine_id(client: TestClient):
    """Helper: najde první stroj ve stavu RUNNING."""
    machines = client.get("/api/machines").json()["data"]
    for m in machines:
        if m.get("state") == MachineStatus.RUNNING.value:
            return m["id"]
    return None


def test_reset_fault_returns_200_for_fault_machine(client: TestClient):
    """POST /reset-fault musí vrátit 200 pokud je stroj ve stavu FAULT."""
    fault_id = _get_fault_machine_id(client)
    if fault_id is None:
        pytest.skip("Žádný stroj ve stavu FAULT v aktuální simulaci.")

    response = client.post(
        f"/api/machines/{fault_id}/reset-fault",
        json={"note": "Test reset"},
    )
    assert response.status_code == 200


def test_reset_fault_returns_404_for_unknown_machine(client: TestClient):
    """POST /reset-fault musí vrátit 404 pro neznámé ID."""
    response = client.post(
        "/api/machines/neexistuje-999/reset-fault",
        json={"note": "Test"},
    )
    assert response.status_code == 404


def test_reset_fault_returns_422_for_non_fault_machine(client: TestClient):
    """POST /reset-fault musí vrátit 422 pokud stroj není ve stavu FAULT."""
    running_id = _get_running_machine_id(client)
    if running_id is None:
        pytest.skip("Žádný stroj ve stavu RUNNING v aktuální simulaci.")

    response = client.post(
        f"/api/machines/{running_id}/reset-fault",
        json={"note": "Test"},
    )
    assert response.status_code == 422
