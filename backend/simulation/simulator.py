"""
Orchestrátor simulace — MachineSimulator.

Implementuje MQTTClientInterface a řídí N virtuálních strojů.
Pravidelně volá tick() na každém stroji a výsledné payloady předává
přes callback registrovaný v rozhraní.

Záměr: tato třída je drop-in náhrada za reálný MQTT klient.
Výměna v main.py = jedna řádka, zbytek systému se nemění.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import asyncio
import logging
import random
from typing import Optional

from backend.core.models import MachineStatus
from backend.mqtt.interface import MQTTClientInterface
from backend.simulation.machine_sim import MachineSim

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

# Výchozí interval mezi ticky v sekundách.
# Kratší = rychlejší přechody (vhodné pro demo), delší = realističtější.
DEFAULT_TICK_INTERVAL: float = 5.0

# Předem definované stroje pro simulaci — realistická tovární prostředí.
# Každý tuple: (machine_id, display_name, initial_status)
_MACHINE_DEFINITIONS: list[tuple[str, str, MachineStatus]] = [
    ("linkaA-pc01", "Linka A – Stanice 1",  MachineStatus.RUNNING),
    ("linkaA-pc02", "Linka A – Stanice 2",  MachineStatus.RUNNING),
    ("linkaA-pc03", "Linka A – Stanice 3",  MachineStatus.STOPPED),
    ("linkaB-pc01", "Linka B – Stanice 1",  MachineStatus.RUNNING),
    ("linkaB-pc02", "Linka B – Stanice 2",  MachineStatus.MAINTENANCE),
    ("linkaB-pc03", "Linka B – Stanice 3",  MachineStatus.RUNNING),
    ("hala3-pc01",  "Hala 3 – Stanice 1",   MachineStatus.FAULT),
    ("hala3-pc02",  "Hala 3 – Stanice 2",   MachineStatus.RUNNING),
    ("hala3-pc03",  "Hala 3 – Stanice 3",   MachineStatus.OFFLINE),
    ("hala3-pc04",  "Hala 3 – Stanice 4",   MachineStatus.RUNNING),
    ("sklad-pc01",  "Sklad – Stanice 1",     MachineStatus.STOPPED),
    ("sklad-pc02",  "Sklad – Stanice 2",     MachineStatus.RUNNING),
]

# =============================================================================
# CORE LOGIC
# =============================================================================


class MachineSimulator(MQTTClientInterface):
    """
    Simulátor stavů strojů implementující MQTTClientInterface.

    Spravuje kolekci virtuálních strojů (MachineSim), pravidelně je
    aktualizuje a výsledné stavové zprávy předává callbacku — stejně jako
    by to dělal reálný MQTT klient poslouchající na brokeru.

    Použití:
        simulator = MachineSimulator(tick_interval=5.0, seed=42)
        simulator.set_status_callback(on_new_status)
        await simulator.start()
        # ... aplikace běží ...
        await simulator.stop()
    """

    def __init__(
        self,
        tick_interval: float = DEFAULT_TICK_INTERVAL,
        seed: Optional[int] = None,
    ) -> None:
        """
        Inicializuje simulátor s předdefinovanými stroji.

        Args:
            tick_interval: Interval mezi simulačními kroky v sekundách.
                           Výchozí je 5.0 s. Pro rychlé demo použij 2.0.
            seed: Seed pro generátor náhodných čísel. Zadej pro
                  reprodukovatelné chování (testy). None = náhodný.
        """
        super().__init__()
        self._tick_interval = tick_interval
        self._rng = random.Random(seed)
        self._running = False
        self._tick_task: Optional[asyncio.Task] = None  # type: ignore[type-arg]

        # Inicializace strojů — každý dostane vlastní RNG odvozený od hlavního
        self._machines: dict[str, MachineSim] = {}
        for machine_id, display_name, initial_status in _MACHINE_DEFINITIONS:
            machine_seed = self._rng.randint(0, 2**32 - 1)
            self._machines[machine_id] = MachineSim(
                machine_id=machine_id,
                display_name=display_name,
                initial_status=initial_status,
                rng=random.Random(machine_seed),
            )

        logger.info("Simulátor inicializován: %d strojů", len(self._machines))

    # -------------------------------------------------------------------------
    # MQTTClientInterface — povinné metody
    # -------------------------------------------------------------------------

    async def start(self) -> None:
        """
        Spustí simulaci — nastartuje async tick loop.

        Při startu okamžitě odešle aktuální stav všech strojů (initial broadcast),
        pak spustí pravidelný tick interval.

        Raises:
            RuntimeError: Pokud simulátor je již spuštěn.
        """
        if self._running:
            logger.warning("Simulátor je již spuštěn, start() ignorováno.")
            return

        self._running = True
        logger.info("Simulátor spuštěn (tick interval: %.1f s)", self._tick_interval)

        # Okamžitě rozešli počáteční stavy všech strojů
        self._broadcast_all_states()

        # Spusť tick loop jako asyncio task
        self._tick_task = asyncio.create_task(self._tick_loop())

    async def stop(self) -> None:
        """
        Zastaví simulaci a uvolní resources.

        Bezpečné volat i pokud simulátor nebyl spuštěn.
        """
        if not self._running:
            return

        self._running = False

        if self._tick_task is not None:
            self._tick_task.cancel()
            try:
                await self._tick_task
            except asyncio.CancelledError:
                pass  # Očekávané při cancel — není to chyba
            self._tick_task = None

        logger.info("Simulátor zastaven.")

    @property
    def is_running(self) -> bool:
        """Vrátí True pokud simulátor aktivně běží."""
        return self._running

    # -------------------------------------------------------------------------
    # Veřejné API pro ruční ovládání (reset FAULT, testování)
    # -------------------------------------------------------------------------

    def get_machine_ids(self) -> list[str]:
        """
        Vrátí seznam ID všech simulovaných strojů.

        Returns:
            Seznam machine_id stringů.
        """
        return list(self._machines.keys())

    def get_machine_display_names(self) -> dict[str, str]:
        """
        Vrátí mapping machine_id → display_name pro všechny stroje.

        Používá se při startu aplikace pro pre-registraci strojů v databázi,
        aby dashboard nebyl prázdný před prvním tickem simulátoru.

        Returns:
            Dict {machine_id: display_name}.
        """
        return {mid: m.display_name for mid, m in self._machines.items()}

    def force_machine_status(
        self,
        machine_id: str,
        new_status: MachineStatus,
        note: Optional[str] = None,
    ) -> bool:
        """
        Vynutí okamžitou změnu stavu konkrétního stroje.

        Slouží pro reset FAULT stavu operátorem přes API a pro
        manuální testování přechodů v dashboardu.

        Args:
            machine_id: ID stroje který má změnit stav.
            new_status: Cílový stav.
            note: Volitelná poznámka (zobrazí se v dashboardu).

        Returns:
            True pokud stroj existuje a stav byl změněn, False pokud
            stroj s daným ID neexistuje.
        """
        machine = self._machines.get(machine_id)
        if machine is None:
            logger.warning(
                "force_machine_status: stroj '%s' nenalezen.", machine_id
            )
            return False

        payload = machine.force_status(new_status, note=note)
        self._notify_status(payload)
        return True

    def get_all_current_payloads(self) -> list:
        """
        Vrátí aktuální payloady všech strojů (snapshot pro REST API).

        Returns:
            Seznam MQTTStatusPayload objektů — jeden za každý stroj.
        """
        return [machine.build_payload() for machine in self._machines.values()]

    # -------------------------------------------------------------------------
    # Interní tick logika
    # -------------------------------------------------------------------------

    async def _tick_loop(self) -> None:
        """
        Hlavní smyčka simulace — běží dokud je simulátor spuštěn.

        Každých tick_interval sekund zavolá tick() na všech strojích.
        Pokud stroj změní stav, výsledný payload je předán callbacku.
        """
        while self._running:
            await asyncio.sleep(self._tick_interval)
            if not self._running:
                break
            self._tick_all_machines()

    def _tick_all_machines(self) -> None:
        """
        Provede jeden tick na všech strojích.

        Stroje které změní stav vygenerují payload — ten je předán callbacku.
        """
        for machine in self._machines.values():
            payload = machine.tick()
            if payload is not None:
                self._notify_status(payload)

    def _broadcast_all_states(self) -> None:
        """
        Okamžitě odešle aktuální stav všech strojů přes callback.

        Voláno při startu simulátoru aby backend/API měl ihned data
        a dashboard se nezobrazoval prázdný.
        """
        for machine in self._machines.values():
            self._notify_status(machine.build_payload())
