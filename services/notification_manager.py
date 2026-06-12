import json
import asyncio
from datetime import datetime
from typing import Dict, List, Set, Optional
from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from models import Notification, Elderly
from database import SessionLocal


class NotificationManager:
    def __init__(self):
        self.elderly_connections: Dict[int, List[WebSocket]] = {}
        self.supervisor_connections: Dict[int, List[WebSocket]] = {}
        self.admin_connections: Set[WebSocket] = set()
        self.all_connections: Set[WebSocket] = set()
        self._event_loop: Optional[asyncio.AbstractEventLoop] = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop):
        self._event_loop = loop

    async def connect_elderly(self, websocket: WebSocket, elderly_id: int):
        await websocket.accept()
        if elderly_id not in self.elderly_connections:
            self.elderly_connections[elderly_id] = []
        self.elderly_connections[elderly_id].append(websocket)
        self.all_connections.add(websocket)

    async def connect_supervisor(self, websocket: WebSocket, facility_id: int):
        await websocket.accept()
        if facility_id not in self.supervisor_connections:
            self.supervisor_connections[facility_id] = []
        self.supervisor_connections[facility_id].append(websocket)
        self.all_connections.add(websocket)

    async def connect_admin(self, websocket: WebSocket):
        await websocket.accept()
        self.admin_connections.add(websocket)
        self.all_connections.add(websocket)

    def disconnect(self, websocket: WebSocket):
        self.all_connections.discard(websocket)
        self.admin_connections.discard(websocket)

        for elderly_id, conns in list(self.elderly_connections.items()):
            if websocket in conns:
                conns.remove(websocket)
                if not conns:
                    del self.elderly_connections[elderly_id]

        for facility_id, conns in list(self.supervisor_connections.items()):
            if websocket in conns:
                conns.remove(websocket)
                if not conns:
                    del self.supervisor_connections[facility_id]

    async def _send_safe(self, websocket: WebSocket, message: dict):
        try:
            await websocket.send_json(message)
        except Exception:
            self.disconnect(websocket)

    async def push_to_elderly(self, elderly_id: int, notification: dict):
        if elderly_id in self.elderly_connections:
            for ws in list(self.elderly_connections[elderly_id]):
                await self._send_safe(ws, notification)

    async def push_to_supervisor(self, facility_id: int, notification: dict):
        if facility_id in self.supervisor_connections:
            for ws in list(self.supervisor_connections[facility_id]):
                await self._send_safe(ws, notification)

    async def push_to_admins(self, notification: dict):
        for ws in list(self.admin_connections):
            await self._send_safe(ws, notification)

    async def broadcast_notification(
        self,
        notification: Notification,
        elderly_id: int = None,
        facility_id: int = None,
    ):
        msg = {
            "type": "notification",
            "data": {
                "id": notification.id,
                "elderly_id": notification.elderly_id,
                "target_type": notification.target_type,
                "target_id": notification.target_id,
                "title": notification.title,
                "content": notification.content,
                "notification_type": notification.notification_type,
                "is_read": notification.is_read,
                "created_at": notification.created_at.isoformat() if notification.created_at else None,
            },
            "timestamp": datetime.now().isoformat(),
        }

        if elderly_id:
            await self.push_to_elderly(elderly_id, msg)

        if facility_id:
            await self.push_to_supervisor(facility_id, msg)

        await self.push_to_admins(msg)


manager = NotificationManager()


def _notification_to_dict(notification: Notification) -> dict:
    return {
        "id": notification.id,
        "elderly_id": notification.elderly_id,
        "target_type": notification.target_type,
        "target_id": notification.target_id,
        "title": notification.title,
        "content": notification.content,
        "notification_type": notification.notification_type,
        "is_read": notification.is_read,
        "created_at": notification.created_at.isoformat() if notification.created_at else None,
    }


async def create_and_push_notification(
    db: Session,
    elderly_id: int = None,
    target_type: str = "system",
    target_id: int = None,
    title: str = "",
    content: str = "",
    notification_type: str = "system",
    facility_id: int = None,
) -> Notification:
    notification = Notification(
        elderly_id=elderly_id,
        target_type=target_type,
        target_id=target_id,
        title=title,
        content=content,
        notification_type=notification_type,
    )
    db.add(notification)
    db.commit()
    db.refresh(notification)

    await manager.broadcast_notification(
        notification=notification,
        elderly_id=elderly_id,
        facility_id=facility_id,
    )

    return notification


def push_notification_sync(
    notification: Notification,
    elderly_id: int = None,
    facility_id: int = None,
):
    if manager._event_loop is None:
        return
    try:
        asyncio.run_coroutine_threadsafe(
            manager.broadcast_notification(
                notification=notification,
                elderly_id=elderly_id,
                facility_id=facility_id,
            ),
            manager._event_loop,
        )
    except Exception:
        pass


def create_notification_sync(
    db: Session,
    elderly_id: int = None,
    target_type: str = "system",
    target_id: int = None,
    title: str = "",
    content: str = "",
    notification_type: str = "system",
    facility_id: int = None,
) -> Notification:
    notification = Notification(
        elderly_id=elderly_id,
        target_type=target_type,
        target_id=target_id,
        title=title,
        content=content,
        notification_type=notification_type,
    )
    db.add(notification)
    db.commit()
    db.refresh(notification)

    push_notification_sync(
        notification=notification,
        elderly_id=elderly_id,
        facility_id=facility_id,
    )

    return notification
