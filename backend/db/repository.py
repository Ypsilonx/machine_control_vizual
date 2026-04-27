"""
Repository vrstva — datový přístup pro testovací stanice a jejich testy.

Každá třída zapouzdřuje SQL dotazy pro jednu entitu.
Routery nikdy nepřistupují přímo k DB — volají výhradně tyto metody.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import json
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
    Repository pro statická data testovacích stanic (tabulky machines + machine_current).

    Poskytuje metody pro registraci stanic a čtení jejich aktuálního stavu
    včetně aktuálních testovacích kanálů.
    """

    def __init__(self, conn: aiosqlite.Connection) -> None:
        """
        Args:
            conn: Sdílené databázové připojení spravované aplikací.
        """
        self._conn = conn

    async def ensure_registered(self, machine_id: str, display_name: str) -> None:
        """
        Zaregistruje stanici pokud ještě neexistuje v databázi.

        Použití INSERT OR IGNORE zajišťuje idempotentnost —
        bezpečné volat opakovaně při každém startu.

        Args:
            machine_id: Unikátní ID stanice.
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
            logger.error("Chyba při registraci stanice '%s': %s", machine_id, e)
            raise

    async def get_all_with_current_state(self) -> list[dict]:
        """
        Vrátí všechny stanice s jejich aktuálním stavem a testovacími kanály.

        Provede dva dotazy: jeden pro stanice + aktuální stav, druhý pro kanály.
        Kanály jsou připojeny ke každé stanici jako seznam.

        Returns:
            Seznam dictů — každý obsahuje: id, display_name, pos_x, pos_y,
            state, note, state_since, last_seen, channels[]. Seřazeno dle display_name.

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
                    mc.note,
                    mc.state_since,
                    mc.last_seen
                FROM machines m
                LEFT JOIN machine_current mc ON m.id = mc.machine_id
                ORDER BY m.display_name
            """) as cursor:
                rows = await cursor.fetchall()
                machines = [dict(row) for row in rows]

            channels_by_machine = await self._fetch_channels_grouped()
            for machine in machines:
                machine["channels"] = channels_by_machine.get(machine["id"], [])

            return machines
        except Exception as e:
            logger.error("Chyba při načítání seznamu stanic: %s", e)
            raise

    async def get_by_id(self, machine_id: str) -> Optional[dict]:
        """
        Vrátí stanici s aktuálním stavem a kanály podle ID.

        Args:
            machine_id: ID hledané stanice.

        Returns:
            Dict se stavem stanice a kanály, nebo None pokud stanice neexistuje.

        Raises:
            aiosqlite.Error: Pokud selže databázový dotaz.
        """
        try:
            async with self._conn.execute("""
                SELECT
                    m.id,
                    m.display_name,
                    mc.state,
                    mc.note,
                    mc.state_since,
                    mc.last_seen
                FROM machines m
                LEFT JOIN machine_current mc ON m.id = mc.machine_id
                WHERE m.id = ?
            """, (machine_id,)) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
                machine = dict(row)

            channels_by_machine = await self._fetch_channels_grouped(machine_id)
            machine["channels"] = channels_by_machine.get(machine_id, [])
            return machine
        except Exception as e:
            logger.error("Chyba při načítání stanice '%s': %s", machine_id, e)
            raise

    async def update_position(self, machine_id: str, pos_x: float, pos_y: float) -> bool:
        """
        Uloží pozici stanice na mapě haly.

        Pozice je vyjádřena v procentech šířky/výšky mapového plátna (0–100).

        Args:
            machine_id: ID stanice.
            pos_x: Horizontální pozice v procentech (0 = levý kraj, 100 = pravý).
            pos_y: Vertikální pozice v procentech (0 = horní kraj, 100 = dolní).

        Returns:
            True pokud byla stanice nalezena a aktualizována, False pokud neexistuje.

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
            logger.error("Chyba při ukládání pozice stanice '%s': %s", machine_id, e)
            raise

    async def _fetch_channels_grouped(
        self, machine_id: Optional[str] = None
    ) -> dict[str, list[dict]]:
        """
        Načte testovací kanály z DB a seskupí je dle machine_id.

        Args:
            machine_id: Pokud zadáno, načte kanály pouze pro tuto stanici.
                        Jinak načte kanály pro všechny stanice.

        Returns:
            Dict {machine_id: [channel_dict, ...]}.
        """
        if machine_id is not None:
            sql = "SELECT * FROM test_channels WHERE machine_id = ? ORDER BY channel_id"
            params: tuple = (machine_id,)
        else:
            sql = "SELECT * FROM test_channels ORDER BY machine_id, channel_id"
            params = ()

        async with self._conn.execute(sql, params) as cursor:
            rows = await cursor.fetchall()

        grouped: dict[str, list[dict]] = {}
        for row in rows:
            row_dict = dict(row)
            mid = row_dict["machine_id"]
            if mid not in grouped:
                grouped[mid] = []
            grouped[mid].append(row_dict)
        return grouped


