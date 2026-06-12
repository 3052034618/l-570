from datetime import date, datetime
from io import BytesIO
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from database import get_db
from models import Departure, BedAssignment, Bill, Transaction, PrepaidAccount, Elderly, Bed
from schemas import DepartureCreate, DepartureOut, DepartureApprove, BillOut, PaymentRequest, PrepaidDeposit
from services.billing import (
    process_departure, process_payment, recharge_prepaid,
    auto_reconcile, supplementary_payment, get_bill_detail,
)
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


@router.get("/bill/{bill_id}")
def get_bill_detail_api(bill_id: int, db: Session = Depends(get_db)):
    detail = get_bill_detail(db=db, bill_id=bill_id)
    if not detail:
        raise HTTPException(status_code=404, detail="未找到该账单")
    return detail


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


@router.post("/supplementary")
def supplementary_pay(
    bill_id: int,
    amount: float,
    payment_method: str = "线下支付",
    db: Session = Depends(get_db),
):
    result = supplementary_payment(db=db, bill_id=bill_id, amount=amount, payment_method=payment_method)
    if not result:
        raise HTTPException(status_code=404, detail="未找到该账单")
    if not result.get("success", True):
        raise HTTPException(status_code=400, detail=result.get("message", "补缴失败"))
    return result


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
        query = query.join(Bill, Transaction.bill_id == Bill.id, isouter=True).filter(
            (Bill.elderly_id == elderly_id) | (Transaction.bill_id.is_(None))
        )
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


@router.get("/reconciliation/export")
def export_reconciliation(
    facility_id: Optional[int] = None,
    month: Optional[str] = None,
    db: Session = Depends(get_db),
):
    from openpyxl import Workbook
    import calendar

    if not month:
        month = datetime.now().strftime("%Y-%m")

    month_start = datetime.strptime(month + "-01", "%Y-%m-%d").date()
    _, last_day = calendar.monthrange(month_start.year, month_start.month)
    month_end = month_start.replace(day=last_day)

    query = db.query(Bill).filter(
        Bill.billing_period_start >= month_start,
        Bill.billing_period_end <= month_end,
    )

    if facility_id:
        elderly_ids_from_facility = [
            a.elderly_id for a in db.query(BedAssignment).join(
                Bed, BedAssignment.bed_id == Bed.id
            ).filter(
                Bed.facility_id == facility_id,
            ).all()
        ]
        query = query.filter(Bill.elderly_id.in_(elderly_ids_from_facility))

    bills = query.order_by(Bill.created_at.desc()).all()

    wb = Workbook()

    ws_bills = wb.active
    ws_bills.title = "账单明细"
    ws_bills.append([
        "账单ID", "老人ID", "床位费", "护理费", "额外服务费",
        "总金额", "预存抵扣", "待付金额", "支付状态", "支付方式",
        "支付时间", "账期开始", "账期结束", "创建时间",
    ])
    for b in bills:
        ws_bills.append([
            b.id, b.elderly_id, b.bed_fee, b.care_fee, b.extra_service_fee,
            b.total_amount, b.prepaid_deduction, b.payable_amount,
            b.payment_status, b.payment_method,
            b.payment_time.strftime("%Y-%m-%d %H:%M") if b.payment_time else "",
            b.billing_period_start.isoformat() if b.billing_period_start else "",
            b.billing_period_end.isoformat() if b.billing_period_end else "",
            b.created_at.strftime("%Y-%m-%d %H:%M") if b.created_at else "",
        ])

    ws_summary = wb.create_sheet("汇总")
    total_bills = len(bills)
    total_amount = sum(b.total_amount for b in bills)
    total_prepaid = sum(b.prepaid_deduction for b in bills)
    total_paid_amount = sum(b.total_amount - b.payable_amount for b in bills if b.payment_status == "paid")
    total_unpaid = sum(b.payable_amount for b in bills if b.payment_status != "paid")
    paid_count = sum(1 for b in bills if b.payment_status == "paid")

    ws_summary.append(["项目", "金额/数量"])
    ws_summary.append(["总账单数", total_bills])
    ws_summary.append(["已结清数", paid_count])
    ws_summary.append(["未结清数", total_bills - paid_count])
    ws_summary.append(["账单总金额", round(total_amount, 2)])
    ws_summary.append(["预存抵扣总额", round(total_prepaid, 2)])
    ws_summary.append(["已收总额", round(total_paid_amount, 2)])
    ws_summary.append(["未结清金额", round(total_unpaid, 2)])

    bill_ids = [b.id for b in bills]
    txns = db.query(Transaction).filter(
        Transaction.bill_id.in_(bill_ids),
    ).order_by(Transaction.transaction_time.desc()).all() if bill_ids else []

    ws_txns = wb.create_sheet("资金流水")
    ws_txns.append([
        "流水ID", "账单ID", "金额", "类型", "支付方式",
        "交易时间", "参考号", "已对账",
    ])
    for t in txns:
        type_label = {
            "prepaid_deduction": "预存抵扣",
            "payment": "实付",
            "supplementary_payment": "补缴",
            "prepaid_recharge": "充值",
        }.get(t.transaction_type, t.transaction_type)
        ws_txns.append([
            t.id, t.bill_id or "-", t.amount, type_label,
            t.payment_method,
            t.transaction_time.strftime("%Y-%m-%d %H:%M") if t.transaction_time else "",
            t.reference_no,
            "是" if t.reconciled else "否",
        ])

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    fname_facility = f"facility_{facility_id}" if facility_id else "all"
    filename = f"reconciliation_{fname_facility}_{month}.xlsx"

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
