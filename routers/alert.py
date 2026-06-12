from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import AlertWorkOrder
from schemas import AlertWorkOrderOut
from typing import List

router = APIRouter(prefix="/api/alerts", tags=["预警工单"])


@router.get("/", response_model=List[AlertWorkOrderOut])
def list_alerts(
    status: str = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(AlertWorkOrder)
    if status:
        query = query.filter(AlertWorkOrder.status == status)
    return query.order_by(AlertWorkOrder.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/{alert_id}", response_model=AlertWorkOrderOut)
def get_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.query(AlertWorkOrder).filter(AlertWorkOrder.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="未找到该预警工单")
    return alert


@router.put("/{alert_id}/resolve")
def resolve_alert(alert_id: int, db: Session = Depends(get_db)):
    from datetime import datetime
    alert = db.query(AlertWorkOrder).filter(AlertWorkOrder.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="未找到该预警工单")
    alert.status = "resolved"
    alert.resolved_at = datetime.now()
    db.commit()
    return {"message": "预警工单已处理", "alert_id": alert_id}
