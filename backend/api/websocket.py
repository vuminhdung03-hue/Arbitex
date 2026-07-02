import logging

from fastapi import APIRouter, Query, WebSocket, status
from starlette.websockets import WebSocketDisconnect

from backend.api.ws_manager import ws_manager
from backend.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/signals")
async def websocket_signals(
    ws: WebSocket,
    token: str | None = Query(None),
) -> None:
    if token != settings.WS_AUTH_TOKEN:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized")
        return

    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception as e:
        logger.error("[websocket/signals] %s", e)
        ws_manager.disconnect(ws)
