"""
Simulace jednoho virtuálního stroje.

Každý stroj má svůj stav, program a interní logiku pro náhodné přechody.
Třída MachineSim je záměrně oddělena od simulátoru — jeden soubor = jedna odpovědnost.
Simulátor (simulator.py) řídí čas a volá tick() na každém stroji.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import random
from datetime import datetime, timezone
from typing import Optional

from backend.core.models import ALLOWED_TRANSITIONS, MachineStatus
from backend.core.schemas import MQTTStatusPayload

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

# Pravděpodobnosti přechodu stavů za jeden tick (0.0 – 1.0).
# Součet pravděpodobností pro jeden zdrojový stav musí být < 1.0
# (zbytek = stroj zůstane v aktuálním stavu).
# Hodnoty jsou kalibrovány pro tick_interval ~5 sekund.
TRANSITION_PROBABILITIES: dict[tuple[MachineStatus, MachineStatus], float] = {
    # Ze stavu RUNNING — poruchy jsou vzácné, zastávky občasné
    (MachineStatus.RUNNING, MachineStatus.FAULT):        0.010,
    (MachineStatus.RUNNING, MachineStatus.STOPPED):      0.030,
    (MachineStatus.RUNNING, MachineStatus.MAINTENANCE):  0.005,

    # Ze stavu STOPPED — operátor obvykle stroj brzy spustí
    (MachineStatus.STOPPED, MachineStatus.RUNNING):      0.150,
    (MachineStatus.STOPPED, MachineStatus.MAINTENANCE):  0.020,

    # Ze stavu MAINTENANCE — údržba trvá déle, ale stroj se vrátí
    (MachineStatus.MAINTENANCE, MachineStatus.RUNNING):  0.120,
    (MachineStatus.MAINTENANCE, MachineStatus.STOPPED):  0.030,

    # Ze stavu FAULT — žádný náhodný přechod (lepivý stav, reset přes API)

    # Ze stavu OFFLINE — stroj se znovu připojí nebo zůstane offline
    (MachineStatus.OFFLINE, MachineStatus.RUNNING):      0.200,
    (MachineStatus.OFFLINE, MachineStatus.STOPPED):      0.080,
}

# Vzorové názvy programů pro realistická data
SAMPLE_PROGRAMS: list[str] = [
    "Program_Linka1_v2.3",
    "Program_Linka1_v2.4",
    "Recetura_A_Standard",
    "Recetura_B_Export",
    "Kalibrace_v1.0",
    "Servisni_mod",
    "Test_cyklus_QA",
]

# =============================================================================
# CORE LOGIC
# =============================================================================


class MachineSim:
    """
    Simulace jednoho průmyslového stroje.

    Udržuje aktuální stav a při každém volání tick() náhodně rozhoduje
    o případném přechodu do jiného stavu podle definovaných pravděpodobností.

    Přechod do FAULT je možný ze stavu RUNNING, ale zpět z FAULT lze stroj
    dostat pouze explicitním voláním force_status() — stejně jako v reálném
    systému kde operátor musí poruchu vědomě potvrdit.
    """

    def __init__(
        self,
        machine_id: str,
        display_name: str,
        initial_status: MachineStatus = MachineStatus.STOPPED,
        rng: Optional[random.Random] = None,
    ) -> None:
        """
        Inicializuje simulovaný stroj.

        Args:
            machine_id: Unikátní identifikátor stroje (např. "linkaA-pc01").
            display_name: Čitelný název pro UI (např. "Linka A – Stanice 1").
            initial_status: Počáteční stav stroje. Výchozí je STOPPED.
            rng: Instance random.Random pro reprodukovatelné testy.
                 Pokud není zadána, použije se sdílený globální generátor.
        """
        self.machine_id = machine_id
        self.display_name = display_name
        self._status = initial_status
        self._program_name: Optional[str] = None
        self._note: Optional[str] = None
        self._state_since: datetime = datetime.now(timezone.utc)
        self._rng: random.Random = rng or random.Random()

        # Přiřaď program pokud stroj startuje jako RUNNING
        if initial_status == MachineStatus.RUNNING:
            self._program_name = self._rng.choice(SAMPLE_PROGRAMS)

    # -------------------------------------------------------------------------
    # Veřejné vlastnosti (read-only snapshot)
    # -------------------------------------------------------------------------

    @property
    def status(self) -> MachineStatus:
        """Aktuální stav stroje."""
        return self._status

    @property
    def machine_id_str(self) -> str:
        """ID stroje jako string (aliased pro čitelnost)."""
        return self.machine_id

    def build_payload(self) -> MQTTStatusPayload:
        """
        Vytvoří MQTTStatusPayload z aktuálního stavu stroje.

        Payload má stejnou strukturu jako zpráva od reálného agenta —
        tím je zaručena kompatibilita simulátoru s celým systémem.

        Returns:
            Validovaný MQTTStatusPayload připravený k odeslání callbackem.
        """
        return MQTTStatusPayload(
            machine_id=self.machine_id,
            status=self._status,
            program_name=self._program_name,
            note=self._note,
            state_since=self._state_since,
            timestamp=datetime.now(timezone.utc),
        )

    # -------------------------------------------------------------------------
    # Simulační logika
    # -------------------------------------------------------------------------

    def tick(self) -> Optional[MQTTStatusPayload]:
        """
        Provede jeden simulační krok — rozhodne zda dojde ke změně stavu.

        Prochází možné přechody ze současného stavu a náhodně vybere
        zda k přechodu dojde. Pokud ano, aktualizuje stav a vrátí payload.
        Pokud ne, vrátí None (žádná změna = žádná zpráva).

        Returns:
            MQTTStatusPayload pokud došlo ke změně stavu, jinak None.
        """
        allowed = ALLOWED_TRANSITIONS.get(self._status, set())
        if not allowed:
            # FAULT a prázdné množiny — žádný náhodný přechod
            return None

        for target_status in allowed:
            probability = TRANSITION_PROBABILITIES.get(
                (self._status, target_status), 0.0
            )
            if probability > 0.0 and self._rng.random() < probability:
                return self._apply_transition(target_status)

        return None

    def force_status(
        self,
        new_status: MachineStatus,
        note: Optional[str] = None,
    ) -> MQTTStatusPayload:
        """
        Vynutí přímý přechod do zadaného stavu bez ohledu na pravděpodobnosti.

        Slouží pro:
        - Reset FAULT stavu operátorem přes API
        - Ruční testování přechodů v dashboardu
        - Inicializaci strojů při startu simulátoru

        Ignoruje ALLOWED_TRANSITIONS — záměrně, aby šlo resetovat i FAULT.

        Args:
            new_status: Cílový stav.
            note: Volitelná poznámka (např. "Ručně resetováno operátorem").

        Returns:
            MQTTStatusPayload s novým stavem.
        """
        logger.info(
            "Vynucená změna stavu stroje '%s': %s → %s",
            self.machine_id,
            self._status.value,
            new_status.value,
        )
        return self._apply_transition(new_status, note=note)

    # -------------------------------------------------------------------------
    # Interní helpers
    # -------------------------------------------------------------------------

    def _apply_transition(
        self,
        new_status: MachineStatus,
        note: Optional[str] = None,
    ) -> MQTTStatusPayload:
        """
        Provede přechod do nového stavu a vrátí payload.

        Args:
            new_status: Cílový stav.
            note: Volitelná poznámka k přechodu.

        Returns:
            MQTTStatusPayload reflektující nový stav.
        """
        logger.debug(
            "Stroj '%s': %s → %s",
            self.machine_id,
            self._status.value,
            new_status.value,
        )
        self._status = new_status
        self._state_since = datetime.now(timezone.utc)
        self._note = note

        # Aktualizuj program name podle nového stavu
        if new_status == MachineStatus.RUNNING:
            self._program_name = self._rng.choice(SAMPLE_PROGRAMS)
        elif new_status in (MachineStatus.OFFLINE, MachineStatus.FAULT):
            # Program zůstane viditelný při FAULT (pomůže s diagnostikou)
            # Při OFFLINE program smažeme — stroj nekomunikuje
            if new_status == MachineStatus.OFFLINE:
                self._program_name = None

        return self.build_payload()
