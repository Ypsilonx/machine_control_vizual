"""
Sledování testovacích běhů per kanál — detekce zahájení, pokračování a uzavření.

Modul analyzuje příchozí MQTT payload a určuje, které akce je třeba provést
v databázi (otevřít nový běh, zaznamenat přechod stavu, uzavřít běh).
Neobsahuje žádný I/O ani databázový kód — vrací pouze akce ke zpracování.
Databázové operace provádí run_repository.py.
"""

# =============================================================================
# IMPORTS
# =============================================================================

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from backend.core.models import ChannelStatus

# =============================================================================
# MODELS / TYPES
# =============================================================================


@dataclass(frozen=True)
class ChannelRunState:
    """
    Snímek aktuálního stavu kanálu — data která run_tracker potřebuje
    ze stávajícího záznamu v DB (porovnání s novým payloadem).

    Attributes:
        channel_id:     ID kanálu (slot-1, slot-2, …).
        open_run_id:    ID aktuálně otevřeného běhu, nebo None.
        prev_status:    Předchozí stav kanálu, nebo None pokud kanál nebyl viděn.
        prev_project:   Předchozí project_number, nebo None.
        prev_dut:       Předchozí DUT název, nebo None.
        prev_cycle:     Předchozí počet cyklů.
    """

    channel_id:   str
    open_run_id:  Optional[int]
    prev_status:  Optional[str]
    prev_project: Optional[str]
    prev_dut:     Optional[str]
    prev_cycle:   int = 0


@dataclass
class RunAction:
    """
    Akce kterou má run_repository.py provést v databázi.

    Attributes:
        kind:           Druh akce — 'open', 'event', 'close', 'open_and_event'.
        machine_id:     ID stanice.
        channel_id:     ID kanálu.
        status:         Nový stav kanálu.
        project_number: Číslo projektu pro nový běh.
        dut_name:       Název DUT pro nový běh.
        run_id:         ID existujícího běhu (pro event/close).
        cycle_count:    Aktuální počet cyklů.
        timestamp:      Čas události (ISO 8601 UTC).
    """

    kind:           str
    machine_id:     str
    channel_id:     str
    status:         str
    project_number: Optional[str]    = None
    dut_name:       Optional[str]    = None
    run_id:         Optional[int]    = None
    cycle_count:    int              = 0
    timestamp:      str              = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


# =============================================================================
# CORE LOGIC
# =============================================================================

# Stavy ve kterých nový běh NEMÁ smysl otevírat — kanál stojí/dokončil/chybí DUT.
_PASSIVE_STATUSES = {ChannelStatus.STOPPED.value, ChannelStatus.COMPLETED.value}


def compute_run_actions(
    channel_state: ChannelRunState,
    new_status:    str,
    new_project:   Optional[str],
    new_dut:       Optional[str],
    new_cycle:     int,
    machine_id:    str,
    timestamp:     Optional[str] = None,
) -> list[RunAction]:
    """
    Vypočítá akce pro databázi na základě přechodu stavu kanálu.

    Pravidla (dle business logiky):
    - Nový běh se otevírá pokud:
        a) Kanál přechází do RUNNING a neexistuje otevřený běh, NEBO
        b) project_number se změnil (přerušení + nový start).
    - Stávající běh pokračuje přechodem RUNNING→FAULT→RUNNING nebo
        RUNNING→STOPPED→RUNNING se stejným projektem.
    - Běh se uzavírá přechodem do COMPLETED, nebo změnou project_number.
    - FAULT přechod sám o sobě běh neuzavírá — jen zaznamenává event.
    - Stanice OFFLINE neuzavírá běh — uzavře se po reconnectu.

    Args:
        channel_state: Aktuální stav kanálu v DB (nebo default pro nový kanál).
        new_status:    Nový stav kanálu z payloadu.
        new_project:   Nové project_number z payloadu.
        new_dut:       Nový DUT název z payloadu.
        new_cycle:     Nový počet cyklů.
        machine_id:    ID stanice.
        timestamp:     ISO 8601 čas události, výchozí = teď UTC.

    Returns:
        Seznam RunAction k provedení — může být prázdný nebo obsahovat 1–2 akce.
    """
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    actions: list[RunAction] = []

    prev_status  = channel_state.prev_status
    prev_project = channel_state.prev_project
    open_run_id  = channel_state.open_run_id

    # --- Detekce změny projektu --------------------------------------------------
    project_changed = (
        new_project is not None
        and prev_project is not None
        and new_project != prev_project
    )

    # --- Uzavření stávajícího běhu -----------------------------------------------
    # Uzavíráme pokud: (a) přechod do COMPLETED nebo (b) projekt se změnil.
    if open_run_id is not None:
        should_close = (
            new_status == ChannelStatus.COMPLETED.value
            or project_changed
        )
        if should_close:
            # Při přerušení projektem = finální stav "STOPPED", při dokončení = "COMPLETED"
            close_status = new_status if not project_changed else ChannelStatus.STOPPED.value
            actions.append(RunAction(
                kind="close",
                machine_id=machine_id,
                channel_id=channel_state.channel_id,
                status=close_status,
                run_id=open_run_id,
                cycle_count=new_cycle,
                timestamp=ts,
            ))
            open_run_id = None  # Po uzavření nový běh může začít níže

    # --- Otevření nového běhu ---------------------------------------------------
    # Otevíráme pokud kanál přechází do RUNNING a nemáme otevřený běh.
    if new_status == ChannelStatus.RUNNING.value and open_run_id is None:
        actions.append(RunAction(
            kind="open",
            machine_id=machine_id,
            channel_id=channel_state.channel_id,
            status=new_status,
            project_number=new_project,
            dut_name=new_dut,
            cycle_count=new_cycle,
            timestamp=ts,
        ))
        return actions  # Open run_id pro event bude přidělen po INSERT — repository to zpracuje

    # --- Záznam přechodu v existujícím běhu ------------------------------------
    # Zaznamenej event pokud stav se změnil a existuje otevřený běh.
    if open_run_id is not None and new_status != prev_status:
        actions.append(RunAction(
            kind="event",
            machine_id=machine_id,
            channel_id=channel_state.channel_id,
            status=new_status,
            run_id=open_run_id,
            cycle_count=new_cycle,
            timestamp=ts,
        ))

    return actions
