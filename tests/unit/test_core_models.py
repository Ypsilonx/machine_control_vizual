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
    CHANNEL_TRANSITIONS,
    OFFLINE_TIMEOUT_SECONDS,
    STATION_TRANSITIONS,
    ChannelStatus,
    Machine,
    MachineCurrentState,
    StationStatus,
    TestChannel,
)
from backend.core.schemas import MQTTHeartbeatPayload, MQTTStatusPayload, validate_mqtt_payload

# =============================================================================
# HELPERS
# =============================================================================

NOW = datetime(2026, 4, 27, 10, 0, 0, tzinfo=timezone.utc)


def make_current_state(
    status: StationStatus = StationStatus.ONLINE,
    state_since_offset_secs: int = 0,
    last_seen_offset_secs: int = 0,
) -> MachineCurrentState:
    """Vytvoří MachineCurrentState s časem relativním k NOW."""
    return MachineCurrentState(
        machine_id="zkusobna-st01",
        status=status,
        state_since=NOW - timedelta(seconds=state_since_offset_secs),
        last_seen=NOW - timedelta(seconds=last_seen_offset_secs),
    )


def make_channel(status: ChannelStatus = ChannelStatus.RUNNING) -> TestChannel:
    """Vytvoří TestChannel s minimálními platnými daty."""
    return TestChannel(channel_id="slot-1", status=status)


# =============================================================================
# TESTY — StationStatus enum
# =============================================================================


def test_station_status_has_all_required_values():
    """StationStatus musí obsahovat přesně 3 definované hodnoty."""
    expected = {"ONLINE", "OFFLINE", "MAINTENANCE"}
    actual = {s.value for s in StationStatus}
    assert actual == expected


def test_station_status_is_string_serializable():
    """StationStatus dědí z str — musí jít přímo použít jako string."""
    assert StationStatus.ONLINE == "ONLINE"
    assert StationStatus.OFFLINE == "OFFLINE"


# =============================================================================
# TESTY — ChannelStatus enum
# =============================================================================


def test_channel_status_has_all_required_values():
    """ChannelStatus musí obsahovat přesně 4 definované hodnoty."""
    expected = {"RUNNING", "STOPPED", "FAULT", "COMPLETED"}
    actual = {s.value for s in ChannelStatus}
    assert actual == expected


def test_channel_status_is_string_serializable():
    """ChannelStatus dědí z str — musí jít přímo použít jako string."""
    assert ChannelStatus.RUNNING == "RUNNING"
    assert ChannelStatus.FAULT == "FAULT"


# =============================================================================
# TESTY — STATION_TRANSITIONS
# =============================================================================


def test_station_online_can_transition_to_offline():
    """Ze stavu ONLINE musí být možný přechod do OFFLINE (ztráta komunikace)."""
    assert StationStatus.OFFLINE in STATION_TRANSITIONS[StationStatus.ONLINE]


def test_station_offline_can_transition_to_online():
    """Ze stavu OFFLINE musí být možný přechod do ONLINE (reconnect)."""
    assert StationStatus.ONLINE in STATION_TRANSITIONS[StationStatus.OFFLINE]


def test_station_maintenance_can_transition_to_online_and_offline():
    """Ze stavu MAINTENANCE musí být možné přechody do ONLINE i OFFLINE."""
    allowed = STATION_TRANSITIONS[StationStatus.MAINTENANCE]
    assert StationStatus.ONLINE in allowed
    assert StationStatus.OFFLINE in allowed


def test_all_station_states_are_in_transition_map():
    """Každý stav stanice musí mít záznam v mapě přechodů."""
    for status in StationStatus:
        assert status in STATION_TRANSITIONS, f"Stav {status} chybí v STATION_TRANSITIONS"


# =============================================================================
# TESTY — CHANNEL_TRANSITIONS
# =============================================================================


