"""
Doménové modely a typy pro MachineViz.

Obsahuje enum stavů strojů a datové třídy reprezentující stroj
a jeho aktuální stav. Tento modul nemá žádné závislosti na ostatních
částech backendu — je bází celého systému.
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

# Počet sekund bez heartbeatu po kterém je stroj považován za OFFLINE.
# Watchdog v backend/api/websocket.py tuto hodnotu používá ke kontrole.
OFFLINE_TIMEOUT_SECONDS: int = 90

# =============================================================================
# MODELS / TYPES
# =============================================================================


class MachineStatus(str, Enum):
    """
    Výčet všech možných stavů stroje.

    Dědí z str aby bylo možné přímo serializovat do JSON (FastAPI/Pydantic).
    Každá hodnota odpovídá barvě LED indikátoru v dashboardu.
    """

    RUNNING = "RUNNING"           # Zelená  — program běží, stroj vyrábí
    STOPPED = "STOPPED"           # Šedá    — program zastaven (plánovaně)
    FAULT = "FAULT"               # Červená — porucha, vyžaduje zásah operátora
    MAINTENANCE = "MAINTENANCE"   # Žlutá   — plánovaná údržba
    OFFLINE = "OFFLINE"           # Tmavá   — stanice nedostupná / agent neběží


# Přechody stavů povolené systémem.
# Klíč = aktuální stav, hodnota = množina stavů do kterých lze přejít.
# FAULT je záměrně "lepivý" — nemá povolený žádný odchozí přechod přes tuto mapu.
# Reset FAULT stavu se provede explicitním voláním reset_fault() v API.
ALLOWED_TRANSITIONS: dict[MachineStatus, set[MachineStatus]] = {
    MachineStatus.RUNNING: {
        MachineStatus.FAULT,
        MachineStatus.STOPPED,
        MachineStatus.MAINTENANCE,
        MachineStatus.OFFLINE,
    },
    MachineStatus.STOPPED: {
        MachineStatus.RUNNING,
        MachineStatus.MAINTENANCE,
        MachineStatus.OFFLINE,
    },
    MachineStatus.MAINTENANCE: {
        MachineStatus.RUNNING,
        MachineStatus.STOPPED,
        MachineStatus.OFFLINE,
    },
    MachineStatus.FAULT: set(),
    # Záměrně prázdné — FAULT lze opustit pouze přes reset_fault() endpoint.
    # Tím zajistíme že porucha není přepsána bez vědomí operátora.
    MachineStatus.OFFLINE: {
        MachineStatus.RUNNING,
        MachineStatus.STOPPED,
    },
}


class Machine(BaseModel):
    """
    Statická identita stroje — nemění se za běhu.

    Vytvoří se při první registraci stroje (první zpráva ze simulátoru / agenta).
    Odpovídá záznamu v tabulce `machines` v databázi.
    """

    id: str = Field(
        description="Unikátní identifikátor stroje, např. 'linkaA-pc01'.",
        examples=["linkaA-pc01", "hala3-pc07"],
    )
    display_name: str = Field(
        description="Čitelný název zobrazený v dashboardu.",
        examples=["Linka A – Stanice 1", "Hala 3 – Stanice 7"],
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Čas první registrace stroje v systému (UTC).",
    )


class MachineCurrentState(BaseModel):
    """
    Aktuální dynamický stav stroje — mění se při každé změně stavu nebo heartbeatu.

    Odpovídá záznamu v tabulce `machine_current` v databázi.
    Slouží jako rychlý snapshot pro dashboard bez nutnosti číst historii.
    """

    machine_id: str = Field(
        description="Vazba na Machine.id.",
    )
    status: MachineStatus = Field(
        description="Aktuální stav stroje.",
    )
    program_name: Optional[str] = Field(
        default=None,
        description="Název běžícího programu nebo receptury, pokud je znám.",
        examples=["Program_Linka1_v2.3", "Recetura_A"],
    )
    note: Optional[str] = Field(
        default=None,
        description="Volitelná poznámka k aktuálnímu stavu (např. 'Čeká na náhradní díl').",
        max_length=500,
    )
    state_since: datetime = Field(
        description="Čas od kdy je stroj v aktuálním stavu (UTC). Slouží pro výpočet doby v stavu.",
    )
    last_seen: datetime = Field(
        description="Čas posledního heartbeatu nebo stavové zprávy (UTC). Pokud je starší než OFFLINE_TIMEOUT_SECONDS, stroj je OFFLINE.",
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

        Tuto metodu využívá watchdog při pravidelné kontrole strojů.

        Returns:
            True pokud stroj pravděpodobně přestal komunikovat.
        """
        delta = datetime.now(timezone.utc) - self.last_seen
        return delta.total_seconds() > OFFLINE_TIMEOUT_SECONDS
