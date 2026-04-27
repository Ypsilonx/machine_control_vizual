"""
Sdílené fixtures pro integrační testy.

Vytváří izolovanou testovací instanci aplikace s in-memory SQLite databází
a simulátorem s velmi dlouhým tick intervalem (nevznikají náhodné přechody).
"""

# =============================================================================
# IMPORTS
# =============================================================================

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture(scope="function")
def app():
    """
    FastAPI aplikace s in-memory SQLite a vypnutými automatickými ticky.

    Každý test dostane čistou instanci — izolace zajištěna scope='function'.
    Tick interval 9999s znamená že simulátor neprovede žádný automatický tick
    během testu, ale initial broadcast při start() proběhne normálně.
    """
    return create_app(db_path=":memory:", tick_interval=9999.0)


@pytest.fixture(scope="function")
def client(app):
    """
    TestClient s aktivním lifespan (simulator + DB).

    Lifespan se spustí při vstupu do context manageru — simulátor
    provede initial broadcast a uloží stavy všech strojů do in-memory DB.
    """
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