def test_channel_fault_has_no_allowed_transitions():
    """FAULT kanálu je lepivý stav — žádné povolené automatické přechody."""
    assert CHANNEL_TRANSITIONS[ChannelStatus.FAULT] == set()


def test_channel_running_can_transition_to_fault():
    """Ze stavu RUNNING musí být možný přechod do FAULT."""
    assert ChannelStatus.FAULT in CHANNEL_TRANSITIONS[ChannelStatus.RUNNING]


def test_channel_running_can_transition_to_completed():
    """Ze stavu RUNNING musí být možný přechod do COMPLETED."""
    assert ChannelStatus.COMPLETED in CHANNEL_TRANSITIONS[ChannelStatus.RUNNING]


def test_channel_stopped_can_only_transition_to_running():
    """Ze stavu STOPPED lze přejít pouze do RUNNING (technik spustí test)."""
    assert CHANNEL_TRANSITIONS[ChannelStatus.STOPPED] == {ChannelStatus.RUNNING}


def test_all_channel_states_are_in_transition_map():
    """Každý stav kanálu musí mít záznam v mapě přechodů."""
    for status in ChannelStatus:
        assert status in CHANNEL_TRANSITIONS, f"Stav {status} chybí v CHANNEL_TRANSITIONS"


# =============================================================================
# TESTY — TestChannel model
# =============================================================================


def test_test_channel_accepts_minimal_valid_data():
    """TestChannel musí přijmout minimální platná data."""
    ch = TestChannel(channel_id="slot-1", status=ChannelStatus.RUNNING)
    assert ch.channel_id == "slot-1"
    assert ch.status == ChannelStatus.RUNNING
    assert ch.cycle_count == 0
    assert ch.dut_name is None


def test_test_channel_accepts_full_data():
    """TestChannel musí přijmout všechna volitelná pole."""
    ch = TestChannel(
        channel_id="slot-2",
        status=ChannelStatus.RUNNING,
        dut_name="Seat System A4-Pro",
        project_number="PRJ-2026-047",
        cycle_count=14500,
        cycle_target=50000,
        progress_pct=29.0,
        eta_seconds=82800,
    )
    assert ch.dut_name == "Seat System A4-Pro"
    assert ch.progress_pct == 29.0


def test_test_channel_rejects_negative_cycles():
    """TestChannel musí odmítnout záporný počet cyklů."""
    with pytest.raises(ValidationError):
        TestChannel(channel_id="slot-1", status=ChannelStatus.RUNNING, cycle_count=-1)


def test_test_channel_rejects_progress_over_100():
    """TestChannel musí odmítnout progress_pct > 100."""
    with pytest.raises(ValidationError):
        TestChannel(channel_id="slot-1", status=ChannelStatus.RUNNING, progress_pct=101.0)


# =============================================================================
# TESTY — Machine model
# =============================================================================


def test_machine_model_accepts_valid_data():
    """Machine model musí přijmout validní data."""
    machine = Machine(id="zkusobna-st01", display_name="Zkušebna – Stanice 1")
    assert machine.id == "zkusobna-st01"
    assert machine.display_name == "Zkušebna – Stanice 1"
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
        machine_id="zkusobna-st01",
        status=StationStatus.ONLINE,
        state_since=datetime.now(timezone.utc) - timedelta(seconds=120),
        last_seen=datetime.now(timezone.utc),
    )
    assert state.seconds_in_current_state() >= 100


def test_is_communication_lost_returns_true_after_timeout():
    """
    Stanice musí být považována za offline pokud last_seen je starší
    než OFFLINE_TIMEOUT_SECONDS.
    """
    state = MachineCurrentState(
        machine_id="zkusobna-st01",
        status=StationStatus.ONLINE,
        state_since=datetime.now(timezone.utc) - timedelta(seconds=200),
        last_seen=datetime.now(timezone.utc) - timedelta(seconds=OFFLINE_TIMEOUT_SECONDS + 1),
    )
    assert state.is_communication_lost() is True


