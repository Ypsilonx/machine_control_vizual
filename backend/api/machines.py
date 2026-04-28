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
from typing import Any, Optional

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
    limit: Optional[int] = None,
    offset: int = 0,
) -> dict:
    """
    Vrátí historii testovacích běhů pro zadaný kanál — od nejnovějšího.

    Args:
        machine_id: ID stanice (např. 'zkusobna-st01').
        channel_id: ID kanálu (např. 'slot-1').
        limit: Maximální počet záznamů (výchozí bez limitu).
        offset: Přeskočit prvních N záznamů pro stránkování.

    Returns:
        JSON s klíčem 'data': { machine_id, channel_id, runs[] }

    Raises:
        HTTPException 404: Stanice neexistuje.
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


@router.get(
    "/runs",
    summary="Globální přehled testovacích běhů přes všechny stanice",
)
async def get_all_runs(
    request: Request,
    machine_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """
    Vrátí přehledový seznam testovacích běhů ze všech stanic — pro pohled Historie.

    Probíhající běhy (ended_at IS NULL) jsou řazeny před ukončené.
    Ukončené jsou seřazeny od nejnovějšího.

    Args:
        machine_id: Filtruje výsledky na konkrétní stanici (None = vše).
        limit:      Počet záznamů na stránku (výchozí 50).
        offset:     Přeskočit prvních N záznamů (stránkování).

    Returns:
        JSON s klíčem 'data': { runs: [...], total: int, limit: int, offset: int }
        Každý run obsahuje: id, machine_id, display_name, channel_id,
        project_number, dut_name, started_at, ended_at, final_status,
        duration_running_s, duration_stopped_s, duration_fault_s,
        cycle_count_start, cycle_count_end.
    """
    try:
        runs = await request.app.state.run_repo.get_all_runs(
            machine_id=machine_id,
            limit=limit,
            offset=offset,
        )
        total = await request.app.state.run_repo.count_all_runs(machine_id=machine_id)
        return _ok({
            "runs":   runs,
            "total":  total,
            "limit":  limit,
            "offset": offset,
        })
    except Exception:
        logger.exception("Chyba při načítání globálního přehledu testovacích běhů.")
        raise HTTPException(
            status_code=500,
            detail="Nepodařilo se načíst historii testů. Zkuste to prosím znovu.",
        )
