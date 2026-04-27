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

_CREATE_MACHINE_STATES = """
CREATE TABLE IF NOT EXISTS machine_states (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id   TEXT NOT NULL,
    state        TEXT NOT NULL,
    program_name TEXT,
    note         TEXT,
    recorded_at  TEXT NOT NULL,
    FOREIGN KEY (machine_id) REFERENCES machines(id)
);
"""

_CREATE_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_states_machine_id   ON machine_states(machine_id);",
    "CREATE INDEX IF NOT EXISTS idx_states_recorded_at  ON machine_states(recorded_at);",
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
    await conn.execute(_CREATE_MACHINE_STATES)
    for idx_sql in _CREATE_INDEXES:
        await conn.execute(idx_sql)

    # Migrace: přidej sloupce pozice pokud chybí (ALTER TABLE ignoruje pokud existují)
    for migration_sql in _MIGRATE_MACHINES_POS:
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
