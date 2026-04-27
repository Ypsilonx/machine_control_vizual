"""
Repository vrstva — datový přístup pro stroje a jejich stavy.

Každá třída zapouzdřuje SQL dotazy pro jednu entitu.
Routery nikdy nepřistupují přímo k DB — volají výhradně tyto metody.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
from datetime import datetime, timezone
from typing import Optional

import aiosqlite

from backend.core.schemas import MQTTStatusPayload

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

# =============================================================================
# CORE LOGIC
# =============================================================================


class MachineRepository:
    """
    Repository pro statická data strojů (tabulky machines + machine_current).

    Poskytuje metody pro registraci strojů a čtení jejich aktuálního stavu.
    """

    def __init__(self, conn: aiosqlite.Connection) -> None:
        """
        Args:
            conn: Sdílené databázové připojení spravované aplikací.
        """
        self._conn = conn

    async def ensure_registered(self, machine_id: str, display_name: str) -> None:
        """
        Zaregistruje stroj pokud ještě neexistuje v databázi.

        Použití INSERT OR IGNORE zajišťuje idempotentnost —
        bezpečné volat opakovaně při každém startu.

        Args:
            machine_id: Unikátní ID stroje.
            display_name: Čitelný název pro UI.

        Raises:
            aiosqlite.Error: Pokud selže databázová operace.
        """
        try:
            await self._conn.execute(
                "INSERT OR IGNORE INTO machines (id, display_name, created_at) VALUES (?, ?, ?)",
                (machine_id, display_name, datetime.now(timezone.utc).isoformat()),
            )
            await self._conn.commit()
        except Exception as e:
            logger.error("Chyba při registraci stroje '%s': %s", machine_id, e)
            raise

    async def get_all_with_current_state(self) -> list[dict]:
        """
        Vrátí všechny stroje s jejich aktuálním stavem (JOIN machines + machine_current).

        Returns:
            Seznam dictů — každý obsahuje: id, display_name, state, program_name,
            note, state_since, last_seen. Seřazeno dle display_name.

        Raises:
            aiosqlite.Error: Pokud selže databázový dotaz.
        """
        try:
            async with self._conn.execute("""
                SELECT
                    m.id,
                    m.display_name,
                    m.pos_x,
                    m.pos_y,
                    mc.state,
                    mc.program_name,
                    mc.note,
                    mc.state_since,
                    mc.last_seen
                FROM machines m
                LEFT JOIN machine_current mc ON m.id = mc.machine_id
                ORDER BY m.display_name
            """) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error("Chyba při načítání seznamu strojů: %s", e)
            raise

    async def update_position(self, machine_id: str, pos_x: float, pos_y: float) -> bool:
        """
        Uloží pozici stroje na mapě haly.

        Pozice je vyjádřena v procentech šířky/výšky mapového plátna (0–100).

        Args:
            machine_id: ID stroje.
            pos_x: Horizontální pozice v procentech (0 = levý kraj, 100 = pravý).
            pos_y: Vertikální pozice v procentech (0 = horní край, 100 = dolní).

        Returns:
            True pokud byl stroj nalezen a aktualizován, False pokud neexistuje.

        Raises:
            aiosqlite.Error: Pokud selže databázová operace.
        """
        try:
            async with self._conn.execute(
                "UPDATE machines SET pos_x = ?, pos_y = ? WHERE id = ?",
                (pos_x, pos_y, machine_id),
            ) as cursor:
                updated = cursor.rowcount
            await self._conn.commit()
            return updated > 0
        except Exception as e:
            logger.error("Chyba při ukládání pozice stroje '%s': %s", machine_id, e)
            raise

    async def get_by_id(self, machine_id: str) -> Optional[dict]:
        """
        Vrátí stroj s aktuálním stavem podle ID.

        Args:
            machine_id: ID hledaného stroje.

        Returns:
            Dict se stavem stroje nebo None pokud stroj neexistuje.

        Raises:
            aiosqlite.Error: Pokud selže databázový dotaz.
        """
        try:
            async with self._conn.execute("""
                SELECT
                    m.id,
                    m.display_name,
                    mc.state,
                    mc.program_name,
                    mc.note,
                    mc.state_since,
                    mc.last_seen
                FROM machines m
                LEFT JOIN machine_current mc ON m.id = mc.machine_id
                WHERE m.id = ?
            """, (machine_id,)) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error("Chyba při načítání stroje '%s': %s", machine_id, e)
            raise


class StateRepository:
    """
    Repository pro stavové záznamy strojů (tabulky machine_current + machine_states).

    Každý příchozí payload uloží jako:
    - Upsert do machine_current (rychlý snapshot pro dashboard)
    - Insert do machine_states (neměnná historie)
    """

    def __init__(self, conn: aiosqlite.Connection) -> None:
        """
        Args:
            conn: Sdílené databázové připojení spravované aplikací.
        """
        self._conn = conn

    async def record_state(self, payload: MQTTStatusPayload) -> None:
        """
        Uloží stavovou zprávu do databáze.

        Atomicky aktualizuje machine_current a přidá záznam do machine_states.
        Pokud stroj ještě nemá záznam v machine_current, vytvoří ho.

        Args:
            payload: Validovaný payload ze simulátoru nebo MQTT agenta.

        Raises:
            aiosqlite.Error: Pokud selže databázová operace.
        """
        ts = payload.timestamp.isoformat()
        state_since = payload.state_since.isoformat()

        try:
            await self._conn.execute("""
                INSERT INTO machine_current
                    (machine_id, state, program_name, note, last_seen, state_since)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(machine_id) DO UPDATE SET
                    state        = excluded.state,
                    program_name = excluded.program_name,
                    note         = excluded.note,
                    last_seen    = excluded.last_seen,
                    state_since  = excluded.state_since
            """, (
                payload.machine_id,
                payload.status.value,
                payload.program_name,
                payload.note,
                ts,
                state_since,
            ))

            await self._conn.execute("""
                INSERT INTO machine_states
                    (machine_id, state, program_name, note, recorded_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                payload.machine_id,
                payload.status.value,
                payload.program_name,
                payload.note,
                ts,
            ))

            await self._conn.commit()

        except Exception as e:
            logger.error(
                "Chyba při ukládání stavu stroje '%s' (stav=%s): %s",
                payload.machine_id,
                payload.status.value,
                e,
            )
            raise

    async def get_history(
        self,
        machine_id: str,
        limit: int = 50,
    ) -> list[dict]:
        """
        Vrátí historii stavů stroje seřazenou od nejnovějšího.

        Args:
            machine_id: ID stroje.
            limit: Maximální počet vrácených záznamů (výchozí 50).

        Returns:
            Seznam dictů — každý obsahuje: state, program_name, note, recorded_at.

        Raises:
            aiosqlite.Error: Pokud selže databázový dotaz.
        """
        try:
            async with self._conn.execute("""
                SELECT state, program_name, note, recorded_at
                FROM machine_states
                WHERE machine_id = ?
                ORDER BY recorded_at DESC
                LIMIT ?
            """, (machine_id, limit)) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error("Chyba při načítání historie stroje '%s': %s", machine_id, e)
            raise
