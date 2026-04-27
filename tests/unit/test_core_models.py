"""
Unit testy pro backend/core/models.py a backend/core/schemas.py.

Testují doménové modely a validaci schémat bez jakéhokoli I/O.
Žádná databáze, žádná síť — čistá logika.
"""

# =============================================================================
# IMPORTS
# =============================================================================

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from backend.core.models import (
    ALLOWED_TRANSITIONS,
    OFFLINE_TIMEOUT_SECONDS,
    Machine,
    MachineCurrentState,
    MachineStatus,
)
from backend.core.schemas import MQTTHeartbeatPayload, MQTTStatusPayload, validate_mqtt_payload

# =============================================================================
# HELPERS
# =============================================================================

NOW = datetime(2026, 4, 27, 10, 0, 0, tzinfo=timezone.utc)  # pevný čas pro deterministické testy


def make_current_state(
    status: MachineStatus = MachineStatus.RUNNING,
    state_since_offset_secs: int = 0,
    last_seen_offset_secs: int = 0,
) -> MachineCurrentState:
    """Vytvoří MachineCurrentState s časem relativním k NOW."""
    return MachineCurrentState(
        machine_id="test-01",
        status=status,
        state_since=NOW - timedelta(seconds=state_since_offset_secs),
        last_seen=NOW - timedelta(seconds=last_seen_offset_secs),
    )


# =============================================================================
# TESTY — MachineStatus enum
# =============================================================================


def test_machine_status_has_all_required_values():
    """Enum musí obsahovat přesně 5 definovaných stavů."""
    expected = {"RUNNING", "STOPPED", "FAULT", "MAINTENANCE", "OFFLINE"}
    actual = {s.value for s in MachineStatus}
    assert actual == expected


def test_machine_status_is_string_serializable():
    """MachineStatus dědí z str — musí jít přímo použít jako string."""
    assert MachineStatus.RUNNING == "RUNNING"
    assert MachineStatus.FAULT == "FAULT"


# =============================================================================
# TESTY — ALLOWED_TRANSITIONS
# =============================================================================


def test_fault_state_has_no_allowed_transitions():
    """FAULT je lepivý stav — nesmí mít žádné povolené odchozí přechody."""
    assert ALLOWED_TRANSITIONS[MachineStatus.FAULT] == set()


def test_running_can_transition_to_fault():
    """Ze stavu RUNNING musí být možný přechod do FAULT."""
    assert MachineStatus.FAULT in ALLOWED_TRANSITIONS[MachineStatus.RUNNING]


def test_running_can_transition_to_offline():
    """Ze stavu RUNNING musí být možný přechod do OFFLINE (ztráta komunikace)."""
    assert MachineStatus.OFFLINE in ALLOWED_TRANSITIONS[MachineStatus.RUNNING]


def test_offline_can_only_transition_to_running_or_stopped():
    """Z OFFLINE lze přejít pouze do RUNNING nebo STOPPED (ne rovnou do FAULT)."""
    allowed = ALLOWED_TRANSITIONS[MachineStatus.OFFLINE]
    assert allowed == {MachineStatus.RUNNING, MachineStatus.STOPPED}


def test_all_states_are_in_transition_map():
    """Každý stav musí mít záznam v mapě přechodů (i kdyby prázdný)."""
    for status in MachineStatus:
        assert status in ALLOWED_TRANSITIONS, f"Stav {status} chybí v ALLOWED_TRANSITIONS"


# =============================================================================
# TESTY — Machine model
# =============================================================================


def test_machine_model_accepts_valid_data():
    """Machine model musí přijmout validní data."""
    machine = Machine(id="linkaA-pc01", display_name="Linka A – Stanice 1")
    assert machine.id == "linkaA-pc01"
    assert machine.display_name == "Linka A – Stanice 1"
    assert isinstance(machine.created_at, datetime)


def test_machine_model_rejects_missing_id():
    """Machine model musí odmítnout chybějící ID."""
    with pytest.raises(ValidationError):
        Machine(display_name="Bez ID")


def test_machine_model_rejects_missing_display_name():
    """Machine model musí odmítnout chybějící display_name."""
    with pytest.raises(ValidationError):
        Machine(id="test-01")


# =============================================================================
# TESTY — MachineCurrentState
# =============================================================================


def test_seconds_in_current_state_returns_positive_value():
    """Metoda seconds_in_current_state musí vracet kladné číslo."""
    state = MachineCurrentState(
        machine_id="test-01",
        status=MachineStatus.RUNNING,
        state_since=datetime.now(timezone.utc) - timedelta(seconds=120),
        last_seen=datetime.now(timezone.utc),
    )
    assert state.seconds_in_current_state() >= 100