class StateRepository:
    """
    Repository pro stavové záznamy stanic a testovacích kanálů.

    Každý příchozí payload uloží jako:
    - Upsert do machine_current (rychlý snapshot stavu stanice pro dashboard)
    - Upsert do test_channels (aktuální stav každého kanálu)
    - Insert do machine_states POUZE při změně stavu stanice (historie přechodů)
    """

    def __init__(self, conn: aiosqlite.Connection) -> None:
        """
        Args:
            conn: Sdílené databázové připojení spravované aplikací.
        """
        self._conn = conn

    async def record_state(self, payload: MQTTStatusPayload) -> None:
        """
        Uloží stavovou zprávu stanice a kanálů do databáze.

        Operace:
        1. Upsert machine_current — state_since se aktualizuje pouze při změně stavu.
        2. Upsert každého kanálu do test_channels.
        3. Insert do machine_states pouze pokud se stav stanice změnil.

        Args:
            payload: Validovaný payload ze simulátoru nebo MQTT agenta.

        Raises:
            aiosqlite.Error: Pokud selže databázová operace.
        """
        ts = payload.timestamp.isoformat()
        new_state = payload.station_status.value

        try:
            # Zjistíme zda se stav stanice mění (pro rozhodnutí o zápisu do historie)
            async with self._conn.execute(
                "SELECT state FROM machine_current WHERE machine_id = ?",
                (payload.machine_id,),
            ) as cursor:
                existing = await cursor.fetchone()
            state_changed = existing is None or existing["state"] != new_state

            # Upsert machine_current — state_since jen při změně stavu
            state_since = payload.state_since.isoformat()
            await self._conn.execute("""
                INSERT INTO machine_current
                    (machine_id, state, note, last_seen, state_since)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(machine_id) DO UPDATE SET
                    state       = excluded.state,
                    note        = excluded.note,
                    last_seen   = excluded.last_seen,
                    state_since = CASE
                        WHEN machine_current.state != excluded.state THEN excluded.state_since
                        ELSE machine_current.state_since
                    END
            """, (payload.machine_id, new_state, payload.note, ts, state_since))

            # Upsert testovacích kanálů
            for ch in payload.channels:
                await self._conn.execute("""
                    INSERT INTO test_channels
                        (machine_id, channel_id, status, dut_name, project_number,
                         cycle_count, cycle_target, progress_pct, eta_seconds, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(machine_id, channel_id) DO UPDATE SET
                        status         = excluded.status,
                        dut_name       = excluded.dut_name,
                        project_number = excluded.project_number,
                        cycle_count    = excluded.cycle_count,
                        cycle_target   = excluded.cycle_target,
                        progress_pct   = excluded.progress_pct,
                        eta_seconds    = excluded.eta_seconds,
                        updated_at     = excluded.updated_at
                """, (
                    payload.machine_id, ch.channel_id, ch.status.value,
                    ch.dut_name, ch.project_number,
                    ch.cycle_count, ch.cycle_target, ch.progress_pct, ch.eta_seconds,
                    ts,
                ))

            # Do historie zapisujeme pouze změny stavu stanice — ne každý heartbeat
            if state_changed:
                channels_json = json.dumps([
                    {
                        "channel_id": ch.channel_id,
                        "status": ch.status.value,
                        "dut_name": ch.dut_name,
                        "project_number": ch.project_number,
                        "cycle_count": ch.cycle_count,
                        "cycle_target": ch.cycle_target,
                        "progress_pct": ch.progress_pct,
                    }
                    for ch in payload.channels
                ])
                await self._conn.execute("""
                    INSERT INTO machine_states
                        (machine_id, state, note, channels_json, recorded_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (payload.machine_id, new_state, payload.note, channels_json, ts))

            await self._conn.commit()

        except Exception as e:
            logger.error(
                "Chyba při ukládání stavu stanice '%s' (stav=%s): %s",
                payload.machine_id,
                new_state,
                e,
            )
            raise

    async def get_history(
        self,
        machine_id: str,
        limit: int = 50,
    ) -> list[dict]:
        """
        Vrátí historii přechodů stavů stanice seřazenou od nejnovějšího.

        Každý záznam zachycuje stav stanice a snapshot kanálů v okamžiku přechodu.

        Args:
            machine_id: ID stanice.
            limit: Maximální počet vrácených záznamů (výchozí 50).

        Returns:
            Seznam dictů — každý obsahuje: state, note, channels_json, recorded_at.

        Raises:
            aiosqlite.Error: Pokud selže databázový dotaz.
        """
        try:
            async with self._conn.execute("""
                SELECT state, note, channels_json, recorded_at
                FROM machine_states
                WHERE machine_id = ?
                ORDER BY recorded_at DESC
                LIMIT ?
            """, (machine_id, limit)) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error("Chyba při načítání historie stanice '%s': %s", machine_id, e)
            raise
