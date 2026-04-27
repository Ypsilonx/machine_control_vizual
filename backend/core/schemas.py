"""
Schémata pro komunikační rozhraní MachineViz.

Definuje přesný formát zpráv mezi agentem/simulátorem a serverem.
Toto schéma je KONTRAKT — simulátor i reálný MQTT agent musí posílat
data přesně v tomto formátu. Jakákoli změna zde ovlivňuje obě strany.

Odděleno od models.py záměrně: models.py popisuje doménu (co věci jsou),
schemas.py popisuje komunikaci (jak data cestují po síti).
"""

# =============================================================================
# IMPORTS
# =============================================================================

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from backend.core.models import MachineStatus

# =============================================================================
# MODELS / TYPES
# =============================================================================


class MQTTStatusPayload(BaseModel):
    """
    Schéma zprávy publikované agentem nebo simulátorem na MQTT topic.

    Topic: machines/{machine_id}/status

    Příklad JSON:
        {
            "machine_id": "linkaA-pc01",
            "status": "RUNNING",
            "program_name": "Program_v2.3",
            "note": null,
            "state_since": "2026-04-27T06:00:00Z",
            "timestamp": "2026-04-27T08:23:11Z"
        }
    """

    machine_id: str = Field(
        description="Unikátní ID stroje. Musí odpovídat záznamu v tabulce machines.",
        examples=["linkaA-pc01"],
    )
    status: MachineStatus = Field(
        description="Aktuální stav stroje.",
    )
    program_name: Optional[str] = Field(
        default=None,
        description="Název běžícího programu. None pokud není znám nebo stroj neběží.",
    )
    note: Optional[str] = Field(
        default=None,
        description="Volitelná poznámka k aktuálnímu stavu.",
        max_length=500,
    )
    state_since: datetime = Field(
        description="Čas od kdy je stroj v tomto stavu (UTC ISO 8601).",
    )
    timestamp: datetime = Field(
        description="Čas odeslání zprávy agentem (UTC ISO 8601). Slouží také jako heartbeat.",
    )


class MQTTHeartbeatPayload(BaseModel):
    """
    Schéma heartbeat zprávy publikované agentem.

    Topic: machines/{machine_id}/heartbeat

    Server očekává tuto zprávu každých ~30 sekund.
    Pokud nepřijde déle než OFFLINE_TIMEOUT_SECONDS, stroj přejde do OFFLINE.

    Příklad JSON:
        {
            "machine_id": "linkaA-pc01",
            "timestamp": "2026-04-27T08:23:11Z",
            "agent_uptime_secs": 3721
        }
    """

    machine_id: str = Field(
        description="Unikátní ID stroje.",
    )
    timestamp: datetime = Field(
        description="Čas odeslání heartbeatu (UTC ISO 8601).",
    )
    agent_uptime_secs: Optional[int] = Field(
        default=None,
        description="Jak dlouho agent běží v sekundách. Volitelné diagnostické pole.",
        ge=0,
    )


# =============================================================================
# HELPERS / UTILITIES
# =============================================================================


def validate_mqtt_payload(raw: dict) -> MQTTStatusPayload:
    """
    Validuje a parsuje surový dict ze MQTT zprávy do typovaného schématu.

    Používá se na vstupu simulátoru i reálného MQTT klienta — centrální
    místo validace zabraňuje průniku nevalidních dat do systému.

    Args:
        raw: Surový Python dict z JSON deserializace MQTT zprávy.

    Returns:
        Validovaný objekt MQTTStatusPayload.

    Raises:
        pydantic.ValidationError: Pokud payload nesplňuje schéma.
            Volající musí tuto výjimku zachytit a zalogovat.
    """
    return MQTTStatusPayload.model_validate(raw)
