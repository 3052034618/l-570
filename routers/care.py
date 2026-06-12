from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import CarePlan, CareTask, Elderly, Nurse, Facility
from schemas import CarePlanOut, CareTaskOut, CareTaskComplete, NurseCreate, NurseOut
from services.care_scheduler import generate_care_plan, assign_daily_tasks, check_incomplete_care
from typing import List, Optional

router = APIRouter(prefix="/api/care", tags=["护理管理"])


@router.post("/plan/{elderly_id}", response_model=CarePlanOut)
def create_care_plan(elderly_id: int, db: Session = Depends(get_db)):
    elderly = db.query(Elderly).filter(Elderly.id == elderly_id).first()
    if not elderly:
        raise HTTPException(status_code=404, detail="未找到该老年人")

    existing = db.query(CarePlan).filter(
        CarePlan.elderly_id == elderly_id,
        CarePlan.status == "active",
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="该老年人已有活跃护理计划")

    plan = generate_care_plan(
        db=db,
        elderly_id=elderly_id,
        disability_level=elderly.disability_level,
        medical_history=elderly.medical_history or "",
    )
    return plan


@router.get("/plan/{elderly_id}", response_model=List[CarePlanOut])
def get_care_plans(elderly_id: int, db: Session = Depends(get_db)):
    return db.query(CarePlan).filter(CarePlan.elderly_id == elderly_id).order_by(CarePlan.created_at.desc()).all()


@router.post("/tasks/assign/{facility_id}")
def assign_tasks(facility_id: int, target_date: Optional[date] = None, db: Session = Depends(get_db)):
    facility = db.query(Facility).filter(Facility.id == facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="未找到该院区")

    result = assign_daily_tasks(db=db, facility_id=facility_id, target_date=target_date)
    return result


@router.get("/tasks", response_model=List[CareTaskOut])
def list_tasks(
    facility_id: Optional[int] = None,
    nurse_id: Optional[int] = None,
    task_date: Optional[date] = None,
    status: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(CareTask)
    if nurse_id:
        query = query.filter(CareTask.nurse_id == nurse_id)
    if task_date:
        query = query.filter(CareTask.task_date == task_date)
    if status:
        query = query.filter(CareTask.status == status)
    if facility_id:
        query = query.join(Nurse, CareTask.nurse_id == Nurse.id).filter(Nurse.facility_id == facility_id)
    return query.order_by(CareTask.task_date.desc()).offset(skip).limit(limit).all()


@router.put("/tasks/{task_id}/complete", response_model=CareTaskOut)
def complete_task(task_id: int, data: CareTaskComplete, db: Session = Depends(get_db)):
    task = db.query(CareTask).filter(CareTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="未找到该护理任务")

    task.completed_count = data.completed_count
    task.notes = data.notes
    task.executed_at = datetime.now()

    if task.completed_count >= task.required_count:
        task.status = "completed"
    else:
        task.status = "partial"

    db.commit()
    db.refresh(task)
    return task


@router.post("/check-incomplete")
def check_incomplete_tasks(
    check_date: Optional[date] = None,
    facility_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    alerts = check_incomplete_care(db=db, check_date=check_date, facility_id=facility_id)
    return {
        "alerts_created": len(alerts),
        "facility_id": facility_id,
        "alert_ids": [a.id for a in alerts],
    }


@router.post("/nurse", response_model=NurseOut)
def create_nurse(data: NurseCreate, db: Session = Depends(get_db)):
    facility = db.query(Facility).filter(Facility.id == data.facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="未找到该院区")
    nurse = Nurse(**data.model_dump())
    db.add(nurse)
    db.commit()
    db.refresh(nurse)
    return nurse


@router.get("/nurses", response_model=List[NurseOut])
def list_nurses(facility_id: Optional[int] = None, status: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(Nurse)
    if facility_id:
        query = query.filter(Nurse.facility_id == facility_id)
    if status:
        query = query.filter(Nurse.status == status)
    return query.all()