def test_is_communication_lost_returns_true_after_timeout():
    """
    Stroj musí být považován za offline pokud last_seen je starší
    než OFFLINE_TIMEOUT_SECONDS.
    """
    state = MachineCurrentState(
        machine_id="test-01",
        status=MachineStatus.RUNNING,
        state_since=datetime.now(timezone.utc) - timedelta(seconds=200),
        last_seen=datetime.now(timezone.utc) - timedelta(seconds=OFFLINE_TIMEOUT_SECONDS + 1),
    )
    assert state.is_communication_lost() is True


def test_is_communication_lost_returns_false_within_timeout():
    """Stroj nesmí být označen offline pokud komunikoval nedávno."""
    state = MachineCurrentState(
        machine_id="test-01",
        status=MachineStatus.RUNNING,
        state_since=datetime.now(timezone.utc) - timedelta(seconds=10),
        last_seen=datetime.now(timezone.utc) - timedelta(seconds=10),
    )
    assert state.is_communication_lost() is False


# =============================================================================
# TESTY — MQTTStatusPayload schéma
# =============================================================================


def test_mqtt_payload_accepts_valid_data():
    """Validní MQTT payload musí projít bez chyby."""
    payload = MQTTStatusPayload(
        machine_id="linkaA-pc01",
        status=MachineStatus.RUNNING,
        state_since=NOW,
        timestamp=NOW,
    )
    assert payload.machine_id == "linkaA-pc01"
    assert payload.status == MachineStatus.RUNNING
    assert payload.program_name is None
    assert payload.note is None


def test_mqtt_payload_accepts_optional_fields():
    """Payload s program_name a note musí projít validací."""
    payload = MQTTStatusPayload(
        machine_id="test-01",
        status=MachineStatus.FAULT,
        program_name="Program_v1",
        note="Porucha motoru č. 3",
        state_since=NOW,
        timestamp=NOW,
    )
    assert payload.program_name == "Program_v1"
    assert payload.note == "Porucha motoru č. 3"


def test_mqtt_payload_rejects_invalid_status():
    """Payload s neznámým stavem musí být odmítnut."""
    with pytest.raises(ValidationError):
        MQTTStatusPayload(
            machine_id="test-01",
            status="NEZNAMY_STAV",
            state_since=NOW,
            timestamp=NOW,
        )


def test_mqtt_payload_rejects_missing_machine_id():
    """Payload bez machine_id musí být odmítnut."""
    with pytest.raises(ValidationError):
        MQTTStatusPayload(
            status=MachineStatus.RUNNING,
            state_since=NOW,
            timestamp=NOW,
        )


def test_mqtt_payload_note_max_length():
    """Poznámka delší než 500 znaků musí být odmítnuta."""
    with pytest.raises(ValidationError):
        MQTTStatusPayload(
            machine_id="test-01",
            status=MachineStatus.RUNNING,
            note="x" * 501,
            state_since=NOW,
            timestamp=NOW,
        )


# =============================================================================
# TESTY — validate_mqtt_payload helper
# =============================================================================


def test_validate_mqtt_payload_parses_valid_dict():
    """validate_mqtt_payload musí správně parsovat validní dict."""
    raw = {
        "machine_id": "linkaA-pc01",
        "status": "RUNNING",
        "state_since": "2026-04-27T06:00:00",
        "timestamp": "2026-04-27T08:23:11",
    }
    result = validate_mqtt_payload(raw)
    assert isinstance(result, MQTTStatusPayload)
    assert result.status == MachineStatus.RUNNING


def test_validate_mqtt_payload_raises_on_invalid_dict():
    """validate_mqtt_payload musí vyhodit ValidationError pro neplatný dict."""
    with pytest.raises(ValidationError):
        validate_mqtt_payload({"machine_id": "test", "status": "SPATNE"})


# =============================================================================
# TESTY — MQTTHeartbeatPayload
# =============================================================================


def test_heartbeat_payload_accepts_valid_data():
    """Heartbeat payload musí přijmout validní data."""
    hb = MQTTHeartbeatPayload(machine_id="test-01", timestamp=NOW)
    assert hb.machine_id == "test-01"
    assert hb.agent_uptime_secs is None


def test_heartbeat_payload_rejects_negative_uptime():
    """Záporný uptime musí být odmítnut (ge=0 constraint)."""
    with pytest.raises(ValidationError):
        MQTTHeartbeatPayload(machine_id="test-01", timestamp=NOW, agent_uptime_secs=-1)
