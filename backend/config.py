"""
Konfigurace aplikace MachineViz.

Hodnoty jsou načítány z prostředí (.env soubor nebo systémové proměnné).
Výchozí hodnoty jsou vhodné pro lokální vývoj.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

# =============================================================================
# CORE LOGIC
# =============================================================================

load_dotenv()


@dataclass
class AppConfig:
    """
    Konfigurace aplikace načtená z prostředí.

    Všechny hodnoty mají rozumné výchozí hodnoty pro lokální vývoj.
    Na produkci je přepiš přes proměnné prostředí nebo .env soubor.
    """

    db_path: str = "machinviz.db"
    simulator_tick_interval: float = 5.0
    simulator_seed: Optional[int] = None
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"


def _load_from_env() -> AppConfig:
    """
    Načte konfiguraci z proměnných prostředí.

    Returns:
        AppConfig naplněný hodnotami z prostředí (nebo výchozími hodnotami).
    """
    cfg = AppConfig()
    cfg.db_path = os.getenv("DB_PATH", cfg.db_path)
    cfg.simulator_tick_interval = float(os.getenv("TICK_INTERVAL", str(cfg.simulator_tick_interval)))
    seed_env = os.getenv("SIMULATOR_SEED")
    cfg.simulator_seed = int(seed_env) if seed_env else None
    cfg.host = os.getenv("HOST", cfg.host)
    cfg.port = int(os.getenv("PORT", str(cfg.port)))
    cfg.log_level = os.getenv("LOG_LEVEL", cfg.log_level).upper()
    return cfg


# Singleton instance — importuj toto všude kde potřebuješ konfiguraci.
config: AppConfig = _load_from_env()
