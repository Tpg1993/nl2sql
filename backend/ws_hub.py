from typing import Dict, Set, Any
from fastapi import WebSocket


class DashboardWSHub:
    """Manages real-time WebSocket connections per Lakeview Dashboard."""

    def __init__(self) -> None:
        self.rooms: Dict[int, Set[WebSocket]] = {}

    async def connect(self, dashboard_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        self.rooms.setdefault(dashboard_id, set()).add(websocket)

    def disconnect(self, dashboard_id: int, websocket: WebSocket) -> None:
        room = self.rooms.get(dashboard_id)
        if room and websocket in room:
            room.remove(websocket)
            if not room:
                self.rooms.pop(dashboard_id, None)

    async def broadcast(self, dashboard_id: int, message: Dict[str, Any]) -> int:
        room = list(self.rooms.get(dashboard_id, set()))
        sent = 0
        for ws in room:
            try:
                await ws.send_json(message)
                sent += 1
            except Exception:
                self.disconnect(dashboard_id, ws)
        return sent

    def get_active_viewers(self, dashboard_id: int) -> int:
        return len(self.rooms.get(dashboard_id, set()))
