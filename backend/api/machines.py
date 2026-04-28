"""
REST API endpointy pro správu a monitorování testovacích stanic.

Každý endpoint vrací konzistentní JSON strukturu:
  { "data": ..., "error": null }     — při úspěchu
  { "data": null, "error": "..." }   — při chybě (HTTP 4xx/5xx)
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

# =============================================================================
# HELPERS / UTILITIES
# =============================================================================


def _ok(data: Any) -> dict:
    """Obalí data do standardní úspěšné odpovědi."""
    return {"data": data, "error": None}


# =============================================================================
# MODELS / TYPES
# =============================================================================


class UpdatePositionBody(BaseModel):
    """Tělo požadavku pro aktualizaci pozice stanice na mapě."""

    pos_x: float = Field(..., ge=0.0, le=100.0, description="Horizontální pozice v % (0–100)")
    pos_y: float = Field(..., ge=0.0, le=100.0, description="Vertikální pozice v % (0–100)")


# =============================================================================
# CORE LOGIC — Endpointy
# =============================================================================


@router.get("/machines", summary="Seznam všech stanic s aktuálním stavem a kanály")
async def get_machines(request: Request) -> dict:
    """
    Vrátí seznam všech registrovaných testovacích stanic s jejich aktuálním stavem
    a seznamem testovacích kanálů.

    Returns:
        JSON s klíčem 'data': seznam stanic (id, display_name, state,
        note, state_since, last_seen, channels[]).
    """
    try:
        machines = await request.app.state.machine_repo.get_all_with_current_state()
        return _ok(machines)
    except Exception:
        logger.exception("Chyba při načítání seznamu stanic.")
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se načíst data stanic. Zkuste to prosím znovu.",
        )


@router.get(
    "/machines/{machine_id}/history",
    summary="Historie přechodů stavů konkrétní stanice",
)
async def get_machine_history(
    machine_id: str,
    request: Request,
    limit: int = 50,
) -> dict:
    """
    Vrátí historii přechodů stavů stanice seřazenou od nejnovějšího.

    Každý záznam v historii zachycuje stav stanice a snapshot kanálů
    v okamžiku přechodu stavu.

    Args:
        machine_id: ID stanice (např. 'zkusobna-st01').
        limit: Maximální počet záznamů (výchozí 50).

    Returns:
        JSON s klíčem 'data': { machine: {...}, history: [...] }

    Raises:
        HTTPException 404: Pokud stanice s daným ID neexistuje.
    """
    try:
        machine = await request.app.state.machine_repo.get_by_id(machine_id)
        if machine is None:
            raise HTTPException(
                status_code=404,
                detail=f"Stanice '{machine_id}' nenalezena.",
            )

        history = await request.app.state.state_repo.get_history(machine_id, limit=limit)
        return _ok({"machine": machine, "history": history})

    except HTTPException:
        raise
    except Exception:
        logger.exception("Chyba při načítání historie stanice '%s'.", machine_id)
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se načíst historii stanice. Zkuste to prosím znovu.",
        )


@router.patch(
    "/machines/{machine_id}/position",
    summary="Aktualizace pozice stanice na mapě zkušebny",
)
async def update_machine_position(
    machine_id: str,
    body: UpdatePositionBody,
    request: Request,
) -> dict:
    """
    Uloží pozici stanice na mapě zkušebny (v procentech plochy mapy).

    Volá se po každém drag & drop přesunu stanice ve frontendu.
    Pozice je persistentní — uchována v databázi.

    Args:
        machine_id: ID stanice.
        body: Nová pozice { pos_x: 0–100, pos_y: 0–100 }.

    Returns:
        JSON s potvrzením.

    Raises:
        HTTPException 404: Stanice s daným ID neexistuje.
    """
    try:
        updated = await request.app.state.machine_repo.update_position(
            machine_id, body.pos_x, body.pos_y
        )
        if not updated:
            raise HTTPException(
                status_code=404,
                detail=f"Stanice '{machine_id}' nenalezena.",
            )
        return _ok({"message": "Pozice uložena.", "pos_x": body.pos_x, "pos_y": body.pos_y})

    except HTTPException:
        raise
    except Exception:
        logger.exception("Chyba při ukládání pozice stanice '%s'.", machine_id)
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se uložit pozici stanice. Zkuste to prosím znovu.",
        )


@router.get(
    "/machines/{machine_id}/channels/{channel_id}/runs",
    summary="Historie testovacích běhů pro konkrétní kanál",
)
async def get_channel_runs(
    machine_id: str,
    channel_id: str,
    request: Request,
    limit: int | None = None,
    offset: int = 0,
) -> dict:
    """
    Vrátí historii testovacích běhů pro zadaný kanál — od nejnovějšího.

    Historie je bez omezení počtu záznamů (limit=None = vše).
    Stránkování lze řídit parametry limit a offset.

    Args:
        machine_id: ID stanice (např. 'zkusobna-st01').
        channel_id: ID kanálu (např. 'slot-1').
        limit: Maximální počet záznamů (výchozí bez limitu).
        offset: Přeskočit prvních N záznamů pro stránkování.

    Returns:
        JSON s klíčem 'data': seznam běhů s poli:
        id, project_number, dut_name, started_at, ended_at, final_status,
        duration_running_s, duration_stopped_s, duration_fault_s,
        cycle_count_start, cycle_count_end.

    Raises:
        HTTPException 404: Stanice nebo kanál neexistuje.
    """
    try:
        machine = await request.app.state.machine_repo.get_by_id(machine_id)
        if machine is None:
            raise HTTPException(
                status_code=404,
                detail=f"Stanice '{machine_id}' nenalezena.",
            )

        runs = await request.app.state.run_repo.get_runs_for_channel(
            machine_id, channel_id, limit=limit, offset=offset
        )
        return _ok({"machine_id": machine_id, "channel_id": channel_id, "runs": runs})

    except HTTPException:
        raise
    except Exception:
        logger.exception(
            "Chyba při načítání běhů pro kanál '%s' stanice '%s'.",
            channel_id, machine_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se načíst historii testů. Zkuste to prosím znovu.",
        )


# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

# =============================================================================
# HELPERS / UTILITIES
# =============================================================================


def _ok(data: Any) -> dict:
    """Obalí data do standardní úspěšné odpovědi."""
    return {"data": data, "error": None}


# =============================================================================
# MODELS / TYPES
# =============================================================================


class ResetFaultBody(BaseModel):
    """Tělo požadavku pro reset FAULT stavu."""

    note: str = "Reset operátorem"


class UpdatePositionBody(BaseModel):
    """Tělo požadavku pro aktualizaci pozice stroje na mapě."""

    pos_x: float = Field(..., ge=0.0, le=100.0, description="Horizontální pozice v % (0–100)")
    pos_y: float = Field(..., ge=0.0, le=100.0, description="Vertikální pozice v % (0–100)")


# =============================================================================
# CORE LOGIC — Endpointy
# =============================================================================


@router.get("/machines", summary="Seznam všech strojů s aktuálním stavem")
async def get_machines(request: Request) -> dict:
    """
    Vrátí seznam všech registrovaných strojů s jejich aktuálním stavem.

    Returns:
        JSON s klíčem 'data': seznam strojů (id, display_name, state, program_name,
        note, state_since, last_seen).
    """
    try:
        machines = await request.app.state.machine_repo.get_all_with_current_state()
        return _ok(machines)
    except Exception:
        logger.exception("Chyba při načítání seznamu strojů.")
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se načíst data strojů. Zkuste to prosím znovu.",
        )


@router.get(
    "/machines/{machine_id}/history",
    summary="Historie stavů konkrétního stroje",
)
async def get_machine_history(
    machine_id: str,
    request: Request,
    limit: int = 50,
) -> dict:
    """
    Vrátí historii stavů stroje seřazenou od nejnovějšího.

    Args:
        machine_id: ID stroje (např. 'linkaA-pc01').
        limit: Maximální počet záznamů (výchozí 50, max doporučeno 200).

    Returns:
        JSON s klíčem 'data': { machine: {...}, history: [...] }

    Raises:
        HTTPException 404: Pokud stroj s daným ID neexistuje.
    """
    try:
        machine = await request.app.state.machine_repo.get_by_id(machine_id)
        if machine is None:
            raise HTTPException(
                status_code=404,
                detail=f"Stroj '{machine_id}' nenalezen.",
            )

        history = await request.app.state.state_repo.get_history(machine_id, limit=limit)
        return _ok({"machine": machine, "history": history})

    except HTTPException:
        raise
    except Exception:
        logger.exception("Chyba při načítání historie stroje '%s'.", machine_id)
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se načíst historii stroje. Zkuste to prosím znovu.",
        )


@router.post(
    "/machines/{machine_id}/reset-fault",
    summary="Reset FAULT stavu — vědomé potvrzení poruchy operátorem",
)
async def reset_fault(
    machine_id: str,
    body: ResetFaultBody,
    request: Request,
) -> dict:
    """
    Resetuje stroj ze stavu FAULT do stavu STOPPED.

    Tato akce simuluje vědomé potvrzení poruchy operátorem.
    Stroj musí být ve stavu FAULT — jinak je požadavek odmítnut s 422.

    Args:
        machine_id: ID stroje k resetování.
        body: Volitelná poznámka (zobrazí se v dashboardu a historii).

    Returns:
        JSON s potvrzující zprávou.

    Raises:
        HTTPException 404: Stroj neexistuje.
        HTTPException 422: Stroj není ve stavu FAULT.
    """
    try:
        machine = await request.app.state.machine_repo.get_by_id(machine_id)
        if machine is None:
            raise HTTPException(
                status_code=404,
                detail=f"Stroj '{machine_id}' nenalezen.",
            )

        current_state = machine.get("state")
        if current_state != MachineStatus.FAULT.value:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Stroj '{machine_id}' není ve stavu FAULT "
                    f"(aktuální stav: {current_state}). Reset není možný."
                ),
            )

        success = request.app.state.simulator.force_machine_status(
            machine_id,
            MachineStatus.STOPPED,
            note=body.note,
        )

        if not success:
            raise HTTPException(
                status_code=500,
                detail="Nepodařilo se resetovat stav stroje.",
            )

        logger.info("Stroj '%s' byl resetován ze stavu FAULT. Poznámka: %s", machine_id, body.note)
        return _ok({"message": f"Stroj '{machine_id}' byl resetován do stavu STOPPED."})

    except HTTPException:
        raise
    except Exception:
        logger.exception("Chyba při resetování FAULT stroje '%s'.", machine_id)
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se resetovat stav stroje. Zkuste to prosím znovu.",
        )


@router.patch(
    "/machines/{machine_id}/position",
    summary="Aktualizace pozice stroje na mapě haly",
)
async def update_machine_position(
    machine_id: str,
    body: UpdatePositionBody,
    request: Request,
) -> dict:
    """
    Uloží pozici stroje na mapě haly (v procentech plochy mapy).

    Volá se po každém drag & drop přesunu stroje ve frontendu.
    Pozice je persistentní — uchována v databázi.

    Args:
        machine_id: ID stroje.
        body: Nová pozice { pos_x: 0–100, pos_y: 0–100 }.

    Returns:
        JSON s potvrzením.

    Raises:
        HTTPException 404: Stroj s daným ID neexistuje.
    """
    try:
        updated = await request.app.state.machine_repo.update_position(
            machine_id, body.pos_x, body.pos_y
        )
        if not updated:
            raise HTTPException(
                status_code=404,
                detail=f"Stroj '{machine_id}' nenalezen.",
            )
        return _ok({"message": "Pozice uložena.", "pos_x": body.pos_x, "pos_y": body.pos_y})

    except HTTPException:
        raise
    except Exception:
        logger.exception("Chyba při ukládání pozice stroje '%s'.", machine_id)
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se uložit pozici stroje. Zkuste to prosím znovu.",
        )
