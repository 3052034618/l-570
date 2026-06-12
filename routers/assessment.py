from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import Elderly, Assessment, WaitingQueue
from schemas import ElderlyCreate, ElderlyOut, AssessmentCreate, AssessmentOut
from services.scoring import calculate_composite_score
from typing import List

router = APIRouter(prefix="/api/elderly", tags=["老年人管理"])


@router.post("/", response_model=ElderlyOut)
def create_elderly(data: ElderlyCreate, db: Session = Depends(get_db)):
    existing = db.query(Elderly).filter(Elderly.id_card == data.id_card).first()
    if existing:
        raise HTTPException(status_code=400, detail="该身份证号已注册")
    elderly = Elderly(**data.model_dump())
    db.add(elderly)
    db.commit()
    db.refresh(elderly)
    return elderly


@router.get("/", response_model=List[ElderlyOut])
def list_elderly(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    return db.query(Elderly).offset(skip).limit(limit).all()


@router.get("/{elderly_id}", response_model=ElderlyOut)
def get_elderly(elderly_id: int, db: Session = Depends(get_db)):
    elderly = db.query(Elderly).filter(Elderly.id == elderly_id).first()
    if not elderly:
        raise HTTPException(status_code=404, detail="未找到该老年人")
    return elderly


@router.put("/{elderly_id}", response_model=ElderlyOut)
def update_elderly(elderly_id: int, data: ElderlyCreate, db: Session = Depends(get_db)):
    elderly = db.query(Elderly).filter(Elderly.id == elderly_id).first()
    if not elderly:
        raise HTTPException(status_code=404, detail="未找到该老年人")
    for key, value in data.model_dump().items():
        setattr(elderly, key, value)
    db.commit()
    db.refresh(elderly)
    return elderly


@router.post("/assessment", response_model=AssessmentOut)
def submit_assessment(data: AssessmentCreate, db: Session = Depends(get_db)):
    elderly = db.query(Elderly).filter(Elderly.id == data.elderly_id).first()
    if not elderly:
        raise HTTPException(status_code=404, detail="未找到该老年人")

    from datetime import date as date_type
    composite_score = calculate_composite_score(
        daily_living_score=data.daily_living_score,
        mental_status_score=data.mental_status_score,
        mobility_score=data.mobility_score,
        sensory_score=data.sensory_score,
        social_participation_score=data.social_participation_score,
        income_level=data.income_level,
        birth_date=elderly.birth_date,
        disability_level=elderly.disability_level,
    )

    assessment = Assessment(
        elderly_id=data.elderly_id,
        daily_living_score=data.daily_living_score,
        mental_status_score=data.mental_status_score,
        mobility_score=data.mobility_score,
        sensory_score=data.sensory_score,
        social_participation_score=data.social_participation_score,
        income_level=data.income_level,
        housing_need=data.housing_need,
        composite_score=composite_score,
    )
    db.add(assessment)
    db.commit()
    db.refresh(assessment)
    return assessment


@router.get("/{elderly_id}/assessments", response_model=List[AssessmentOut])
def get_elderly_assessments(elderly_id: int, db: Session = Depends(get_db)):
    return db.query(Assessment).filter(Assessment.elderly_id == elderly_id).order_by(Assessment.assessed_at.desc()).all()
