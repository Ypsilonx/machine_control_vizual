"""
Integracni testy pro REST API endpointy testovacich stanic.

Testuji kompletni cestu: HTTP pozadavek -> router -> repository -> SQLite.
Simulator je inicializovan s in-memory DB a dlouhym tick intervalem.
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
    """GET /api/machines musi vratit HTTP 200."""
    response = client.get("/api/machines")
    assert response.status_code == 200


def test_get_machines_returns_data_list(client: TestClient):
    """GET /api/machines musi vratit neprazdny seznam stanic."""
    response = client.get("/api/machines")
    body = response.json()
    assert "data" in body
    assert "error" in body
    assert body["error"] is None
    assert isinstance(body["data"], list)
    assert len(body["data"]) > 0


def test_get_machines_each_has_required_fields(client: TestClient):
    """Kazda stanice ve vysledku musi mit povinna pole."""
    response = client.get("/api/machines")
    machines = response.json()["data"]
    required_fields = {"id", "display_name", "state"}
    for machine in machines:
        for field in required_fields:
            assert field in machine


def test_get_machines_state_values_are_valid(client: TestClient):
    """Vsechny stavy stanic musi byt platne hodnoty StationStatus."""
    response = client.get("/api/machines")
    valid_states = {s.value for s in StationStatus}
    for machine in response.json()["data"]:
        state = machine.get("state")
        assert state in valid_states


def test_get_machines_each_has_channels_list(client: TestClient):
    """Kazda stanice musi obsahovat seznam testovacich kanalu."""
    response = client.get("/api/machines")
    machines = response.json()["data"]
    for machine in machines:
        assert "channels" in machine
        assert isinstance(machine["channels"], list)


def test_get_machines_channels_have_valid_fields(client: TestClient):
    """Kanaly stanic musi mit povinna pole channel_id a status."""
    response = client.get("/api/machines")
    for machine in response.json()["data"]:
        for ch in machine.get("channels", []):
            assert "channel_id" in ch
            assert "status" in ch


# =============================================================================
# TESTY — GET /api/machines/{id}/history
# =============================================================================


def test_get_history_returns_200_for_existing_machine(client: TestClient):
    """GET /api/machines/{id}/history musi vratit 200 pro existujici stanici."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    response = client.get(f"/api/machines/{machine_id}/history")
    assert response.status_code == 200


def test_get_history_contains_machine_and_history_keys(client: TestClient):
    """Odpoved musi obsahovat klice machine a history."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    body = client.get(f"/api/machines/{machine_id}/history").json()
    assert "data" in body
    assert "machine" in body["data"]
    assert "history" in body["data"]
    assert isinstance(body["data"]["history"], list)


def test_get_history_returns_404_for_unknown_machine(client: TestClient):
    """GET /api/machines/{id}/history musi vratit 404 pro neznamy ID."""
    response = client.get("/api/machines/neexistuje-999/history")
    assert response.status_code == 404


def test_get_history_404_does_not_leak_internal_error(client: TestClient):
    """404 odpoved nesmi obsahovat stack trace."""
    response = client.get("/api/machines/neexistuje-999/history")
    body = response.text.lower()
    assert "traceback" not in body
    assert "exception" not in body


# =============================================================================
# TESTY — PATCH /api/machines/{id}/position
# =============================================================================


def test_update_position_returns_200(client: TestClient):
    """PATCH /position musi vratit 200 pro existujici stanici."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    response = client.patch(
        f"/api/machines/{machine_id}/position",
        json={"pos_x": 50.0, "pos_y": 25.0},
    )
    assert response.status_code == 200


def test_update_position_returns_404_for_unknown_machine(client: TestClient):
    """PATCH /position musi vratit 404 pro neznámou stanici."""
    response = client.patch(
        "/api/machines/neexistuje-999/position",
        json={"pos_x": 50.0, "pos_y": 25.0},
    )
    assert response.status_code == 404


def test_update_position_rejects_out_of_range_values(client: TestClient):
    """PATCH /position musi odmitnout hodnoty mimo rozsah 0-100."""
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
# TESTY — GET /api/runs
# =============================================================================


def test_get_all_runs_returns_200(client: TestClient):
    """GET /api/runs musi vratit HTTP 200."""
    response = client.get("/api/runs")
    assert response.status_code == 200


def test_get_all_runs_response_structure(client: TestClient):
    """GET /api/runs musi vratit data.runs, data.total, limit, offset."""
    response = client.get("/api/runs")
    body = response.json()
    assert body["error"] is None
    data = body["data"]
    assert "runs" in data
    assert "total" in data
    assert "limit" in data
    assert "offset" in data
    assert isinstance(data["runs"], list)
    assert isinstance(data["total"], int)


def test_get_all_runs_respects_limit_param(client: TestClient):
    """GET /api/runs?limit=5 vrati nejvyse 5 zaznamu."""
    response = client.get("/api/runs?limit=5")
    body = response.json()
    assert response.status_code == 200
    assert len(body["data"]["runs"]) <= 5


def test_get_all_runs_filter_by_machine_id(client: TestClient):
    """GET /api/runs?machine_id=X vrati jen zaznamy dane stanice."""
    machine_id = client.get("/api/machines").json()["data"][0]["id"]
    response = client.get(f"/api/runs?machine_id={machine_id}")
    body = response.json()
    assert response.status_code == 200
    for run in body["data"]["runs"]:
        assert run["machine_id"] == machine_id


def test_get_all_runs_filter_unknown_machine_returns_empty(client: TestClient):
    """GET /api/runs s neznamym machine_id vrati prazdny seznam a total=0."""
    response = client.get("/api/runs?machine_id=neexistuje-xxxx")
    body = response.json()
    assert response.status_code == 200
    assert body["data"]["runs"] == []
    assert body["data"]["total"] == 0
