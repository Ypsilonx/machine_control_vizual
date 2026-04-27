"""
Unit testy pro backend/mqtt/interface.py.

Ověřují že MQTTClientInterface je správně abstraktní, callback mechanismus
funguje a chybové stavy jsou ošetřeny.
"""

# =============================================================================
# IMPORTS
# =============================================================================

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from backend.core.models import StationStatus
from backend.core.schemas import MQTTStatusPayload
from backend.mqtt.interface import MQTTClientInterface

# =============================================================================
# HELPERS — minimální konkrétní implementace pro testování
# =============================================================================

NOW = datetime(2026, 4, 27, 10, 0, 0, tzinfo=timezone.utc)


class _ConcreteClient(MQTTClientInterface):
    """Minimální implementace rozhraní pro účely testů."""

    def __init__(self) -> None:
        super().__init__()
        self._running = False

    async def start(self) -> None:
        self._running = True

    async def stop(self) -> None:
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running


def make_payload(machine_id: str = "test-01") -> MQTTStatusPayload:
    """Vytvoří validní MQTTStatusPayload pro testovací účely."""
    return MQTTStatusPayload(
        machine_id=machine_id,
        station_status=StationStatus.ONLINE,
        state_since=NOW,
        timestamp=NOW,
    )


# =============================================================================
# TESTY — abstraktnost rozhraní
# =============================================================================


def test_cannot_instantiate_interface_directly():
    """MQTTClientInterface je abstraktní — přímá instanciace musí selhat."""
    with pytest.raises(TypeError):
        MQTTClientInterface()  # type: ignore[abstract]


def test_concrete_implementation_can_be_instantiated():
    """Kompletní implementace rozhraní musí jít instanciovat."""
    client = _ConcreteClient()
    assert client is not None


def test_partial_implementation_cannot_be_instantiated():
    """Třída implementující jen část abstraktních metod musí selhat."""

    class _PartialClient(MQTTClientInterface):
        async def start(self) -> None:
            pass
        # stop() a is_running chybí záměrně

    with pytest.raises(TypeError):
        _PartialClient()  # type: ignore[abstract]


# =============================================================================
# TESTY — callback mechanismus
# =============================================================================


def test_status_callback_is_called_on_notify():
    """_notify_status musí zavolat registrovaný callback s payloadem."""
    client = _ConcreteClient()
    mock_callback = MagicMock()

    client.set_status_callback(mock_callback)
    payload = make_payload()
    client._notify_status(payload)

    mock_callback.assert_called_once_with(payload)


def test_notify_without_callback_does_not_raise():
    """
    _notify_status bez nastaveného callbacku nesmí vyhodit výjimku.
    Systém může být ve fázi spouštění — tiché ignorování je správné chování.
    """
    client = _ConcreteClient()
    payload = make_payload()

    # Nesmí vyhodit žádnou výjimku
    client._notify_status(payload)


def test_callback_receives_correct_payload():
    """Callback musí obdržet přesně ten payload který byl předán _notify_status."""
    client = _ConcreteClient()
    received: list[MQTTStatusPayload] = []

    client.set_status_callback(lambda p: received.append(p))
    payload = make_payload(machine_id="linkaA-pc01")
    client._notify_status(payload)

    assert len(received) == 1
    assert received[0].machine_id == "linkaA-pc01"
    assert received[0].station_status == StationStatus.ONLINE


def test_callback_can_be_replaced():
    """Callback lze přepsat novým voláním set_status_callback."""
    client = _ConcreteClient()
    first_callback = MagicMock()
    second_callback = MagicMock()

    client.set_status_callback(first_callback)
    client.set_status_callback(second_callback)
    client._notify_status(make_payload())

    first_callback.assert_not_called()
    second_callback.assert_called_once()


# =============================================================================
# TESTY — lifecycle (is_running)
# =============================================================================


@pytest.mark.asyncio
async def test_client_is_not_running_before_start():
    """Klient nesmí být označen jako běžící před voláním start()."""
    client = _ConcreteClient()
    assert client.is_running is False


@pytest.mark.asyncio
async def test_client_is_running_after_start():
    """Po start() musí is_running vracet True."""
    client = _ConcreteClient()
    await client.start()
    assert client.is_running is True


@pytest.mark.asyncio
async def test_client_is_not_running_after_stop():
    """Po stop() musí is_running vracet False."""
    client = _ConcreteClient()
    await client.start()
    await client.stop()
    assert client.is_running is False
