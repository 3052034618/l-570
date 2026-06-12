from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from database import get_db
from models import Notification
from schemas import NotificationOut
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


@router.put("/{notification_id}/read")
def mark_as_read(notification_id: int, db: Session = Depends(get_db)):
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="未找到该通知")
    notification.is_read = True
    db.commit()
    return {"message": "已标记为已读"}


@router.put("/read-all")
def mark_all_as_read(
    elderly_id: int = None,
    target_type: str = None,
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
