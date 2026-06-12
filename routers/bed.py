from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import Bed, Facility, WaitingQueue
from schemas import BedCreate, BedOut, FacilityCreate, FacilityOut, BedMatchResult
from services.matching import match_best_bed
from typing import List

router = APIRouter(prefix="/api/beds", tags=["床位管理"])


@router.post("/facility", response_model=FacilityOut)
def create_facility(data: FacilityCreate, db: Session = Depends(get_db)):
    facility = Facility(**data.model_dump())
    db.add(facility)
    db.commit()
    db.refresh(facility)
    return facility


@router.get("/facilities", response_model=List[FacilityOut])
def list_facilities(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    return db.query(Facility).offset(skip).limit(limit).all()


@router.post("/", response_model=BedOut)
def create_bed(data: BedCreate, db: Session = Depends(get_db)):
    facility = db.query(Facility).filter(Facility.id == data.facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="未找到该院区")
    bed = Bed(**data.model_dump())
    db.add(bed)
    db.commit()
    db.refresh(bed)
    return bed


@router.get("/", response_model=List[BedOut])
def list_beds(
    facility_id: int = None,
    bed_type: str = None,
    status: str = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(Bed)
    if facility_id:
        query = query.filter(Bed.facility_id == facility_id)
    if bed_type:
        query = query.filter(Bed.bed_type == bed_type)
    if status:
        query = query.filter(Bed.status == status)
    return query.offset(skip).limit(limit).all()


@router.get("/available", response_model=List[BedOut])
def list_available_beds(facility_id: int = None, db: Session = Depends(get_db)):
    query = db.query(Bed).filter(Bed.status == "available")
    if facility_id:
        query = query.filter(Bed.facility_id == facility_id)
    return query.all()


@router.post("/match", response_model=BedMatchResult)
def auto_match_bed(elderly_id: int, db: Session = Depends(get_db)):
    queue_entry = db.query(WaitingQueue).filter(
        WaitingQueue.elderly_id == elderly_id,
        WaitingQueue.status == "waiting",
    ).first()
    if not queue_entry:
        raise HTTPException(status_code=404, detail="该老年人不在轮候队列中")

    assignment = match_best_bed(
        db=db,
        elderly_id=elderly_id,
        queue_id=queue_entry.id,
        composite_score=queue_entry.composite_score,
        preferred_bed_type=queue_entry.preferred_bed_type,
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="当前没有可用床位")

    return BedMatchResult(
        bed_id=assignment.bed_id,
        elderly_id=assignment.elderly_id,
        queue_id=assignment.queue_id,
        bed_type=assignment.bed.bed_type,
        composite_score=queue_entry.composite_score,
        admission_notice=assignment.admission_notice,
        contract_draft=assignment.contract_draft,
    )


@router.post("/match-all")
def auto_match_all(db: Session = Depends(get_db)):
    waiting_entries = db.query(WaitingQueue).filter(
        WaitingQueue.status == "waiting"
    ).order_by(WaitingQueue.composite_score.desc()).all()

    results = []
    for entry in waiting_entries:
        assignment = match_best_bed(
            db=db,
            elderly_id=entry.elderly_id,
            queue_id=entry.id,
            composite_score=entry.composite_score,
            preferred_bed_type=entry.preferred_bed_type,
        )
        if assignment:
            results.append({
                "elderly_id": entry.elderly_id,
                "bed_id": assignment.bed_id,
                "composite_score": entry.composite_score,
            })
        else:
            break

    return {"matched_count": len(results), "matches": results}
