"""
Unit testy pro backend/core/run_tracker.py — detekce přechodů testovacích běhů.

Testuje čistou logiku bez I/O: všechny vstupy přes parametry,
výstupy jsou seznamy RunAction objektů.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import pytest

from backend.core.run_tracker import ChannelRunState, RunAction, compute_run_actions

# =============================================================================
# FIXTURES
# =============================================================================

MACHINE = "zkusobna-st01"
CHANNEL = "slot-1"
TS      = "2025-01-01T10:00:00+00:00"


def _state(
    prev_status:  str | None = None,
    prev_project: str | None = None,
    open_run_id:  int | None = None,
    prev_cycle:   int = 0,
) -> ChannelRunState:
    """Pomocná továrna pro ChannelRunState v testech."""
    return ChannelRunState(
        channel_id=CHANNEL,
        open_run_id=open_run_id,
        prev_status=prev_status,
        prev_project=prev_project,
        prev_dut=None,
        prev_cycle=prev_cycle,
    )


# =============================================================================
# Nový kanál — první příjem dat
# =============================================================================


def test_new_channel_running_opens_run():
    """Nový kanál přecházející do RUNNING musí otevřít běh."""
    actions = compute_run_actions(
        channel_state=_state(),  # kanál dosud nebyl viděn
        new_status="RUNNING",
        new_project="PRJ-001",
        new_dut="SED-A",
        new_cycle=0,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert len(actions) == 1
    assert actions[0].kind == "open"
    assert actions[0].project_number == "PRJ-001"


def test_new_channel_stopped_produces_no_action():
    """Nový kanál v STOPPED stavu — žádný běh se neotvírá."""
    actions = compute_run_actions(
        channel_state=_state(),
        new_status="STOPPED",
        new_project=None,
        new_dut=None,
        new_cycle=0,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert actions == []


def test_new_channel_fault_produces_no_action():
    """Nový kanál rovnou v FAULT — nemáme co sledovat, žádný běh se neotvírá."""
    actions = compute_run_actions(
        channel_state=_state(),
        new_status="FAULT",
        new_project=None,
        new_dut=None,
        new_cycle=0,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert actions == []


# =============================================================================
# Průběh existujícího běhu — přechody stavů
# =============================================================================


def test_running_to_fault_adds_event():
    """RUNNING → FAULT se stejným projektem: zaznamenat event, neuzavírat běh."""
    actions = compute_run_actions(
        channel_state=_state(prev_status="RUNNING", prev_project="PRJ-001", open_run_id=42),
        new_status="FAULT",
        new_project="PRJ-001",
        new_dut="SED-A",
        new_cycle=500,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert len(actions) == 1
    assert actions[0].kind == "event"
    assert actions[0].status == "FAULT"
    assert actions[0].run_id == 42


def test_fault_to_running_continues_same_run():
    """FAULT → RUNNING se stejným projektem: pokračovat ve stávajícím běhu."""
    actions = compute_run_actions(
        channel_state=_state(prev_status="FAULT", prev_project="PRJ-001", open_run_id=42),
        new_status="RUNNING",
        new_project="PRJ-001",
        new_dut="SED-A",
        new_cycle=500,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert len(actions) == 1
    assert actions[0].kind == "event"
    assert actions[0].status == "RUNNING"
    assert actions[0].run_id == 42


def test_running_to_stopped_adds_event():
    """RUNNING → STOPPED: event v existujícím běhu."""
    actions = compute_run_actions(
        channel_state=_state(prev_status="RUNNING", prev_project="PRJ-001", open_run_id=7),
        new_status="STOPPED",
        new_project="PRJ-001",
        new_dut=None,
        new_cycle=1000,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert len(actions) == 1
    assert actions[0].kind == "event"
    assert actions[0].status == "STOPPED"


def test_no_action_when_status_unchanged():
    """Opakované zprávy se stejným stavem — žádné duplicitní eventy."""
    actions = compute_run_actions(
        channel_state=_state(prev_status="RUNNING", prev_project="PRJ-001", open_run_id=1),
        new_status="RUNNING",
        new_project="PRJ-001",
        new_dut=None,
        new_cycle=100,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert actions == []


# =============================================================================
# Uzavření běhu
# =============================================================================


def test_completed_closes_run():
    """Přechod do COMPLETED uzavírá otevřený běh."""
    actions = compute_run_actions(
        channel_state=_state(prev_status="RUNNING", prev_project="PRJ-001", open_run_id=99),
        new_status="COMPLETED",
        new_project="PRJ-001",
        new_dut=None,
        new_cycle=5000,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert len(actions) == 1
    assert actions[0].kind == "close"
    assert actions[0].status == "COMPLETED"
    assert actions[0].run_id == 99
    assert actions[0].cycle_count == 5000


def test_project_change_closes_and_opens_new_run():
    """Změna project_number: uzavřít starý běh jako STOPPED, otevřít nový."""
    actions = compute_run_actions(
        channel_state=_state(
            prev_status="RUNNING",
            prev_project="PRJ-001",
            open_run_id=10,
        ),
        new_status="RUNNING",
        new_project="PRJ-002",   # změna projektu
        new_dut="SED-B",
        new_cycle=0,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert len(actions) == 2
    close_action = next((a for a in actions if a.kind == "close"), None)
    open_action  = next((a for a in actions if a.kind == "open"),  None)
    assert close_action is not None, "Chybí close akce"
    assert open_action  is not None, "Chybí open akce"
    assert close_action.status == "STOPPED"   # přerušen změnou projektu
    assert open_action.project_number == "PRJ-002"


def test_project_change_without_open_run_opens_new():
    """Změna projektu bez otevřeného běhu: jen otevřít nový."""
    actions = compute_run_actions(
        channel_state=_state(prev_status="STOPPED", prev_project="PRJ-001", open_run_id=None),
        new_status="RUNNING",
        new_project="PRJ-002",
        new_dut=None,
        new_cycle=0,
        machine_id=MACHINE,
        timestamp=TS,
    )
    # Není co uzavírat, jen otevřít
    assert any(a.kind == "open" for a in actions)
    assert not any(a.kind == "close" for a in actions)


def test_completed_without_open_run_produces_no_action():
    """COMPLETED ale žádný otevřený běh — žádná akce."""
    actions = compute_run_actions(
        channel_state=_state(prev_status="RUNNING", prev_project=None, open_run_id=None),
        new_status="COMPLETED",
        new_project=None,
        new_dut=None,
        new_cycle=0,
        machine_id=MACHINE,
        timestamp=TS,
    )
    assert actions == []


# =============================================================================
# Offline stanice — běh zůstane otevřený
# =============================================================================


def test_offline_does_not_close_run():
    """
    Stanice přejde OFFLINE — přestanou chodit zprávy.
    Samotný přechod do STOPPED z předchozí RUNNING nesmí uzavřít běh
    pokud je to jen STOPPED (ne COMPLETED).
    """
    # Simulujeme: předchozí stav RUNNING → nová zpráva STOPPED (bez změny projektu)
    actions = compute_run_actions(
        channel_state=_state(prev_status="RUNNING", prev_project="PRJ-001", open_run_id=5),
        new_status="STOPPED",
        new_project="PRJ-001",
        new_dut=None,
        new_cycle=1200,
        machine_id=MACHINE,
        timestamp=TS,
    )
    # Jen event, ne close
    assert not any(a.kind == "close" for a in actions)
