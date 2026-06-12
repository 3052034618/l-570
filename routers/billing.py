from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import Departure, BedAssignment, Bill, Transaction, PrepaidAccount, Elderly
from schemas import DepartureCreate, DepartureOut, DepartureApprove, BillOut, PaymentRequest, PrepaidDeposit
from services.billing import process_departure, process_payment, recharge_prepaid, auto_reconcile
from typing import List, Optional

router = APIRouter(prefix="/api/billing", tags=["退住与结算"])


@router.post("/departure", response_model=DepartureOut)
def create_departure(data: DepartureCreate, db: Session = Depends(get_db)):
    assignment = db.query(BedAssignment).filter(BedAssignment.id == data.bed_assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="未找到入住记录")

    existing = db.query(Departure).filter(
        Departure.elderly_id == data.elderly_id,
        Departure.approval_status == "pending",
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="已有待审批的退住申请")

    departure = Departure(**data.model_dump())
    db.add(departure)
    db.commit()
    db.refresh(departure)
    return departure


@router.get("/departures", response_model=List[DepartureOut])
def list_departures(
    status: Optional[str] = None,
    elderly_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(Departure)
    if status:
        query = query.filter(Departure.approval_status == status)
    if elderly_id:
        query = query.filter(Departure.elderly_id == elderly_id)
    return query.order_by(Departure.created_at.desc()).offset(skip).limit(limit).all()


@router.put("/departure/{departure_id}/approve", response_model=DepartureOut)
def approve_departure(departure_id: int, data: DepartureApprove, db: Session = Depends(get_db)):
    departure = process_departure(
        db=db,
        departure_id=departure_id,
        approved_by=data.approved_by,
        approved=data.approved,
    )
    if not departure:
        raise HTTPException(status_code=404, detail="未找到退住申请")
    return departure


@router.get("/bills", response_model=List[BillOut])
def list_bills(
    elderly_id: Optional[int] = None,
    payment_status: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(Bill)
    if elderly_id:
        query = query.filter(Bill.elderly_id == elderly_id)
    if payment_status:
        query = query.filter(Bill.payment_status == payment_status)
    return query.order_by(Bill.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/bill/{bill_id}", response_model=BillOut)
def get_bill(bill_id: int, db: Session = Depends(get_db)):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="未找到该账单")
    return bill


@router.post("/pay", response_model=BillOut)
def pay_bill(data: PaymentRequest, db: Session = Depends(get_db)):
    bill = process_payment(
        db=db,
        bill_id=data.bill_id,
        payment_method=data.payment_method,
        use_prepaid=data.use_prepaid,
    )
    if not bill:
        raise HTTPException(status_code=404, detail="未找到该账单")
    return bill


@router.post("/prepaid/deposit")
def deposit_prepaid(data: PrepaidDeposit, db: Session = Depends(get_db)):
    account = recharge_prepaid(db=db, elderly_id=data.elderly_id, amount=data.amount)
    if not account:
        raise HTTPException(status_code=404, detail="未找到该老年人")
    return {
        "elderly_id": data.elderly_id,
        "balance": account.balance,
        "deposited": data.amount,
    }


@router.get("/prepaid/{elderly_id}")
def get_prepaid_balance(elderly_id: int, db: Session = Depends(get_db)):
    account = db.query(PrepaidAccount).filter(PrepaidAccount.elderly_id == elderly_id).first()
    if not account:
        return {"elderly_id": elderly_id, "balance": 0.0, "has_account": False}
    return {"elderly_id": elderly_id, "balance": account.balance, "has_account": True}


@router.post("/reconcile")
def reconcile_transactions(db: Session = Depends(get_db)):
    count = auto_reconcile(db)
    return {"reconciled_count": count}


@router.get("/transactions")
def list_transactions(
    bill_id: Optional[int] = None,
    elderly_id: Optional[int] = None,
    reconciled: Optional[bool] = None,
    transaction_type: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(Transaction)
    if bill_id:
        query = query.filter(Transaction.bill_id == bill_id)
    if elderly_id:
        query = query.join(Bill, Transaction.bill_id == Bill.id).filter(Bill.elderly_id == elderly_id)
    if reconciled is not None:
        query = query.filter(Transaction.reconciled == reconciled)
    if transaction_type:
        query = query.filter(Transaction.transaction_type == transaction_type)
    txns = query.order_by(Transaction.transaction_time.desc()).offset(skip).limit(limit).all()
    return [
        {
            "id": t.id,
            "bill_id": t.bill_id,
            "amount": t.amount,
            "transaction_type": t.transaction_type,
            "payment_method": t.payment_method,
            "transaction_time": t.transaction_time,
            "reference_no": t.reference_no,
            "reconciled": t.reconciled,
            "reconciled_at": t.reconciled_at,
        }
        for t in txns
    ]
