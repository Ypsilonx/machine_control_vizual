"""
Správa databázového připojení a inicializace schématu SQLite.

Schéma odpovídá specifikaci v docs/ARCHITECTURE.md.
Používá WAL mode pro lepší souběžnost čtení/zápisu.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging

import aiosqlite

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

# =============================================================================
# CORE LOGIC — SQL schéma
# =============================================================================

_CREATE_MACHINES = """
CREATE TABLE IF NOT EXISTS machines (
    id           TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    pos_x        REAL,
    pos_y        REAL
);
"""

# Migrace pro existující DB — přidá sloupce pokud ještě neexistují
_MIGRATE_MACHINES_POS = [
    "ALTER TABLE machines ADD COLUMN pos_x REAL;",
    "ALTER TABLE machines ADD COLUMN pos_y REAL;",
]

_CREATE_MACHINE_CURRENT = """
CREATE TABLE IF NOT EXISTS machine_current (
    machine_id   TEXT PRIMARY KEY,
    state        TEXT NOT NULL,
    program_name TEXT,
    note         TEXT,
    last_seen    TEXT NOT NULL,
    state_since  TEXT NOT NULL,
    FOREIGN KEY (machine_id) REFERENCES machines(id)
);
"""

# test_channels: aktuální stav každého testovacího kanálu na stanici.
# Upsertuje se při každé zprávě — vždy obsahuje poslední known stav.
_CREATE_TEST_CHANNELS = """
CREATE TABLE IF NOT EXISTS test_channels (
    machine_id      TEXT NOT NULL,
    channel_id      TEXT NOT NULL,
    status          TEXT NOT NULL,
    dut_name        TEXT,
    project_number  TEXT,
    cycle_count     INTEGER NOT NULL DEFAULT 0,
    cycle_target    INTEGER,
    progress_pct    REAL,
    eta_seconds     INTEGER,
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (machine_id, channel_id),
    FOREIGN KEY (machine_id) REFERENCES machines(id)
);
"""

_CREATE_MACHINE_STATES = """
CREATE TABLE IF NOT EXISTS machine_states (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id    TEXT NOT NULL,
    state         TEXT NOT NULL,
    note          TEXT,
    channels_json TEXT,
    recorded_at   TEXT NOT NULL,
    FOREIGN KEY (machine_id) REFERENCES machines(id)
);
"""

# Migrace pro existující machine_states — přidá channels_json pokud chybí
_MIGRATE_MACHINE_STATES = [
    "ALTER TABLE machine_states ADD COLUMN channels_json TEXT;",
]

_CREATE_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_states_machine_id   ON machine_states(machine_id);",
    "CREATE INDEX IF NOT EXISTS idx_states_recorded_at  ON machine_states(recorded_at);",
    "CREATE INDEX IF NOT EXISTS idx_channels_machine_id ON test_channels(machine_id);",
]

# test_runs: každý testovací běh na jednom kanálu.
# Běh začíná při prvním RUNNING stavu kanálu s daným project_number.
# Uzavírá se přechodem do COMPLETED nebo změnou project_number.
_CREATE_TEST_RUNS = """
CREATE TABLE IF NOT EXISTS test_runs (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id           TEXT    NOT NULL,
    channel_id           TEXT    NOT NULL,
    project_number       TEXT,
    dut_name             TEXT,
    started_at           TEXT    NOT NULL,
    ended_at             TEXT,
    final_status         TEXT,
    duration_running_s   REAL    NOT NULL DEFAULT 0,
    duration_stopped_s   REAL    NOT NULL DEFAULT 0,
    duration_fault_s     REAL    NOT NULL DEFAULT 0,
    cycle_count_start    INTEGER NOT NULL DEFAULT 0,
    cycle_count_end      INTEGER,
    FOREIGN KEY (machine_id) REFERENCES machines(id)
);
"""

# test_run_events: záznamy přechodů stavů uvnitř jednoho běhu.
# Každý přechod kanálu = nový event. Ukládáme čas zahájení i ukončení.
_CREATE_TEST_RUN_EVENTS = """
CREATE TABLE IF NOT EXISTS test_run_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id     INTEGER NOT NULL,
    status     TEXT    NOT NULL,
    started_at TEXT    NOT NULL,
    ended_at   TEXT,
    FOREIGN KEY (run_id) REFERENCES test_runs(id)
);
"""

_CREATE_RUNS_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_runs_machine_channel ON test_runs(machine_id, channel_id);",
    "CREATE INDEX IF NOT EXISTS idx_runs_started_at      ON test_runs(started_at);",
    "CREATE INDEX IF NOT EXISTS idx_events_run_id        ON test_run_events(run_id);",
]


async def create_tables(conn: aiosqlite.Connection) -> None:
    """
    Vytvoří databázové schéma pokud neexistuje.

    Bezpečné volat opakovaně (CREATE IF NOT EXISTS).

    Args:
        conn: Aktivní aiosqlite připojení.

    Raises:
        aiosqlite.Error: Pokud selže vytvoření schématu.
    """
    await conn.execute("PRAGMA journal_mode=WAL;")
    await conn.execute(_CREATE_MACHINES)
    await conn.execute(_CREATE_MACHINE_CURRENT)
    await conn.execute(_CREATE_TEST_CHANNELS)
    await conn.execute(_CREATE_MACHINE_STATES)
    await conn.execute(_CREATE_TEST_RUNS)
    await conn.execute(_CREATE_TEST_RUN_EVENTS)

    for idx_sql in [*_CREATE_INDEXES, *_CREATE_RUNS_INDEXES]:
        await conn.execute(idx_sql)

    # Migrace: přidej sloupce pokud chybí (ALTER TABLE selže tiše pokud existují)
    for migration_sql in [*_MIGRATE_MACHINES_POS, *_MIGRATE_MACHINE_STATES]:
        try:
            await conn.execute(migration_sql)
        except Exception:
            # Sloupec již existuje — ignorujeme
            pass

    await conn.commit()
    logger.info("Databázové schéma inicializováno.")


async def open_connection(db_path: str) -> aiosqlite.Connection:
    """
    Otevře databázové připojení a nastaví row_factory pro dict-like přístup.

    Args:
        db_path: Cesta k SQLite souboru, nebo ':memory:' pro in-memory DB.

    Returns:
        Otevřené aiosqlite.Connection připravené k použití.

    Raises:
        aiosqlite.Error: Pokud se nepodaří otevřít soubor.
    """
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    logger.info("Databáze otevřena: %s", db_path)
    return conn
