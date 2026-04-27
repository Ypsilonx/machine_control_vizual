"""
Simulace testovací stanice a jejích testovacích kanálů.

Dvouúrovňová simulace:
  - MachineSim  — stanice jako celek (komunikace, ONLINE/OFFLINE/MAINTENANCE).
  - ChannelSim  — jeden testovací kanál (durability test sedadlového systému).

Každá stanice má 1–3 nezávislé kanály, každý sleduje vlastní test.
Třída je záměrně oddělena od simulátoru — jeden soubor = jedna odpovědnost.
Simulátor (simulator.py) řídí čas a volá tick() na každé stanici.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import random
from datetime import datetime, timezone
from typing import Optional

from backend.core.models import (
    CHANNEL_TRANSITIONS,
    STATION_TRANSITIONS,
    ChannelStatus,
    StationStatus,
    TestChannel,
)
from backend.core.schemas import MQTTStatusPayload

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

# Pravděpodobnosti přechodů stavu STANICE za jeden tick.
# Hodnoty kalibrované pro tick_interval ~5 sekund.
STATION_TRANSITION_PROBS: dict[tuple[StationStatus, StationStatus], float] = {
    # ONLINE → OFFLINE: síť výpadne vzácně
    (StationStatus.ONLINE, StationStatus.OFFLINE): 0.003,
    # OFFLINE → ONLINE: stanice se brzy reconnektuje
    (StationStatus.OFFLINE, StationStatus.ONLINE): 0.250,
    # MAINTENANCE přechody jsou pouze ruční (via agent) — žádná auto-pravděpodobnost
}

# Pravděpodobnosti přechodů stavu KANÁLU za jeden tick.
CHANNEL_TRANSITION_PROBS: dict[tuple[ChannelStatus, ChannelStatus], float] = {
    # Ze stavu RUNNING
    (ChannelStatus.RUNNING, ChannelStatus.FAULT):      0.008,  # porucha testu (vzácná)
    (ChannelStatus.RUNNING, ChannelStatus.STOPPED):    0.020,  # přerušení testu
    (ChannelStatus.RUNNING, ChannelStatus.COMPLETED):  0.005,  # dokončení (závisí na cycle_target)

    # Ze stavu STOPPED
    (ChannelStatus.STOPPED, ChannelStatus.RUNNING):    0.120,  # technik spustí test

    # Ze stavu COMPLETED
    (ChannelStatus.COMPLETED, ChannelStatus.RUNNING):  0.060,  # nový test na stejném kanálu
    (ChannelStatus.COMPLETED, ChannelStatus.STOPPED):  0.020,

    # FAULT: žádný náhodný přechod — výstup jen fyzicky na stanici
}

# Cyklická přidávání za tick při stavu RUNNING (simulace průběhu testu).
# Realistická hodnota závisí na rychlosti testovacího rigu — zde jen demo.
CYCLES_PER_TICK_MIN: int = 2
CYCLES_PER_TICK_MAX: int = 12

# Vzorové DUT (Device Under Test) — sedadlové systémy
SAMPLE_DUTS: list[str] = [
    "Seat System A4-Pro",
    "Seat System A4-Comfort",
    "Lumbar Support B2",
    "Headrest Module C1",
    "Recliner Mechanism D3",
    "Side Bolster F7",
    "Folding Backrest G2",
]

# Vzorová čísla projektů
SAMPLE_PROJECTS: list[str] = [
    "PRJ-2026-047",
    "PRJ-2026-031",
    "PRJ-2025-112",
    "PRJ-2026-058",
    "PRJ-2025-099",
    "PRJ-2026-012",
]

# Možné cílové počty cyklů (durability test targets)
SAMPLE_CYCLE_TARGETS: list[int] = [1_000, 2_000, 5_000, 10_000, 20_000]

# =============================================================================
# CORE LOGIC — Testovací kanál
# =============================================================================


class ChannelSim:
    """
    Simulace jednoho testovacího kanálu (slotu) na stanici.

    Každý kanál sleduje nezávislý durability test sedadlového systému.
    Přechody stavů jsou náhodné (RUNNING → FAULT, STOPPED, COMPLETED).
    FAULT je záměrně „lepivý" — výstup probíhá fyzicky na stanici.
    """

    def __init__(
        self,
        channel_id: str,
        initial_status: ChannelStatus,
        rng: random.Random,
    ) -> None:
        """
        Inicializuje simulovaný testovací kanál.

        Args:
            channel_id: Identifikátor kanálu (např. 'slot-1').
            initial_status: Počáteční stav testu.
            rng: Instance generátoru náhodných čísel.
        """
        self.channel_id = channel_id
        self._status = initial_status
        self._rng = rng

        # Přiřaď testovací parametry pro „aktivní" kanály
        if initial_status != ChannelStatus.STOPPED:
            self._dut_name: Optional[str] = rng.choice(SAMPLE_DUTS)
            self._project_number: Optional[str] = rng.choice(SAMPLE_PROJECTS)
            self._cycle_target: Optional[int] = rng.choice(SAMPLE_CYCLE_TARGETS)
            # Náhodný startovní pokrok (0–40 % z cíle)
            self._cycle_count: int = rng.randint(0, self._cycle_target // 3)
        else:
            self._dut_name = None
            self._project_number = None
            self._cycle_target = None
            self._cycle_count = 0

    @property
    def status(self) -> ChannelStatus:
        """Aktuální stav kanálu."""
        return self._status

    def tick(self) -> bool:
        """
        Provede jeden simulační krok kanálu.

        Při stavu RUNNING inkrementuje cykly a případně přejde do COMPLETED
        pokud je dosažen cycle_target. Jinak zkouší náhodný přechod.

        Returns:
            True pokud došlo k jakékoli změně (stav nebo počet cyklů).
        """
        if self._status == ChannelStatus.RUNNING:
            # Inkrementuj cykly
            increment = self._rng.randint(CYCLES_PER_TICK_MIN, CYCLES_PER_TICK_MAX)
            self._cycle_count += increment

            # Automaticky přejdi do COMPLETED při dosažení cíle
            if self._cycle_target and self._cycle_count >= self._cycle_target:
                self._cycle_count = self._cycle_target
                self._status = ChannelStatus.COMPLETED
                logger.debug("Kanál '%s' dokončil test (target=%d).", self.channel_id, self._cycle_target)
                return True

            # Zkus náhodný přechod (FAULT, STOPPED)
            if self._try_transition():
                return True

            # Cykly se změnily — reportujeme i bez změny stavu
            return True

        elif self._status in (ChannelStatus.STOPPED, ChannelStatus.COMPLETED):
            return self._try_transition()

        # FAULT: žádná auto-změna
        return False

    def force_status(
        self,
        new_status: ChannelStatus,
        dut_name: Optional[str] = None,
        project_number: Optional[str] = None,
        cycle_target: Optional[int] = None,
    ) -> None:
        """
        Vynutí přímý přechod kanálu do zadaného stavu.

        Použití: reset FAULT kanálu při startu nového testu.

        Args:
            new_status: Cílový stav kanálu.
            dut_name: Nový název DUT (volitelné, přiřadí se náhodně pokud None a status=RUNNING).
            project_number: Číslo projektu (volitelné).
            cycle_target: Cílový počet cyklů (volitelné).
        """
        self._status = new_status
        if new_status == ChannelStatus.RUNNING:
            self._dut_name = dut_name or self._rng.choice(SAMPLE_DUTS)
            self._project_number = project_number or self._rng.choice(SAMPLE_PROJECTS)
            self._cycle_target = cycle_target or self._rng.choice(SAMPLE_CYCLE_TARGETS)
            self._cycle_count = 0
        elif new_status == ChannelStatus.STOPPED:
            self._cycle_count = 0

    def build_channel(self) -> TestChannel:
        """
        Vytvoří TestChannel z aktuálního stavu kanálu.

        Returns:
            Validovaný TestChannel objekt připravený k zařazení do MQTTStatusPayload.
        """
        progress: Optional[float] = None
        eta: Optional[int] = None

        if self._cycle_target and self._cycle_target > 0:
            progress = round(min(100.0, (self._cycle_count / self._cycle_target) * 100), 1)

            if self._status == ChannelStatus.RUNNING:
                remaining = self._cycle_target - self._cycle_count
                if remaining > 0:
                    # Odhad: průměrná rychlost (cykly/tick * ticky/sekunda)
                    avg_rate = (CYCLES_PER_TICK_MIN + CYCLES_PER_TICK_MAX) / 2  # cykly/tick
                    ticks_per_sec = 1.0 / 5.0  # předpokládáme 5s tick
                    eta = int(remaining / (avg_rate * ticks_per_sec))

        return TestChannel(
            channel_id=self.channel_id,
            status=self._status,
            dut_name=self._dut_name,
            project_number=self._project_number,
            cycle_count=self._cycle_count,
            cycle_target=self._cycle_target,
            progress_pct=progress,
            eta_seconds=eta,
        )

    def _try_transition(self) -> bool:
        """
        Zkusí náhodný přechod do jiného stavu.

        Returns:
            True pokud ke změně stavu došlo.
        """
        allowed = CHANNEL_TRANSITIONS.get(self._status, set())
        for target in allowed:
            prob = CHANNEL_TRANSITION_PROBS.get((self._status, target), 0.0)
            if prob > 0.0 and self._rng.random() < prob:
                logger.debug(
                    "Kanál '%s': %s → %s", self.channel_id, self._status.value, target.value
                )
                self._status = target
                if target == ChannelStatus.RUNNING:
                    self._dut_name = self._rng.choice(SAMPLE_DUTS)
                    self._project_number = self._rng.choice(SAMPLE_PROJECTS)
                    self._cycle_target = self._rng.choice(SAMPLE_CYCLE_TARGETS)
                    self._cycle_count = 0
                elif target == ChannelStatus.STOPPED:
                    self._cycle_count = 0
                return True
        return False


# =============================================================================
# CORE LOGIC — Testovací stanice
# =============================================================================


class MachineSim:
    """
    Simulace jedné testovací stanice.

    Spravuje stav stanice jako celku (ONLINE/OFFLINE/MAINTENANCE) a
    kolekci testovacích kanálů (ChannelSim). Každý tick aktualizuje
    stav stanice i kanálů a vrátí payload pokud se cokoliv změnilo.

    OFFLINE: stanice nekomunikuje, kanály se neaktualizují.
    MAINTENANCE: stanice komunikuje, ale kanály neběží.
    """

    def __init__(
        self,
        machine_id: str,
        display_name: str,
        num_channels: int = 2,
        initial_status: StationStatus = StationStatus.ONLINE,
        rng: Optional[random.Random] = None,
    ) -> None:
        """
        Inicializuje simulovanou testovací stanici.

        Args:
            machine_id: Unikátní identifikátor stanice (např. 'zkusobna-st01').
            display_name: Čitelný název pro UI.
            num_channels: Počet testovacích kanálů (1–3). Výchozí je 2.
            initial_status: Počáteční stav stanice. Výchozí je ONLINE.
            rng: Instance random.Random pro reprodukovatelné testy.
        """
        self.machine_id = machine_id
        self.display_name = display_name
        self._status = initial_status
        self._note: Optional[str] = None
        self._state_since: datetime = datetime.now(timezone.utc)
        self._rng: random.Random = rng or random.Random()

        # Inicializace kanálů — každý dostane vlastní RNG odvozený od hlavního
        initial_channel_statuses = [
            ChannelStatus.RUNNING, ChannelStatus.RUNNING, ChannelStatus.STOPPED,
            ChannelStatus.FAULT, ChannelStatus.COMPLETED,
        ]
        self._channels: list[ChannelSim] = []
        for i in range(max(0, num_channels)):
            ch_status = self._rng.choice(initial_channel_statuses)
            ch_rng = random.Random(self._rng.randint(0, 2**32 - 1))
            self._channels.append(ChannelSim(
                channel_id=f"slot-{i + 1}",
                initial_status=ch_status,
                rng=ch_rng,
            ))

    # -------------------------------------------------------------------------
    # Veřejné vlastnosti (read-only snapshot)
    # -------------------------------------------------------------------------

    @property
    def status(self) -> StationStatus:
        """Aktuální stav stanice."""
        return self._status

    def build_payload(self) -> MQTTStatusPayload:
        """
        Vytvoří MQTTStatusPayload z aktuálního stavu stanice a všech kanálů.

        Payload má stejnou strukturu jako zpráva od reálného agenta —
        tím je zaručena kompatibilita simulátoru s celým systémem.

        Returns:
            Validovaný MQTTStatusPayload připravený k odeslání callbackem.
        """
        return MQTTStatusPayload(
            machine_id=self.machine_id,
            station_status=self._status,
            note=self._note,
            state_since=self._state_since,
            timestamp=datetime.now(timezone.utc),
            channels=[ch.build_channel() for ch in self._channels],
        )

    # -------------------------------------------------------------------------
    # Simulační logika
    # -------------------------------------------------------------------------

    def tick(self) -> Optional[MQTTStatusPayload]:
        """
        Provede jeden simulační krok stanice a jejích kanálů.

        Logika:
        1. Zkusí přechod stavu stanice (ONLINE ↔ OFFLINE).
        2. Pokud je stanice ONLINE, tickne všechny kanály.
        3. Vrátí payload pokud se cokoliv změnilo.

        Returns:
            MQTTStatusPayload pokud došlo ke změně, jinak None.
        """
        station_changed = self._try_station_transition()

        channels_changed = False
        if self._status == StationStatus.ONLINE:
            for ch in self._channels:
                if ch.tick():
                    channels_changed = True

        if station_changed or channels_changed:
            return self.build_payload()
        return None

    def force_status(
        self,
        new_status: StationStatus,
        note: Optional[str] = None,
    ) -> MQTTStatusPayload:
        """
        Vynutí přímý přechod stanice do zadaného stavu.

        Použití: manuální testování přechodů nebo nastavení MAINTENANCE.
        Ignoruje STATION_TRANSITIONS — záměrně, pro maximální flexibilitu.

        Args:
            new_status: Cílový stav stanice.
            note: Volitelná poznámka (zobrazí se v dashboardu).

        Returns:
            MQTTStatusPayload s novým stavem.
        """
        logger.info(
            "Vynucená změna stavu stanice '%s': %s → %s",
            self.machine_id, self._status.value, new_status.value,
        )
        self._status = new_status
        self._state_since = datetime.now(timezone.utc)
        self._note = note
        return self.build_payload()

    # -------------------------------------------------------------------------
    # Interní helpers
    # -------------------------------------------------------------------------

    def _try_station_transition(self) -> bool:
        """
        Zkusí náhodný přechod stavu stanice.

        Returns:
            True pokud ke změně stavu stanice došlo.
        """
        allowed = STATION_TRANSITIONS.get(self._status, set())
        for target in allowed:
            prob = STATION_TRANSITION_PROBS.get((self._status, target), 0.0)
            if prob > 0.0 and self._rng.random() < prob:
                logger.debug(
                    "Stanice '%s': %s → %s", self.machine_id, self._status.value, target.value
                )
                self._status = target
                self._state_since = datetime.now(timezone.utc)
                self._note = None
                return True
        return False
