import logging

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active_connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active_connections.discard(ws)

    async def broadcast_json(self, data: dict) -> None:
        dead: set[WebSocket] = set()
        for ws in self.active_connections:
            try:
                await ws.send_json(data)
            except Exception as e:
                logger.warning("[ws_manager/broadcast] dead connection: %s", e)
                dead.add(ws)
        self.active_connections -= dead


ws_manager = ConnectionManager()
