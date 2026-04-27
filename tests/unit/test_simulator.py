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

from backend.core.models import MachineStatus
from backend.core.schemas import MQTTStatusPayload
from backend.simulation.machine_sim import MachineSim, SAMPLE_PROGRAMS
from backend.simulation.simulator import MachineSimulator

# =============================================================================
# TESTY — MachineSim: základní chování
# =============================================================================


def test_machine_sim_initializes_with_correct_id_and_status():
    """MachineSim musí zachovat ID a počáteční stav."""
    machine = MachineSim(
        machine_id="test-01",
        display_name="Test Stroj 1",
        initial_status=MachineStatus.STOPPED,
        rng=random.Random(42),
    )
    assert machine.machine_id == "test-01"
    assert machine.status == MachineStatus.STOPPED


def test_machine_sim_running_initial_status_assigns_program():
    """Stroj startující jako RUNNING musí mít přiřazený program."""
    machine = MachineSim(
        machine_id="test-01",
        display_name="Test Stroj 1",
        initial_status=MachineStatus.RUNNING,
        rng=random.Random(0),
    )
    assert machine._program_name is not None
    assert machine._program_name in SAMPLE_PROGRAMS


def test_machine_sim_stopped_initial_status_has_no_program():
    """Stroj startující jako STOPPED nemá přiřazený program."""
    machine = MachineSim(
        machine_id="test-01",
        display_name="Test",
        initial_status=MachineStatus.STOPPED,
        rng=random.Random(0),
    )
    assert machine._program_name is None


# =============================================================================
# TESTY — MachineSim: build_payload
# =============================================================================


def test_build_payload_returns_valid_mqtt_schema():
    """build_payload musí vracet validní MQTTStatusPayload."""
    machine = MachineSim(
        machine_id="linkaA-pc01",
        display_name="Linka A – Stanice 1",
        initial_status=MachineStatus.RUNNING,
        rng=random.Random(1),
    )
    payload = machine.build_payload()

    assert isinstance(payload, MQTTStatusPayload)
    assert payload.machine_id == "linkaA-pc01"
    assert payload.status == MachineStatus.RUNNING
    assert isinstance(payload.state_since, datetime)
    assert isinstance(payload.timestamp, datetime)


def test_build_payload_timestamp_is_timezone_aware():
    """Timestamp v payloadu musí být timezone-aware (UTC)."""
    machine = MachineSim("test-01", "Test", MachineStatus.RUNNING, rng=random.Random(0))
    payload = machine.build_payload()
    assert payload.timestamp.tzinfo is not None
    assert payload.state_since.tzinfo is not None


# =============================================================================
# TESTY — MachineSim: tick()
# =============================================================================


def test_tick_returns_none_for_fault_state():
    """
    Tick na stroji ve stavu FAULT musí vždy vrátit None.
    FAULT je lepivý — žádná náhodná změna.
    """
    machine = MachineSim("test-01", "Test", MachineStatus.FAULT, rng=random.Random(0))
    for _ in range(100):
        result = machine.tick()
        assert result is None
    assert machine.status == MachineStatus.FAULT


def test_tick_returns_payload_when_state_changes():
    """
    Tick musí vrátit MQTTStatusPayload pokud dojde ke změně stavu.
    Použijeme seed kde víme že k přechodu dojde.
    """
    # Seed 0 + STOPPED → dojde k přechodu do RUNNING s dostatečným počtem ticků
    machine = MachineSim("test-01", "Test", MachineStatus.STOPPED, rng=random.Random(0))
    results = []
    for _ in range(200):
        result = machine.tick()
        if result is not None:
            results.append(result)

    # Alespoň jeden přechod musí nastat během 200 ticků
    assert len(results) > 0
    assert all(isinstance(r, MQTTStatusPayload) for r in results)


def test_tick_updates_status_after_transition():
    """Po přechodu musí machine.status odpovídat payloadu."""
    machine = MachineSim("test-01", "Test", MachineStatus.STOPPED, rng=random.Random(0))
    for _ in range(200):
        result = machine.tick()
        if result is not None:
            # Status v payloadu musí odpovídat aktuálnímu stavu stroje
            assert result.status == machine.status
            break


def test_tick_payload_has_correct_machine_id():
    """Payload z tick() musí obsahovat správné machine_id."""
    machine = MachineSim("linkaA-pc99", "Test", MachineStatus.STOPPED, rng=random.Random(0))
    for _ in range(200):
        result = machine.tick()
        if result is not None:
            assert result.machine_id == "linkaA-pc99"
            break


