"""
Repository pro testovací běhy — CRUD operace nad tabulkami test_runs a test_run_events.

Zpracovává akce z run_tracker.py a ukládá je do databáze.
Poskytuje čtecí metody pro API endpoint (historie bez limitu záznamu).
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
from typing import Optional

import aiosqlite

from backend.core.run_tracker import ChannelRunState, RunAction

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

# =============================================================================
# CORE LOGIC
# =============================================================================


class RunRepository:
    """
    Repository pro testovací běhy (test_runs + test_run_events).

    Každý kanál na stanici může mít libovolný počet historických běhů.
    Jeden otevřený běh (ended_at IS NULL) na kanál je maximum v konzistentním stavu.
    """

    def __init__(self, conn: aiosqlite.Connection) -> None:
        """
        Args:
            conn: Sdílené databázové připojení spravované aplikací.
        """
        self._conn = conn

    # ------------------------------------------------------------------
    # Čtení stavu pro run_tracker
    # ------------------------------------------------------------------

    async def get_channel_run_state(
        self, machine_id: str, channel_id: str
    ) -> ChannelRunState:
        """
        Načte aktuální stav kanálu potřebný pro run_tracker — otevřený běh + poslední stav.

        Pokud kanál nebyl dosud v DB, vrátí výchozí ChannelRunState (open_run_id=None).

        Args:
            machine_id: ID stanice.
            channel_id: ID kanálu.

        Returns:
            ChannelRunState s aktuálními daty z DB.

        Raises:
            aiosqlite.Error: Pokud selže databázová operace.
        """
        # Otevřený běh — ended_at IS NULL
        async with self._conn.execute(
            """
            SELECT id, project_number, dut_name, cycle_count_start
            FROM test_runs
            WHERE machine_id = ? AND channel_id = ? AND ended_at IS NULL
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (machine_id, channel_id),
        ) as cursor:
            run_row = await cursor.fetchone()

        # Poslední stav z test_channels
        async with self._conn.execute(
            """
            SELECT status, project_number, dut_name, cycle_count
            FROM test_channels
            WHERE machine_id = ? AND channel_id = ?
            """,
            (machine_id, channel_id),
        ) as cursor:
            ch_row = await cursor.fetchone()

        return ChannelRunState(
            channel_id=channel_id,
            open_run_id=run_row["id"]          if run_row else None,
            prev_status=ch_row["status"]       if ch_row  else None,
            prev_project=ch_row["project_number"] if ch_row else None,
            prev_dut=ch_row["dut_name"]        if ch_row  else None,
            prev_cycle=ch_row["cycle_count"]   if ch_row  else 0,
        )

    # ------------------------------------------------------------------
    # Zpracování akcí z run_tracker
    # ------------------------------------------------------------------

    async def apply_action(self, action: RunAction) -> Optional[int]:
        """
        Provede jednu databázovou akci vydanou run_trackerem.

        Druhy akcí:
        - 'open':  Otevře nový testovací běh, přidá první event.
        - 'event': Přidá event přechodu stavu do existujícího běhu.
        - 'close': Uzavře běh a aktualizuje souhrn (final_status, ended_at, duration).

        Args:
            action: RunAction z core/run_tracker.py.

        Returns:
            ID nově vytvořeného run záznamu pro 'open' akci, jinak None.

        Raises:
            aiosqlite.Error: Pokud selže databázová operace.
        """
        if action.kind == "open":
            return await self._open_run(action)
        elif action.kind == "event":
            await self._add_event(action)
        elif action.kind == "close":
            await self._close_run(action)
        else:
            logger.warning("run_repository: neznámá akce '%s'", action.kind)

        return None

    async def _open_run(self, action: RunAction) -> int:
        """
        Otevře nový testovací běh a přidá zahajovací event RUNNING.

        Args:
            action: RunAction s kind='open'.

        Returns:
            ID nového test_run záznamu.

        Raises:
            aiosqlite.Error: Pokud selže INSERT.
        """
        async with self._conn.execute(
            """
            INSERT INTO test_runs
                (machine_id, channel_id, project_number, dut_name,
                 started_at, cycle_count_start)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                action.machine_id,
                action.channel_id,
                action.project_number,
                action.dut_name,
                action.timestamp,
                action.cycle_count,
            ),
        ) as cursor:
            run_id = cursor.lastrowid

        # Zahajovací event
        await self._conn.execute(
            """
            INSERT INTO test_run_events (run_id, status, started_at)
            VALUES (?, ?, ?)
            """,
            (run_id, action.status, action.timestamp),
        )
        await self._conn.commit()

        logger.debug(
            "Nový test run #%d: %s / %s (projekt: %s)",
            run_id, action.machine_id, action.channel_id, action.project_number,
        )
        return run_id

    async def _add_event(self, action: RunAction) -> None:
        """
        Přidá event přechodu stavu do existujícího běhu.
        Zároveň uzavře předchozí event (ended_at).

        Args:
            action: RunAction s kind='event'.

        Raises:
            aiosqlite.Error: Pokud selže UPDATE nebo INSERT.
        """
        # Uzavři poslední otevřený event tohoto běhu
        await self._conn.execute(
            """
            UPDATE test_run_events
            SET ended_at = ?
            WHERE run_id = ? AND ended_at IS NULL
            """,
            (action.timestamp, action.run_id),
        )
        # Přidej nový event
        await self._conn.execute(
            """
            INSERT INTO test_run_events (run_id, status, started_at)
            VALUES (?, ?, ?)
            """,
            (action.run_id, action.status, action.timestamp),
        )
        await self._conn.commit()

    async def _close_run(self, action: RunAction) -> None:
        """
        Uzavře testovací běh — nastaví ended_at, final_status, cycle_count_end
        a vypočítá souhrnné doby pro každý stav.

        Args:
            action: RunAction s kind='close'.

        Raises:
            aiosqlite.Error: Pokud selže UPDATE.
        """
        # Uzavři poslední event
        await self._conn.execute(
            """
            UPDATE test_run_events
            SET ended_at = ?
            WHERE run_id = ? AND ended_at IS NULL
            """,
            (action.timestamp, action.run_id),
        )

        # Vypočítej souhrnné doby z eventů
        durations = await self._calculate_durations(action.run_id)

        await self._conn.execute(
            """
            UPDATE test_runs
            SET ended_at           = ?,
                final_status       = ?,
                cycle_count_end    = ?,
                duration_running_s = ?,
                duration_stopped_s = ?,
                duration_fault_s   = ?
            WHERE id = ?
            """,
            (
                action.timestamp,
                action.status,
                action.cycle_count,
                durations.get("RUNNING", 0.0),
                durations.get("STOPPED", 0.0),
                durations.get("FAULT",   0.0),
                action.run_id,
            ),
        )
        await self._conn.commit()

        logger.info(
            "Test run #%d uzavřen jako %s (cykly: %d)",
            action.run_id, action.status, action.cycle_count,
        )

    async def _calculate_durations(self, run_id: int) -> dict[str, float]:
        """
        Vypočítá souhrnné doby trvání pro každý stav z uzavřených eventů.

        Eventy bez ended_at jsou ignorovány (neměly by existovat po close).

        Args:
            run_id: ID testovacího běhu.

        Returns:
            Slovník {status: sekund_float}.

        Raises:
            aiosqlite.Error: Pokud selže SELECT.
        """
        async with self._conn.execute(
            """
            SELECT status,
                   SUM(
                       (julianday(ended_at) - julianday(started_at)) * 86400.0
                   ) AS total_s
            FROM test_run_events
            WHERE run_id = ? AND ended_at IS NOT NULL
            GROUP BY status
            """,
            (run_id,),
        ) as cursor:
            rows = await cursor.fetchall()

        return {row["status"]: (row["total_s"] or 0.0) for row in rows}

    # ------------------------------------------------------------------
    # Čtení pro API
    # ------------------------------------------------------------------

    async def get_runs_for_channel(
        self,
        machine_id:  str,
        channel_id:  str,
        limit:       Optional[int] = None,
        offset:      int = 0,
    ) -> list[dict]:
        """
        Vrátí historii testovacích běhů pro kanál — od nejnovějšího.

        Historie je bez limitu počtu záznamů pokud `limit` není explicitně zadán.
        Frontend si může vyžádat stránkování přes `offset`.

        Args:
            machine_id: ID stanice.
            channel_id: ID kanálu.
            limit:      Maximální počet výsledků (None = vše).
            offset:     Přeskočit prvních N záznamů.

        Returns:
            Seznam dicts s klíči odpovídajícími sloupcům test_runs.

        Raises:
            aiosqlite.Error: Pokud selže SELECT.
        """
        sql = """
            SELECT id, project_number, dut_name,
                   started_at, ended_at, final_status,
                   duration_running_s, duration_stopped_s, duration_fault_s,
                   cycle_count_start, cycle_count_end
            FROM test_runs
            WHERE machine_id = ? AND channel_id = ?
            ORDER BY started_at DESC
        """
        params: list = [machine_id, channel_id]

        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])
        elif offset > 0:
            sql += " OFFSET ?"
            params.append(offset)

        async with self._conn.execute(sql, params) as cursor:
            rows = await cursor.fetchall()

        return [dict(row) for row in rows]

    async def get_run_events(self, run_id: int) -> list[dict]:
        """
        Vrátí seznam eventů (přechodů stavů) pro jeden testovací běh.

        Args:
            run_id: ID testovacího běhu.

        Returns:
            Seznam dicts s klíči id, status, started_at, ended_at.

        Raises:
            aiosqlite.Error: Pokud selže SELECT.
        """
        async with self._conn.execute(
            """
            SELECT id, status, started_at, ended_at
            FROM test_run_events
            WHERE run_id = ?
            ORDER BY started_at ASC
            """,
            (run_id,),
        ) as cursor:
            rows = await cursor.fetchall()

        return [dict(row) for row in rows]

    async def get_all_runs(
        self,
        machine_id: Optional[str] = None,
        limit:      int = 50,
        offset:     int = 0,
    ) -> list[dict]:
        """
        Vrátí souhrnný přehled testovacích běhů přes všechny stanice — pro pohled Historie.

        Každý řádek obsahuje i display_name stanice (JOIN s tabulkou machines)
        pro čitelné zobrazení v tabulce bez nutnosti dalšího volání.

        Řazení: nejnovější started_at první. Probíhající běhy (ended_at IS NULL) jsou nahoře.

        Args:
            machine_id: Filtruje výsledky na konkrétní stanici (None = vše).
            limit:      Maximální počet řádků (výchozí 50).
            offset:     Přeskočit prvních N záznamů pro stránkování.

        Returns:
            Seznam dicts s klíči:
            id, machine_id, display_name, channel_id, project_number, dut_name,
            started_at, ended_at, final_status, duration_running_s,
            cycle_count_start, cycle_count_end.

        Raises:
            aiosqlite.Error: Pokud selže SELECT.
        """
        where  = "WHERE r.machine_id = ?" if machine_id else ""
        params: list = []
        if machine_id:
            params.append(machine_id)

        sql = f"""
            SELECT
                r.id,
                r.machine_id,
                m.display_name,
                r.channel_id,
                r.project_number,
                r.dut_name,
                r.started_at,
                r.ended_at,
                r.final_status,
                r.duration_running_s,
                r.duration_stopped_s,
                r.duration_fault_s,
                r.cycle_count_start,
                r.cycle_count_end
            FROM test_runs r
            LEFT JOIN machines m ON m.id = r.machine_id
            {where}
            ORDER BY
                CASE WHEN r.ended_at IS NULL THEN 0 ELSE 1 END ASC,
                r.started_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])

        async with self._conn.execute(sql, params) as cursor:
            rows = await cursor.fetchall()

        return [dict(row) for row in rows]

    async def count_all_runs(self, machine_id: Optional[str] = None) -> int:
        """
        Vrátí celkový počet testovacích běhů (pro výpočet počtu stránek).

        Args:
            machine_id: Filtruje na konkrétní stanici (None = vše).

        Returns:
            Celkový počet záznamů.

        Raises:
            aiosqlite.Error: Pokud selže SELECT.
        """
        if machine_id:
            sql = "SELECT COUNT(*) FROM test_runs WHERE machine_id = ?"
            params: list = [machine_id]
        else:
            sql = "SELECT COUNT(*) FROM test_runs"
            params = []

        async with self._conn.execute(sql, params) as cursor:
            row = await cursor.fetchone()

        return row[0] if row else 0