def test_is_communication_lost_returns_false_within_timeout():
    """Stanice nesmí být označena offline pokud komunikovala nedávno."""
    state = MachineCurrentState(
        machine_id="zkusobna-st01",
        status=StationStatus.ONLINE,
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
        machine_id="zkusobna-st01",
        station_status=StationStatus.ONLINE,
        state_since=NOW,
        timestamp=NOW,
    )
    assert payload.machine_id == "zkusobna-st01"
    assert payload.station_status == StationStatus.ONLINE
    assert payload.channels == []
    assert payload.note is None


def test_mqtt_payload_accepts_channels():
    """Payload s kanály musí projít validací."""
    ch = TestChannel(
        channel_id="slot-1",
        status=ChannelStatus.RUNNING,
        dut_name="Seat System A4-Pro",
        cycle_count=1000,
        cycle_target=5000,
    )
    payload = MQTTStatusPayload(
        machine_id="zkusobna-st01",
        station_status=StationStatus.ONLINE,
        state_since=NOW,
        timestamp=NOW,
        channels=[ch],
    )
    assert len(payload.channels) == 1
    assert payload.channels[0].channel_id == "slot-1"
    assert payload.channels[0].status == ChannelStatus.RUNNING


def test_mqtt_payload_rejects_invalid_station_status():
    """Payload s neznámým station_status musí být odmítnut."""
    with pytest.raises(ValidationError):
        MQTTStatusPayload(
            machine_id="zkusobna-st01",
            station_status="NEEXISTUJE",
            state_since=NOW,
            timestamp=NOW,
        )


def test_mqtt_payload_rejects_missing_machine_id():
    """Payload bez machine_id musí být odmítnut."""
    with pytest.raises(ValidationError):
        MQTTStatusPayload(
            station_status=StationStatus.ONLINE,
            state_since=NOW,
            timestamp=NOW,
        )


def test_mqtt_payload_note_max_length():
    """Poznámka delší než 500 znaků musí být odmítnuta."""
    with pytest.raises(ValidationError):
        MQTTStatusPayload(
            machine_id="zkusobna-st01",
            station_status=StationStatus.ONLINE,
            note="x" * 501,
            state_since=NOW,
            timestamp=NOW,
        )


def test_validate_mqtt_payload_parses_valid_dict():
    """validate_mqtt_payload musí správně parsovat validní dict."""
    raw = {
        "machine_id": "zkusobna-st01",
        "station_status": "ONLINE",
        "state_since": NOW.isoformat(),
        "timestamp": NOW.isoformat(),
        "channels": [],
    }
    payload = validate_mqtt_payload(raw)
    assert payload.machine_id == "zkusobna-st01"
    assert payload.station_status == StationStatus.ONLINE


def test_validate_mqtt_payload_raises_on_invalid_dict():
    """validate_mqtt_payload musí vyvolat ValidationError pro nevalidní dict."""
    with pytest.raises(Exception):
        validate_mqtt_payload({"machine_id": "test", "station_status": "SPATNY"})


# =============================================================================
# TESTY — MQTTHeartbeatPayload schéma
# =============================================================================


def test_heartbeat_payload_accepts_valid_data():
    """Heartbeat payload musí přijmout validní data."""
    payload = MQTTHeartbeatPayload(
        machine_id="zkusobna-st01",
        timestamp=NOW,
        agent_uptime_secs=3600,
    )
    assert payload.machine_id == "zkusobna-st01"
    assert payload.agent_uptime_secs == 3600


def test_heartbeat_payload_rejects_negative_uptime():
    """Heartbeat payload musí odmítnout záporný uptime."""
    with pytest.raises(ValidationError):
        MQTTHeartbeatPayload(
            machine_id="zkusobna-st01",
            timestamp=NOW,
            agent_uptime_secs=-1,
        )