# =============================================================================
# TESTY — MachineSim: force_status()
# =============================================================================


def test_force_status_changes_state_immediately():
    """force_status musí okamžitě změnit stav bez ohledu na pravděpodobnosti."""
    machine = MachineSim("test-01", "Test", MachineStatus.FAULT, rng=random.Random(0))
    assert machine.status == MachineStatus.FAULT

    machine.force_status(MachineStatus.RUNNING)

    assert machine.status == MachineStatus.RUNNING


def test_force_status_returns_valid_payload():
    """force_status musí vrátit validní MQTTStatusPayload s novým stavem."""
    machine = MachineSim("test-01", "Test", MachineStatus.FAULT, rng=random.Random(0))
    payload = machine.force_status(MachineStatus.STOPPED, note="Reset operátorem")

    assert isinstance(payload, MQTTStatusPayload)
    assert payload.status == MachineStatus.STOPPED
    assert payload.note == "Reset operátorem"


def test_force_status_can_reset_fault():
    """force_status musí umět resetovat FAULT — toto je jediná cesta ven."""
    machine = MachineSim("test-01", "Test", MachineStatus.FAULT, rng=random.Random(0))
    payload = machine.force_status(MachineStatus.RUNNING)

    assert machine.status == MachineStatus.RUNNING
    assert payload.status == MachineStatus.RUNNING


def test_force_status_running_assigns_program():
    """Po force_status do RUNNING musí být přiřazen program."""
    machine = MachineSim("test-01", "Test", MachineStatus.STOPPED, rng=random.Random(0))
    machine.force_status(MachineStatus.RUNNING)
    assert machine._program_name is not None


def test_force_status_offline_clears_program():
    """Po force_status do OFFLINE musí být program_name None."""
    machine = MachineSim("test-01", "Test", MachineStatus.RUNNING, rng=random.Random(0))
    machine.force_status(MachineStatus.OFFLINE)
    assert machine._program_name is None


# =============================================================================
# TESTY — MachineSimulator: inicializace
# =============================================================================


def test_simulator_initializes_with_machines():
    """Simulátor musí po inicializaci obsahovat alespoň jeden stroj."""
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


# =============================================================================
# TESTY — MachineSimulator: get_all_current_payloads()
# =============================================================================


def test_get_all_current_payloads_returns_one_per_machine():
    """Snapshot musí obsahovat přesně jeden payload za každý stroj."""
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
    """Každý payload musí mít validní MachineStatus hodnotu."""
    sim = MachineSimulator(seed=42)
    valid_statuses = set(MachineStatus)
    for payload in sim.get_all_current_payloads():
        assert payload.status in valid_statuses


# =============================================================================
# TESTY — MachineSimulator: force_machine_status()
# =============================================================================


def test_force_machine_status_returns_true_for_existing_machine():
    """force_machine_status musí vrátit True pro existující machine_id."""
    sim = MachineSimulator(seed=42)
    machine_id = sim.get_machine_ids()[0]
    result = sim.force_machine_status(machine_id, MachineStatus.STOPPED)
    assert result is True


def test_force_machine_status_returns_false_for_unknown_machine():
    """force_machine_status musí vrátit False pro neexistující machine_id."""
    sim = MachineSimulator(seed=42)
    result = sim.force_machine_status("neexistuje-999", MachineStatus.RUNNING)
    assert result is False


def test_force_machine_status_calls_callback():
    """force_machine_status musí zavolat registrovaný callback."""
    sim = MachineSimulator(seed=42)
    callback = MagicMock()
    sim.set_status_callback(callback)

    machine_id = sim.get_machine_ids()[0]
    sim.force_machine_status(machine_id, MachineStatus.FAULT)

    callback.assert_called_once()
    payload = callback.call_args[0][0]
    assert payload.machine_id == machine_id
    assert payload.status == MachineStatus.FAULT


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
    Simulátor musí při startu okamžitě odeslat stavy všech strojů
    přes callback — dashboard se nesmí zobrazovat prázdný.
    """
    sim = MachineSimulator(seed=42, tick_interval=60.0)
    received: list[MQTTStatusPayload] = []
    sim.set_status_callback(lambda p: received.append(p))

    await sim.start()
    await sim.stop()

    # Musí přijít přesně jeden payload za každý stroj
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
