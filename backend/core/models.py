"""
Doménové modely a typy pro MachineViz — testovací stanice sedadlových systémů.

Dvouúrovňový stavový model:
  - StationStatus  — stav celé stanice (komunikace a dostupnost hardware).
  - ChannelStatus  — stav jednoho durability testu na stanici.

Tento modul nemá žádné závislosti na ostatních částech backendu —
je bází celého systému.
"""

# =============================================================================
# IMPORTS
# =============================================================================

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

# Počet sekund bez heartbeatu po kterém je stanice považována za OFFLINE.
# Watchdog v backend/api/websocket.py tuto hodnotu používá ke kontrole.
OFFLINE_TIMEOUT_SECONDS: int = 90

# =============================================================================
# MODELS / TYPES
# =============================================================================


class StationStatus(str, Enum):
    """
    Stav celé testovací stanice — komunikace a dostupnost hardware.

    Dědí z str aby bylo možné přímo serializovat do JSON (FastAPI/Pydantic).
    Nezávislý na stavu probíhajících testů — popisuje jen dostupnost stanice.
    """

    ONLINE = "ONLINE"            # Zelená  — stanice komunikuje, testy mohou běžet
    OFFLINE = "OFFLINE"          # Tmavá   — stanice nekomunikuje (watchdog timeout)
    MAINTENANCE = "MAINTENANCE"  # Žlutá   — celá stanice je mimo provoz (plánovaně)


class ChannelStatus(str, Enum):
    """
    Stav jednoho testovacího kanálu (slotu) na stanici.

    Každá stanice může mít 1–N kanálů, každý spouští nezávislý durability test.
    Dědí z str aby bylo možné přímo serializovat do JSON.
    """

    RUNNING = "RUNNING"      # Zelená  — test probíhá, cykly přibývají
    STOPPED = "STOPPED"      # Šedá    — test pozastaven nebo čeká na spuštění
    FAULT = "FAULT"          # Červená — chyba testu, vyžaduje fyzický zásah na stanici
    COMPLETED = "COMPLETED"  # Modrá   — test úspěšně dokončen (dosažen cycle_target)


# Přechody stavů stanice.
# MAINTENANCE se nastavuje ručně (fyzický zásah), proto nemá odchozí přechod
# přes tuto mapu — je součástí payload od agenta.
STATION_TRANSITIONS: dict[StationStatus, set[StationStatus]] = {
    StationStatus.ONLINE: {StationStatus.OFFLINE},
    StationStatus.OFFLINE: {StationStatus.ONLINE},
    StationStatus.MAINTENANCE: {StationStatus.ONLINE, StationStatus.OFFLINE},
}

# Přechody stavů testovacího kanálu.
# FAULT je záměrně prázdný — výstup z poruchy probíhá fyzicky na stanici,
# ne vzdáleně přes dashboard. Tím je zaručeno vědomé potvrzení technika.
CHANNEL_TRANSITIONS: dict[ChannelStatus, set[ChannelStatus]] = {
    ChannelStatus.RUNNING: {
        ChannelStatus.STOPPED,
        ChannelStatus.FAULT,
        ChannelStatus.COMPLETED,
    },
    ChannelStatus.STOPPED: {ChannelStatus.RUNNING},
    ChannelStatus.FAULT: set(),
    ChannelStatus.COMPLETED: {ChannelStatus.RUNNING, ChannelStatus.STOPPED},
}


class TestChannel(BaseModel):
    """
    Aktuální stav jednoho testovacího kanálu (slotu) na stanici.

    Každý kanál sleduje jeden nezávislý durability test sedadlového systému.
    Data jsou aktualizována při každé zprávě ze stanice.
    """

    channel_id: str = Field(
        description="Identifikátor kanálu na stanici (např. 'slot-1').",
        examples=["slot-1", "slot-2"],
    )
    status: ChannelStatus = Field(
        description="Aktuální stav testu na tomto kanálu.",
    )
    dut_name: Optional[str] = Field(
        default=None,
        description="Název testovaného systému (DUT — Device Under Test).",
        examples=["Seat System A4-Pro", "Lumbar Support B2"],
    )
    project_number: Optional[str] = Field(
        default=None,
        description="Číslo zakázky nebo projektu ke kterému test patří.",
        examples=["PRJ-2026-047", "PRJ-2025-112"],
    )
    cycle_count: int = Field(
        default=0,
        description="Aktuální počet provedených testovacích cyklů.",
        ge=0,
    )
    cycle_target: Optional[int] = Field(
        default=None,
        description="Cílový počet cyklů pro dokončení testu.",
        ge=1,
    )
    progress_pct: Optional[float] = Field(
        default=None,
        description="Procento dokončení testu (0–100). Vypočteno z cycle_count / cycle_target.",
        ge=0.0,
        le=100.0,
    )
    eta_seconds: Optional[int] = Field(
        default=None,
        description="Odhadovaný čas do dokončení testu v sekundách. None pokud nelze odhadnout.",
        ge=0,
    )


class Machine(BaseModel):
    """
    Statická identita testovací stanice — nemění se za běhu.

    Vytvoří se při první registraci stanice (první zpráva ze simulátoru / agenta).
    Odpovídá záznamu v tabulce `machines` v databázi.
    """

    id: str = Field(
        description="Unikátní identifikátor stanice, např. 'zkusobna-st01'.",
        examples=["zkusobna-st01", "zkusobna-st02"],
    )
    display_name: str = Field(
        description="Čitelný název zobrazený v dashboardu.",
        examples=["Zkušebna – Stanice 1", "Zkušebna – Stanice 2"],
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Čas první registrace stanice v systému (UTC).",
    )


class MachineCurrentState(BaseModel):
    """
    Aktuální stav testovací stanice — komunikace a dostupnost.

    Odpovídá záznamu v tabulce `machine_current` v databázi.
    Slouží jako rychlý snapshot pro dashboard bez nutnosti číst historii.
    Stav jednotlivých testů je v tabulce `test_channels`.
    """

    machine_id: str = Field(
        description="Vazba na Machine.id.",
    )
    status: StationStatus = Field(
        description="Aktuální stav stanice (komunikace a dostupnost).",
    )
    note: Optional[str] = Field(
        default=None,
        description="Volitelná poznámka k aktuálnímu stavu stanice.",
        max_length=500,
    )
    state_since: datetime = Field(
        description="Čas od kdy je stanice v aktuálním stavu (UTC).",
    )
    last_seen: datetime = Field(
        description=(
            "Čas posledního heartbeatu nebo stavové zprávy (UTC). "
            "Pokud je starší než OFFLINE_TIMEOUT_SECONDS, stanice je OFFLINE."
        ),
    )

    def seconds_in_current_state(self) -> float:
        """
        Vrátí počet sekund od posledního přechodu do aktuálního stavu.

        Returns:
            Počet sekund jako float (vždy >= 0).
        """
        delta = datetime.now(timezone.utc) - self.state_since
        return max(0.0, delta.total_seconds())

    def is_communication_lost(self) -> bool:
        """
        Vrátí True pokud uplynulo více než OFFLINE_TIMEOUT_SECONDS od posledního heartbeatu.

        Tuto metodu využívá watchdog při pravidelné kontrole stanic.

        Returns:
            True pokud stanice pravděpodobně přestala komunikovat.
        """
        delta = datetime.now(timezone.utc) - self.last_seen
        return delta.total_seconds() > OFFLINE_TIMEOUT_SECONDS
