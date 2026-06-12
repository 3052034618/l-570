from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query
from sqlalchemy.orm import Session
from database import get_db
from models import Notification
from schemas import NotificationOut
from services.notification_manager import manager
from typing import List, Optional

router = APIRouter(prefix="/api/notifications", tags=["消息通知"])


@router.get("/", response_model=List[NotificationOut])
def list_notifications(
    elderly_id: Optional[int] = None,
    target_type: Optional[str] = None,
    notification_type: Optional[str] = None,
    is_read: Optional[bool] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(Notification)
    if elderly_id:
        query = query.filter(Notification.elderly_id == elderly_id)
    if target_type:
        query = query.filter(Notification.target_type == target_type)
    if notification_type:
        query = query.filter(Notification.notification_type == notification_type)
    if is_read is not None:
        query = query.filter(Notification.is_read == is_read)
    return query.order_by(Notification.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/{notification_id}", response_model=NotificationOut)
def get_notification(notification_id: int, db: Session = Depends(get_db)):
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="未找到该通知")
    return notification


@router.put("/{notification_id}/read")
def mark_as_read(notification_id: int, db: Session = Depends(get_db)):
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="未找到该通知")
    notification.is_read = True
    db.commit()
    return {"message": "已标记为已读", "notification_id": notification_id}


@router.put("/read-all")
def mark_all_as_read(
    elderly_id: Optional[int] = None,
    target_type: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Notification).filter(Notification.is_read == False)
    if elderly_id:
        query = query.filter(Notification.elderly_id == elderly_id)
    if target_type:
        query = query.filter(Notification.target_type == target_type)
    count = query.update({"is_read": True})
    db.commit()
    return {"marked_count": count}


@router.websocket("/ws/elderly/{elderly_id}")
async def websocket_elderly(websocket: WebSocket, elderly_id: int):
    await manager.connect_elderly(websocket, elderly_id)
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_json({
                "type": "ping",
                "message": "connected",
                "elderly_id": elderly_id,
            })
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@router.websocket("/ws/supervisor/{facility_id}")
async def websocket_supervisor(websocket: WebSocket, facility_id: int):
    await manager.connect_supervisor(websocket, facility_id)
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_json({
                "type": "ping",
                "message": "connected",
                "facility_id": facility_id,
            })
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@router.websocket("/ws/admin")
async def websocket_admin(websocket: WebSocket):
    await manager.connect_admin(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_json({
                "type": "ping",
                "message": "connected",
                "role": "admin",
            })
    except WebSocketDisconnect:
        manager.disconnect(websocket)
