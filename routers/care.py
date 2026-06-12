from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import CarePlan, CareTask, Elderly, Nurse
from schemas import CarePlanOut, CareTaskOut, CareTaskComplete
from services.care_scheduler import generate_care_plan, assign_daily_tasks, check_incomplete_care
from typing import List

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
def assign_tasks(facility_id: int, target_date: date = None, db: Session = Depends(get_db)):
    tasks = assign_daily_tasks(db=db, facility_id=facility_id, target_date=target_date)
    return {"assigned_count": len(tasks), "task_ids": [t.id for t in tasks]}


@router.get("/tasks", response_model=List[CareTaskOut])
def list_tasks(
    facility_id: int = None,
    nurse_id: int = None,
    task_date: date = None,
    status: str = None,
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
        query = query.join(CareTask.nurse).filter(Nurse.facility_id == facility_id)
    return query.order_by(CareTask.task_date.desc()).offset(skip).limit(limit).all()


@router.put("/tasks/{task_id}/complete", response_model=CareTaskOut)
def complete_task(task_id: int, data: CareTaskComplete, db: Session = Depends(get_db)):
    from datetime import datetime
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
def check_incomplete_tasks(check_date: date = None, db: Session = Depends(get_db)):
    alerts = check_incomplete_care(db=db, check_date=check_date)
    return {"alerts_created": len(alerts), "alert_ids": [a.id for a in alerts]}


@router.post("/nurse", response_model=dict)
def create_nurse(name: str, facility_id: int, phone: str = None, skill_level: str = None, shift: str = None, db: Session = Depends(get_db)):
    facility = db.query(Elderly).filter(Elderly.id == facility_id).first()
    from models import Facility
    facility = db.query(Facility).filter(Facility.id == facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="未找到该院区")
    nurse = Nurse(name=name, phone=phone, skill_level=skill_level, facility_id=facility_id, shift=shift)
    db.add(nurse)
    db.commit()
    db.refresh(nurse)
    return {"id": nurse.id, "name": nurse.name, "status": nurse.status}


@router.get("/nurses", response_model=List[dict])
def list_nurses(facility_id: int = None, db: Session = Depends(get_db)):
    query = db.query(Nurse)
    if facility_id:
        query = query.filter(Nurse.facility_id == facility_id)
    nurses = query.all()
    return [{"id": n.id, "name": n.name, "skill_level": n.skill_level, "shift": n.shift, "status": n.status} for n in nurses]
