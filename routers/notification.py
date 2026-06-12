from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from database import get_db
from models import Notification, NotificationSubscription
from schemas import NotificationOut, SubscriptionCreate, SubscriptionOut
from services.notification_manager import manager
from typing import List, Optional

router = APIRouter(prefix="/api/notifications", tags=["消息通知"])


@router.get("/", response_model=List[NotificationOut])
def list_notifications(
    elderly_id: Optional[int] = None,
    target_type: Optional[str] = None,
    notification_type: Optional[str] = None,
    is_read: Optional[bool] = None,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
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
    if start_time:
        try:
            start_dt = datetime.fromisoformat(start_time)
            query = query.filter(Notification.created_at >= start_dt)
        except ValueError:
            pass
    if end_time:
        try:
            end_dt = datetime.fromisoformat(end_time)
            query = query.filter(Notification.created_at <= end_dt)
        except ValueError:
            pass
    return query.order_by(Notification.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/subscriber/{subscriber_type}/{subscriber_id}")
def list_by_subscriber(
    subscriber_type: str,
    subscriber_id: int,
    is_read: Optional[bool] = None,
    notification_type: Optional[str] = None,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    subs = db.query(NotificationSubscription).filter(
        NotificationSubscription.subscriber_type == subscriber_type,
        NotificationSubscription.subscriber_id == subscriber_id,
    ).all()

    if not subs:
        return []

    query = db.query(Notification)

    conditions = []
    for sub in subs:
        types_list = [t.strip() for t in sub.notification_types.split(",")]
        sub_condition = Notification.notification_type.in_(types_list)

        if sub.subscriber_type == "family" and sub.elderly_id:
            sub_condition = sub_condition & (Notification.elderly_id == sub.elderly_id)
        elif sub.subscriber_type == "supervisor" and sub.facility_id:
            sub_condition = sub_condition & (Notification.target_type == "supervisor") & (Notification.target_id == sub.facility_id)
        elif sub.subscriber_type == "admin":
            pass

        conditions.append(sub_condition)

    from sqlalchemy import or_
    if conditions:
        query = query.filter(or_(*conditions))

    if is_read is not None:
        query = query.filter(Notification.is_read == is_read)
    if notification_type:
        query = query.filter(Notification.notification_type == notification_type)
    if start_time:
        try:
            start_dt = datetime.fromisoformat(start_time)
            query = query.filter(Notification.created_at >= start_dt)
        except ValueError:
            pass
    if end_time:
        try:
            end_dt = datetime.fromisoformat(end_time)
            query = query.filter(Notification.created_at <= end_dt)
        except ValueError:
            pass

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
    notification_type: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Notification).filter(Notification.is_read == False)
    if elderly_id:
        query = query.filter(Notification.elderly_id == elderly_id)
    if target_type:
        query = query.filter(Notification.target_type == target_type)
    if notification_type:
        query = query.filter(Notification.notification_type == notification_type)
    count = query.update({"is_read": True})
    db.commit()
    return {"marked_count": count}


@router.post("/subscription", response_model=SubscriptionOut)
def create_subscription(data: SubscriptionCreate, db: Session = Depends(get_db)):
    existing = db.query(NotificationSubscription).filter(
        NotificationSubscription.subscriber_type == data.subscriber_type,
        NotificationSubscription.subscriber_id == data.subscriber_id,
    ).first()

    if existing:
        existing.notification_types = data.notification_types
        existing.elderly_id = data.elderly_id
        existing.facility_id = data.facility_id
        db.commit()
        db.refresh(existing)
        return existing

    sub = NotificationSubscription(**data.model_dump())
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


@router.get("/subscription/{subscriber_type}/{subscriber_id}", response_model=List[SubscriptionOut])
def list_subscriptions(subscriber_type: str, subscriber_id: int, db: Session = Depends(get_db)):
    return db.query(NotificationSubscription).filter(
        NotificationSubscription.subscriber_type == subscriber_type,
        NotificationSubscription.subscriber_id == subscriber_id,
    ).all()


@router.delete("/subscription/{subscription_id}")
def delete_subscription(subscription_id: int, db: Session = Depends(get_db)):
    sub = db.query(NotificationSubscription).filter(NotificationSubscription.id == subscription_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="未找到该订阅")
    db.delete(sub)
    db.commit()
    return {"message": "订阅已删除"}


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
