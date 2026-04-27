"""
WebSocket správce připojení a endpoint pro real-time aktualizace.

Každý připojený klient dostane při připojení okamžitý snapshot
všech strojů a pak průběžné aktualizace při každé změně stavu.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.core.schemas import MQTTStatusPayload

# =============================================================================
# CONSTANTS & CONFIGURATION
# =============================================================================

logger = logging.getLogger(__name__)

router = APIRouter()

# =============================================================================
# CORE LOGIC
# =============================================================================


class WebSocketManager:
    """
    Správce WebSocket připojení — broadcast stavových zpráv všem klientům.

    Thread-safety: Předpokládáme single-threaded async event loop (uvicorn).
    Mrtvá spojení jsou tiše odstraněna při každém broadcastu.
    """

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        """
        Přijme nové WebSocket připojení.

        Args:
            websocket: Nový WebSocket klient.
        """
        await websocket.accept()
        self._connections.add(websocket)
        logger.info(
            "WebSocket klient připojen. Aktivní spojení: %d",
            len(self._connections),
        )

    def disconnect(self, websocket: WebSocket) -> None:
        """
        Odstraní WebSocket klienta z aktivních spojení.

        Args:
            websocket: Klient k odpojení.
        """
        self._connections.discard(websocket)
        logger.info(
            "WebSocket klient odpojen. Aktivní spojení: %d",
            len(self._connections),
        )

    async def broadcast_status(self, payload: MQTTStatusPayload) -> None:
        """
        Odešle stavovou zprávu všem připojeným klientům.

        Klienti kteří se odpojili (vyvolají výjimku) jsou odstraněni.
        Broadcast selže tiše pokud není žádný připojený klient — to je normální stav.

        Args:
            payload: Stavová zpráva k odeslání.
        """
        if not self._connections:
            return

        message = {
            "type": "status_update",
            "data": {
                "machine_id": payload.machine_id,
                "station_status": payload.station_status.value,
                "note": payload.note,
                "state_since": payload.state_since.isoformat(),
                "timestamp": payload.timestamp.isoformat(),
                "channels": [
                    {
                        "channel_id": ch.channel_id,
                        "status": ch.status.value,
                        "dut_name": ch.dut_name,
                        "project_number": ch.project_number,
                        "cycle_count": ch.cycle_count,
                        "cycle_target": ch.cycle_target,
                        "progress_pct": ch.progress_pct,
                        "eta_seconds": ch.eta_seconds,
                    }
                    for ch in payload.channels
                ],
            },
        }

        dead: set[WebSocket] = set()
        for ws in self._connections:
            try:
                await ws.send_json(message)
            except Exception as e:
                logger.warning("Nepodařilo se odeslat WS zprávu klientovi: %s", e)
                dead.add(ws)

        if dead:
            self._connections -= dead
            logger.info(
                "Odstraněno %d neaktivních WS spojení. Aktivní: %d",
                len(dead),
                len(self._connections),
            )

    @property
    def connection_count(self) -> int:
        """Počet aktuálně připojených klientů."""
        return len(self._connections)


# =============================================================================
# ENDPOINT
# =============================================================================


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """
    WebSocket endpoint pro real-time aktualizace stavu strojů.

    Po připojení klienta:
    1. Okamžitě odešle aktuální snapshot všech strojů.
    2. Udržuje spojení otevřené — nové zprávy chodí přes broadcast.
    3. Při odpojení klienta (normálním i chybovém) vyčistí spojení.
    """
    manager: WebSocketManager = websocket.app.state.ws_manager
    simulator = websocket.app.state.simulator

    await manager.connect(websocket)

    try:
        # Okamžitý snapshot pro nového klienta — dashboard se nezobrazí prázdný
        for payload in simulator.get_all_current_payloads():
            await websocket.send_json({
                "type": "status_update",
                "data": {
                    "machine_id": payload.machine_id,
                    "station_status": payload.station_status.value,
                    "note": payload.note,
                    "state_since": payload.state_since.isoformat(),
                    "timestamp": payload.timestamp.isoformat(),
                    "channels": [
                        {
                            "channel_id": ch.channel_id,
                            "status": ch.status.value,
                            "dut_name": ch.dut_name,
                            "project_number": ch.project_number,
                            "cycle_count": ch.cycle_count,
                            "cycle_target": ch.cycle_target,
                            "progress_pct": ch.progress_pct,
                            "eta_seconds": ch.eta_seconds,
                        }
                        for ch in payload.channels
                    ],
                },
            })

        # Čekáme na disconnect — nové zprávy přicházejí přes broadcast_status()
        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.warning("WebSocket chyba: %s", e)
        manager.disconnect(websocket)
