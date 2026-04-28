"""
Entry point aplikace MachineViz.

Tento soubor pouze kompozuje hotové komponenty dohromady.
Žádná business logika zde — jen DI (dependency injection) a lifecycle.

Spuštění:
    .venv\\Scripts\\uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
"""

# =============================================================================
# IMPORTS
# =============================================================================

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.api.machines import router as machines_router
from backend.api.websocket import WebSocketManager, router as ws_router
from backend.config import config
from backend.core.run_tracker import compute_run_actions
from backend.core.schemas import MQTTStatusPayload
from backend.db.database import create_tables, open_connection
from backend.db.repository import MachineRepository, StateRepository
from backend.db.run_repository import RunRepository
from backend.simulation.simulator import MachineSimulator

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=config.log_level,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# =============================================================================
# CORE LOGIC
# =============================================================================


async def _handle_status_update(
    payload: MQTTStatusPayload,
    state_repo: StateRepository,
    run_repo: RunRepository,
    ws_manager: WebSocketManager,
) -> None:
    """
    Zpracuje příchozí stavovou zprávu ze simulátoru (nebo MQTT agenta).

    Uloží stav do databáze, aktualizuje sledování testovacích běhů
    a broadcastuje všem WebSocket klientům.
    Chyba jednoho stroje nesmí rozbít zbytek — ošetřeno lokálně.

    Args:
        payload: Validovaná stavová zpráva.
        state_repo: Repository pro ukládání stavů.
        run_repo: Repository pro testovací běhy.
        ws_manager: Manager WebSocket připojení.
    """
    try:
        await state_repo.record_state(payload)

        # Sledování běhů — zpracuj každý kanál z payloadu
        for ch in payload.channels:
            try:
                ch_state = await run_repo.get_channel_run_state(
                    payload.machine_id, ch.channel_id
                )
                actions = compute_run_actions(
                    channel_state=ch_state,
                    new_status=ch.status.value,
                    new_project=ch.project_number,
                    new_dut=ch.dut_name,
                    new_cycle=ch.cycle_count,
                    machine_id=payload.machine_id,
                    timestamp=payload.timestamp.isoformat(),
                )
                for action in actions:
                    await run_repo.apply_action(action)
            except Exception:
                logger.exception(
                    "Chyba při sledování běhu. machine_id=%s, channel_id=%s",
                    payload.machine_id, ch.channel_id,
                )

        await ws_manager.broadcast_status(payload)
    except Exception:
        logger.exception(
            "Chyba při zpracování stavové zprávy. machine_id=%s, station_status=%s",
            payload.machine_id,
            payload.station_status.value,
        )


def _make_lifespan(
    db_path: str,
    tick_interval: float,
    seed: Optional[int],
):
    """
    Factory pro lifespan context manager.

    Parametrizace umožňuje testům předat in-memory DB a pomalý tick interval
    bez modifikace globální konfigurace.

    Args:
        db_path: Cesta k SQLite souboru (':memory:' pro testy).
        tick_interval: Interval mezi simulačními kroky v sekundách.
        seed: Seed pro RNG simulátoru (None = náhodný).

    Returns:
        Async context manager pro FastAPI lifespan.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        logger.info("=== MachineViz startuje ===")

        # Databáze
        conn = await open_connection(db_path)
        await create_tables(conn)

        machine_repo = MachineRepository(conn)
        state_repo = StateRepository(conn)
        run_repo = RunRepository(conn)
        ws_manager = WebSocketManager()

        # Simulátor
        simulator = MachineSimulator(
            tick_interval=tick_interval,
            seed=seed,
        )

        # Pre-registrace strojů v DB (display_name ze simulátoru)
        for machine_id, display_name in simulator.get_machine_display_names().items():
            await machine_repo.ensure_registered(machine_id, display_name)

        # Sada čekajících tasků — sledujeme je pro čisté ukončení bez race condition
        pending_tasks: set[asyncio.Task] = set()

        # Callback: simulátor → DB + WebSocket (asyncio.create_task = non-blocking)
        def on_status(payload: MQTTStatusPayload) -> None:
            task = asyncio.create_task(
                _handle_status_update(payload, state_repo, run_repo, ws_manager)
            )
            pending_tasks.add(task)
            # Automatické odebrání po dokončení — set se neplní donekonečna
            task.add_done_callback(pending_tasks.discard)

        simulator.set_status_callback(on_status)

        # Uložení do app.state — přístupné z routerů přes request.app.state
        app.state.machine_repo = machine_repo
        app.state.state_repo = state_repo
        app.state.run_repo = run_repo
        app.state.ws_manager = ws_manager
        app.state.simulator = simulator

        await simulator.start()

        # Počkáme na zpracování initial broadcast (stav všech stanic do DB)
        # bez toho by první HTTP request vrátil prázdná data
        if pending_tasks:
            await asyncio.gather(*pending_tasks, return_exceptions=True)

        logger.info("=== MachineViz připraven na http://%s:%d ===", config.host, config.port)

        yield  # Aplikace běží

        # Cleanup při ukončení
        logger.info("=== MachineViz ukončuje ===")
        await simulator.stop()

        # Počkáme na dokončení všech čekajících tasků zpracování stavů
        # PŘED zavřením DB — jinak race condition "Cannot operate on a closed database"
        if pending_tasks:
            await asyncio.gather(*pending_tasks, return_exceptions=True)

        await conn.close()
        logger.info("=== MachineViz ukončen ===")

    return lifespan


def create_app(
    db_path: Optional[str] = None,
    tick_interval: Optional[float] = None,
) -> FastAPI:
    """
    Vytvoří a zkonfiguruje FastAPI aplikaci.

    Args:
        db_path: Přepíše cestu k DB (pro testy: ':memory:').
        tick_interval: Přepíše tick interval (pro testy: vysoká hodnota).

    Returns:
        Plně nakonfigurovaná FastAPI instance.
    """
    _db_path = db_path if db_path is not None else config.db_path
    _tick_interval = tick_interval if tick_interval is not None else config.simulator_tick_interval

    app = FastAPI(
        title="MachineViz API",
        description="Monitorování průmyslových strojů v reálném čase.",
        version="0.1.0",
        lifespan=_make_lifespan(_db_path, _tick_interval, config.simulator_seed),
    )

    app.include_router(machines_router)
    app.include_router(ws_router)

    # Servírování frontendu ze složky frontend/ (pokud existuje)
    frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
    if os.path.isdir(frontend_dir) and os.path.exists(
        os.path.join(frontend_dir, "index.html")
    ):
        app.mount(
            "/",
            StaticFiles(directory=frontend_dir, html=True),
            name="static",
        )

    return app


# =============================================================================
# APLIKAČNÍ INSTANCE — importována uvicornem
# =============================================================================

app: FastAPI = create_app()
