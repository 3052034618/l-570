from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from database import get_db
from models import WaitingQueue, Assessment, Elderly
from schemas import WaitingQueueJoin, WaitingQueueOut
from services.notification_manager import create_notification_sync
from typing import List, Optional

router = APIRouter(prefix="/api/queue", tags=["轮候队列"])


@router.post("/join", response_model=WaitingQueueOut)
def join_queue(data: WaitingQueueJoin, db: Session = Depends(get_db)):
    elderly = db.query(Elderly).filter(Elderly.id == data.elderly_id).first()
    if not elderly:
        raise HTTPException(status_code=404, detail="未找到该老年人")

    active_entry = db.query(WaitingQueue).filter(
        WaitingQueue.elderly_id == data.elderly_id,
        WaitingQueue.status == "waiting",
    ).first()
    if active_entry:
        raise HTTPException(status_code=400, detail="该老年人已在轮候队列中")

    latest_assessment = db.query(Assessment).filter(
        Assessment.elderly_id == data.elderly_id
    ).order_by(Assessment.assessed_at.desc()).first()
    if not latest_assessment:
        raise HTTPException(status_code=400, detail="请先完成自理能力评估")

    waiting_count = db.query(WaitingQueue).filter(WaitingQueue.status == "waiting").count()

    entry = WaitingQueue(
        elderly_id=data.elderly_id,
        composite_score=latest_assessment.composite_score,
        preferred_bed_type=data.preferred_bed_type,
        preferred_area=data.preferred_area,
        status="waiting",
        position=waiting_count + 1,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    _recalculate_positions(db)
    db.refresh(entry)

    create_notification_sync(
        db=db,
        elderly_id=data.elderly_id,
        target_type="elderly",
        target_id=data.elderly_id,
        title="加入轮候队列",
        content=f"您已成功加入轮候队列，综合评分{latest_assessment.composite_score}分，当前排队位置{entry.position}。",
        notification_type="queue_status",
    )

    return entry


@router.get("/", response_model=List[WaitingQueueOut])
def list_queue(
    status: Optional[str] = Query(None),
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(WaitingQueue)
    if status:
        query = query.filter(WaitingQueue.status == status)
    return query.order_by(WaitingQueue.composite_score.desc()).offset(skip).limit(limit).all()


@router.get("/position/{elderly_id}")
def get_queue_position(elderly_id: int, db: Session = Depends(get_db)):
    entry = db.query(WaitingQueue).filter(
        WaitingQueue.elderly_id == elderly_id,
        WaitingQueue.status == "waiting",
    ).first()
    if not entry:
        raise HTTPException(status_code=404, detail="该老年人不在轮候队列中")
    _recalculate_positions(db)
    db.refresh(entry)
    return {
        "elderly_id": elderly_id,
        "position": entry.position,
        "composite_score": entry.composite_score,
        "status": entry.status,
    }


@router.delete("/{queue_id}")
def leave_queue(queue_id: int, db: Session = Depends(get_db)):
    entry = db.query(WaitingQueue).filter(WaitingQueue.id == queue_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="未找到该轮候记录")
    entry.status = "cancelled"
    entry.updated_at = datetime.now()
    db.commit()
    _recalculate_positions(db)
    return {"message": "已退出轮候队列"}


def _recalculate_positions(db: Session):
    entries = db.query(WaitingQueue).filter(
        WaitingQueue.status == "waiting"
    ).order_by(WaitingQueue.composite_score.desc(), WaitingQueue.joined_at.asc()).all()
    for idx, entry in enumerate(entries, 1):
        entry.position = idx
    db.commit()
