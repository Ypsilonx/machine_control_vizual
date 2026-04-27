"""
Abstraktní rozhraní MQTT klienta pro MachineViz.

Definuje kontrakt který musí implementovat každý MQTT klient —
ať už simulátor (backend/simulation/) nebo reálný Mosquitto klient
(tento soubor v budoucnu rozšíříme o třídu MQTTRealClient).

Záměr: swap simulátor ↔ reálný klient = změna jediné řádky v main.py.
Žádná jiná část systému nesmí záviset na konkrétní implementaci.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
from abc import ABC, abstractmethod
from typing import Callable, Optional

from backend.core.schemas import MQTTStatusPayload

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

# Typový alias pro callback funkci volanou při příchodu nové stavové zprávy.
# Signature: přijme MQTTStatusPayload, nic nevrací.
StatusCallback = Callable[[MQTTStatusPayload], None]

# =============================================================================
# MODELS / TYPES
# =============================================================================


class MQTTClientInterface(ABC):
    """
    Abstraktní báze pro MQTT klienty.

    Každá implementace (simulátor, reálný klient) musí:
    - Implementovat start() a stop() pro lifecycle management.
    - Volat registrovaný _status_callback při příchodu každé stavové zprávy.

    Použití v main.py:
        client: MQTTClientInterface = MachineSimulator(config)
        # nebo v budoucnu:
        client: MQTTClientInterface = MQTTRealClient(config)

        client.set_status_callback(on_new_status)
        await client.start()
    """

    def __init__(self) -> None:
        # Callback je volitelný při inicializaci — musí být nastaven před start().
        self._status_callback: Optional[StatusCallback] = None

    def set_status_callback(self, callback: StatusCallback) -> None:
        """
        Zaregistruje callback volaný při každé příchozí stavové zprávě.

        Musí být zavolán před start(). Callback je volán synchronně
        v kontextu klienta — implementace by měla být rychlá (žádné I/O).

        Args:
            callback: Funkce s signaturou (payload: MQTTStatusPayload) -> None.
        """
        self._status_callback = callback
        logger.debug("Status callback zaregistrován: %s", getattr(callback, "__name__", repr(callback)))

    def _notify_status(self, payload: MQTTStatusPayload) -> None:
        """
        Interní helper — zavolá registrovaný callback s příchozím payloadem.

        Implementace volají tuto metodu místo přímého volání _status_callback,
        protože tato metoda ošetřuje případ kdy callback není nastaven.

        Args:
            payload: Validovaný stavový payload k předání dál.
        """
        if self._status_callback is None:
            # Upozornění místo chyby — systém může být ve fázi spouštění.
            logger.warning(
                "Příchozí MQTT zpráva ignorována — callback není nastaven. "
                "machine_id=%s",
                payload.machine_id,
            )
            return
        self._status_callback(payload)

    @abstractmethod
    async def start(self) -> None:
        """
        Spustí klienta — připojí se k brokeru nebo nastartuje simulaci.

        Musí být voláno po set_status_callback(). Implementace by měla
        zajistit idempotentnost (vícenásobné volání start() je bezpečné).

        Raises:
            RuntimeError: Pokud start selže a klient nemůže fungovat.
        """

    @abstractmethod
    async def stop(self) -> None:
        """
        Zastaví klienta a uvolní prostředky.

        Implementace musí zajistit čisté ukončení — žádné vlákna ani tasky
        nesmí zůstat běžet po volání stop().
        """

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """
        Vrátí True pokud klient aktivně běží a přijímá zprávy.

        Returns:
            True pokud klient běží, False pokud je zastaven nebo nebyl spuštěn.
        """
