"""
Integrační testy pro REST API endpointy testovacích stanic.

Testují kompletní cestu: HTTP požadavek → router → repository → SQLite.
Simulátor je inicializován s in-memory DB a dlouhým tick intervalem.
"""

# =============================================================================
# IMPORTS
# =============================================================================

from fastapi.testclient import TestClient

from backend.core.models import StationStatus

# =============================================================================
# TESTY — GET /api/machines
# =============================================================================


def test_get_machines_returns_200(client: TestClient):
    """GET /api/machines musí vrátit HTTP 200."""
    response = client.get("/api/machines")
    assert response.status_code == 200


def test_get_machines_returns_data_list(client: TestClient):
    """GET /api/machines musí vrátit neprázdný seznam stanic."""
    response = client.get("/api/machines")
    body = response.json()
    assert "data" in body
    assert "error" in body
    assert body["error"] is None
    assert isinstance(body["data"], list)
    assert len(body["data"]) > 0


def test_get_machines_each_has_required_fields(client: TestClient):
    """Každá stanice ve výsledku musí mít povinná pole."""
    response = client.get("/api/machines")
    machines = response.json()["data"]
    required_fields = {"id", "display_name", "state"}
    for machine in machines:
        for field in required_fields:
            assert field in machine, f"Chybí pole '{field}' u stanice {machine.get('id')}"


def test_get_machines_state_values_are_valid(client: TestClient):
    """Všechny stavy stanic musí být platné hodnoty StationStatus."""
    response = client.get("/api/machines")
    valid_states = {s.value for s in StationStatus}
    for machine in response.json()["data"]:
        state = machine.get("state")
        assert state in valid_states, f"Neplatný stav '{state}' u stanice {machine['id']}"


def test_get_machines_each_has_channels_list(client: TestClient):
    """Každá stanice musí obsahovat seznam testovacích kanálů."""
    response = client.get("/api/machines")
    machines = response.json()["data"]
    for machine in machines:
        assert "channels" in machine, f"Chybí 'channels' u stanice {machine.get('id')}"
        assert isinstance(machine["channels"], list)


def test_get_machines_channels_have_valid_fields(client: TestClient):
    """Kanály stanic musí mít povinná pole channel_id a status."""
    response = client.get("/api/machines")
    for machine in response.json()["data"]:
        for ch in machine.get("channels", []):
            assert "channel_id" in ch, f"Chybí channel_id v kanálu stanice {machine['id']}"
            assert "status" in ch, f"Chybí status v kanálu stanice {machine['id']}"


# =============================================================================
# TESTY — GET /api/machines/{id}/history
# =============================================================================


def test_get_history_returns_200_for_existing_machine(client: TestClient):
    """GET /api/machines/{id}/history musí vrátit 200 pro existující stanici."""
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
# TESTY — PATCH /api/machines/{id}/position
# =============================================================================


def test_update_position_returns_200(client: TestClient):
    """PATCH /position musí vrátit 200 pro existující stanici."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    response = client.patch(
        f"/api/machines/{machine_id}/position",
        json={"pos_x": 50.0, "pos_y": 25.0},
    )
    assert response.status_code == 200


def test_update_position_returns_404_for_unknown_machine(client: TestClient):
    """PATCH /position musí vrátit 404 pro neznámou stanici."""
    response = client.patch(
        "/api/machines/neexistuje-999/position",
        json={"pos_x": 50.0, "pos_y": 25.0},
    )
    assert response.status_code == 404


def test_update_position_rejects_out_of_range_values(client: TestClient):
    """PATCH /position musí odmítnout hodnoty mimo rozsah 0–100."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    response = client.patch(
        f"/api/machines/{machine_id}/position",
        json={"pos_x": 150.0, "pos_y": -5.0},
    )
    assert response.status_code == 422

    body = response.text.lower()
    assert "traceback" not in body
    assert "exception" not in body


# =============================================================================
# TESTY — PATCH /api/machines/{id}/position
# =============================================================================


def test_update_position_returns_200(client: TestClient):
    """PATCH /position musí vrátit 200 pro existující stanici."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    response = client.patch(
        f"/api/machines/{machine_id}/position",
        json={"pos_x": 50.0, "pos_y": 25.0},
    )
    assert response.status_code == 200


def test_update_position_returns_404_for_unknown_machine(client: TestClient):
    """PATCH /position musí vrátit 404 pro neznámou stanici."""
    response = client.patch(
        "/api/machines/neexistuje-999/position",
        json={"pos_x": 50.0, "pos_y": 25.0},
    )
    assert response.status_code == 404


def test_update_position_rejects_out_of_range_values(client: TestClient):
    """PATCH /position musí odmítnout hodnoty mimo rozsah 0–100."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    response = client.patch(
        f"/api/machines/{machine_id}/position",
        json={"pos_x": 150.0, "pos_y": -5.0},
    )
    assert response.status_code == 422

