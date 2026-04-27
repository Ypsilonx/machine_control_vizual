"""
Unit testy pro backend/simulation/machine_sim.py a simulator.py.

Simulátor musí generovat data ve stejném formátu jako reálný MQTT agent.
Testy ověřují přechody stavů, payload schéma a lifecycle simulátoru.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import random
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from backend.core.models import ChannelStatus, StationStatus
from backend.core.schemas import MQTTStatusPayload
from backend.simulation.machine_sim import MachineSim
from backend.simulation.simulator import MachineSimulator

# =============================================================================
# TESTY — MachineSim: základní chování
# =============================================================================


def test_machine_sim_initializes_with_correct_id_and_status():
    """MachineSim musí zachovat ID a počáteční stav."""
    machine = MachineSim(
        machine_id="zkusobna-st01",
        display_name="Zkušebna – Stanice 1",
        num_channels=2,
        initial_status=StationStatus.ONLINE,
        rng=random.Random(42),
    )
    assert machine.machine_id == "zkusobna-st01"
    assert machine.status == StationStatus.ONLINE


def test_machine_sim_initializes_with_correct_channel_count():
    """MachineSim musí vytvořit správný počet testovacích kanálů."""
    machine = MachineSim(
        machine_id="zkusobna-st01",
        display_name="Zkušebna – Stanice 1",
        num_channels=3,
        initial_status=StationStatus.ONLINE,
        rng=random.Random(0),
    )
    payload = machine.build_payload()
    assert len(payload.channels) == 3


def test_machine_sim_single_channel():
    """MachineSim s num_channels=1 musí mít přesně 1 kanál."""
    machine = MachineSim("zkusobna-st02", "Stanice 2", num_channels=1, rng=random.Random(0))
    assert len(machine.build_payload().channels) == 1


# =============================================================================
# TESTY — MachineSim: build_payload
# =============================================================================


def test_build_payload_returns_valid_mqtt_schema():
    """build_payload musí vracet validní MQTTStatusPayload."""
    machine = MachineSim(
        machine_id="zkusobna-st01",
        display_name="Zkušebna – Stanice 1",
        num_channels=2,
        initial_status=StationStatus.ONLINE,
        rng=random.Random(1),
    )
    payload = machine.build_payload()

    assert isinstance(payload, MQTTStatusPayload)
    assert payload.machine_id == "zkusobna-st01"
    assert payload.station_status == StationStatus.ONLINE
    assert isinstance(payload.state_since, datetime)
    assert isinstance(payload.timestamp, datetime)


def test_build_payload_timestamp_is_timezone_aware():
    """Timestamp v payloadu musí být timezone-aware (UTC)."""
    machine = MachineSim("test-01", "Test", num_channels=1, rng=random.Random(0))
    payload = machine.build_payload()
    assert payload.timestamp.tzinfo is not None
    assert payload.state_since.tzinfo is not None


def test_build_payload_channels_have_valid_statuses():
    """Všechny kanály v payloadu musí mít validní ChannelStatus."""
    machine = MachineSim("test-01", "Test", num_channels=2, rng=random.Random(5))
    payload = machine.build_payload()
    for ch in payload.channels:
        assert ch.status in ChannelStatus


def test_build_payload_channels_have_non_negative_cycles():
    """Kanály nesmí mít záporný cycle_count."""
    machine = MachineSim("test-01", "Test", num_channels=3, rng=random.Random(7))
    payload = machine.build_payload()
    for ch in payload.channels:
        assert ch.cycle_count >= 0


# =============================================================================
# TESTY — MachineSim: tick()
# =============================================================================


def test_tick_returns_payload_or_none():
    """tick() musí vracet buď MQTTStatusPayload nebo None."""
    machine = MachineSim("test-01", "Test", num_channels=2, rng=random.Random(0))
    for _ in range(50):
        result = machine.tick()
        assert result is None or isinstance(result, MQTTStatusPayload)


def test_tick_payload_has_correct_machine_id():
    """Payload z tick() musí obsahovat správné machine_id."""
    machine = MachineSim("zkusobna-st99", "Test", num_channels=1, rng=random.Random(0))
    for _ in range(200):
        result = machine.tick()
        if result is not None:
            assert result.machine_id == "zkusobna-st99"
            break


def test_tick_payload_station_status_matches_machine_status():
    """Po přechodu musí station_status v payloadu odpovídat aktuálnímu stavu."""
    machine = MachineSim("test-01", "Test", num_channels=2, rng=random.Random(0))
    for _ in range(300):
        result = machine.tick()
        if result is not None:
            assert result.station_status == machine.status
            break


# =============================================================================
# TESTY — MachineSim: force_status()
# =============================================================================


def test_force_status_changes_station_status_immediately():
    """force_status musí okamžitě změnit stav stanice bez ohledu na pravděpodobnosti."""
    machine = MachineSim("test-01", "Test", num_channels=2, rng=random.Random(0))
    machine.force_status(StationStatus.MAINTENANCE)
    assert machine.status == StationStatus.MAINTENANCE


def test_force_status_returns_valid_payload():
    """force_status musí vrátit validní MQTTStatusPayload s novým stavem."""
    machine = MachineSim("test-01", "Test", num_channels=1, rng=random.Random(0))
    payload = machine.force_status(StationStatus.OFFLINE, note="Servisní okno")

    assert isinstance(payload, MQTTStatusPayload)
    assert payload.station_status == StationStatus.OFFLINE
    assert payload.note == "Servisní okno"


def test_force_status_to_maintenance():
    """force_status do MAINTENANCE musí být vždy možný."""
    machine = MachineSim("test-01", "Test", num_channels=2, rng=random.Random(0))
    machine.force_status(StationStatus.MAINTENANCE)
    assert machine.status == StationStatus.MAINTENANCE


def test_force_status_offline_then_online():
    """Přechod OFFLINE → ONLINE musí fungovat přes force_status."""
    machine = MachineSim(
        "test-01", "Test", num_channels=1,
        initial_status=StationStatus.OFFLINE,
        rng=random.Random(0)
    )
    machine.force_status(StationStatus.ONLINE)
    assert machine.status == StationStatus.ONLINE


# =============================================================================
# TESTY — MachineSimulator: inicializace
# =============================================================================


def test_simulator_initializes_with_machines():
    """Simulátor musí po inicializaci obsahovat alespoň jednu stanici."""
    sim = MachineSimulator(seed=42)
    assert len(sim.get_machine_ids()) > 0


def test_simulator_is_not_running_before_start():
    """Simulátor nesmí být označen jako běžící před start()."""
    sim = MachineSimulator(seed=42)
    assert sim.is_running is False


def test_simulator_get_machine_ids_returns_list_of_strings():
    """get_machine_ids musí vracet neprázdný seznam stringů."""
    sim = MachineSimulator(seed=42)
    ids = sim.get_machine_ids()
    assert isinstance(ids, list)
    assert all(isinstance(mid, str) for mid in ids)


def test_simulator_machine_ids_contain_testlab_stations():
    """Simulátor musí obsahovat testlab stanice (zkusobna-stXX)."""
    sim = MachineSimulator(seed=42)
    ids = sim.get_machine_ids()
    assert any("zkusobna" in mid for mid in ids)


# =============================================================================
# TESTY — MachineSimulator: get_all_current_payloads()
# =============================================================================


def test_get_all_current_payloads_returns_one_per_machine():
    """Snapshot musí obsahovat přesně jeden payload za každou stanici."""
    sim = MachineSimulator(seed=42)
    payloads = sim.get_all_current_payloads()
    assert len(payloads) == len(sim.get_machine_ids())


def test_get_all_current_payloads_are_valid_schema():
    """Každý payload ze snapshotu musí být validní MQTTStatusPayload."""
    sim = MachineSimulator(seed=42)
    for payload in sim.get_all_current_payloads():
        assert isinstance(payload, MQTTStatusPayload)
        assert payload.machine_id in sim.get_machine_ids()


def test_get_all_current_payloads_statuses_are_valid():
    """Každý payload musí mít validní StationStatus hodnotu."""
    sim = MachineSimulator(seed=42)
    for payload in sim.get_all_current_payloads():
        assert payload.station_status in StationStatus


def test_get_all_current_payloads_have_channels_list():
    """Každý payload musí obsahovat channels jako seznam."""
    sim = MachineSimulator(seed=42)
    for payload in sim.get_all_current_payloads():
        assert isinstance(payload.channels, list)


# =============================================================================
# TESTY — MachineSimulator: force_machine_status()
# =============================================================================


def test_force_machine_status_returns_true_for_existing_machine():
    """force_machine_status musí vrátit True pro existující machine_id."""
    sim = MachineSimulator(seed=42)
    machine_id = sim.get_machine_ids()[0]
    result = sim.force_machine_status(machine_id, StationStatus.OFFLINE)
    assert result is True


def test_force_machine_status_returns_false_for_unknown_machine():
    """force_machine_status musí vrátit False pro neexistující machine_id."""
    sim = MachineSimulator(seed=42)
    result = sim.force_machine_status("neexistuje-999", StationStatus.ONLINE)
    assert result is False


def test_force_machine_status_calls_callback():
    """force_machine_status musí zavolat registrovaný callback."""
    sim = MachineSimulator(seed=42)
    callback = MagicMock()
    sim.set_status_callback(callback)

    machine_id = sim.get_machine_ids()[0]
    sim.force_machine_status(machine_id, StationStatus.OFFLINE)

    callback.assert_called_once()
    payload = callback.call_args[0][0]
    assert payload.machine_id == machine_id
    assert payload.station_status == StationStatus.OFFLINE


# =============================================================================
# TESTY — MachineSimulator: lifecycle (start/stop)
# =============================================================================


@pytest.mark.asyncio
async def test_simulator_is_running_after_start():
    """Po start() musí is_running vracet True."""
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    await sim.start()
    assert sim.is_running is True
    await sim.stop()


@pytest.mark.asyncio
async def test_simulator_is_not_running_after_stop():
    """Po stop() musí is_running vracet False."""
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    await sim.start()
    await sim.stop()
    assert sim.is_running is False


@pytest.mark.asyncio
async def test_simulator_broadcasts_initial_states_on_start():
    """
    Simulátor musí při startu okamžitě odeslat stavy všech stanic
    přes callback — dashboard se nesmí zobrazovat prázdný.
    """
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    received: list[MQTTStatusPayload] = []
    sim.set_status_callback(lambda p: received.append(p))

    await sim.start()
    await sim.stop()

    assert len(received) == len(sim.get_machine_ids())
    received_ids = {p.machine_id for p in received}
    assert received_ids == set(sim.get_machine_ids())


@pytest.mark.asyncio
async def test_simulator_double_start_is_safe():
    """Vícenásobné volání start() nesmí způsobit chybu."""
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    await sim.start()
    await sim.start()
    assert sim.is_running is True
    await sim.stop()

# TESTY — MachineSimulator: force_machine_status()
# =============================================================================


def test_force_machine_status_returns_true_for_existing_machine():
    """force_machine_status musí vrátit True pro existující machine_id."""
    sim = MachineSimulator(seed=42)
    machine_id = sim.get_machine_ids()[0]
    result = sim.force_machine_status(machine_id, StationStatus.OFFLINE)
    assert result is True


def test_force_machine_status_returns_false_for_unknown_machine():
    """force_machine_status musí vrátit False pro neexistující machine_id."""
    sim = MachineSimulator(seed=42)
    result = sim.force_machine_status("neexistuje-999", StationStatus.ONLINE)
    assert result is False


def test_force_machine_status_calls_callback():
    """force_machine_status musí zavolat registrovaný callback."""
    sim = MachineSimulator(seed=42)
    callback = MagicMock()
    sim.set_status_callback(callback)

    machine_id = sim.get_machine_ids()[0]
    sim.force_machine_status(machine_id, StationStatus.OFFLINE)

    callback.assert_called_once()
    payload = callback.call_args[0][0]
    assert payload.machine_id == machine_id
    assert payload.station_status == StationStatus.OFFLINE


# =============================================================================
# TESTY — MachineSimulator: lifecycle (start/stop)
# =============================================================================


@pytest.mark.asyncio
async def test_simulator_is_running_after_start():
    """Po start() musí is_running vracet True."""
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    await sim.start()
    assert sim.is_running is True
    await sim.stop()


@pytest.mark.asyncio
async def test_simulator_is_not_running_after_stop():
    """Po stop() musí is_running vracet False."""
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    await sim.start()
    await sim.stop()
    assert sim.is_running is False


@pytest.mark.asyncio
async def test_simulator_broadcasts_initial_states_on_start():
    """
    Simulátor musí při startu okamžitě odeslat stavy všech stanic
    přes callback — dashboard se nesmí zobrazovat prázdný.
    """
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    received: list[MQTTStatusPayload] = []
    sim.set_status_callback(lambda p: received.append(p))

    await sim.start()
    await sim.stop()

    # Musí přijít přesně jeden payload za každou stanici
    assert len(received) == len(sim.get_machine_ids())
    received_ids = {p.machine_id for p in received}
    assert received_ids == set(sim.get_machine_ids())


@pytest.mark.asyncio
async def test_simulator_double_start_is_safe():
    """Vícenásobné volání start() nesmí způsobit chybu."""
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    await sim.start()
    await sim.start()  # druhé volání musí být ignorováno bezpečně
    assert sim.is_running is True
    await sim.stop()

