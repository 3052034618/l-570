from datetime import date, datetime
from sqlalchemy.orm import Session
from models import (
    Bill, Transaction, Departure, BedAssignment, Bed,
    Elderly, CarePlan, PrepaidAccount,
)
from services.notification_manager import create_notification_sync


BED_TYPE_DAILY_RATE = {"单人间": 150.0, "双人间": 80.0, "特护间": 250.0}

DISABILITY_CARE_DAILY_RATE = {0: 30.0, 1: 60.0, 2: 120.0, 3: 200.0}


def calculate_settlement(
    bed_type: str,
    disability_level: int,
    admission_date: date,
    discharge_date: date,
    extra_service_days: int = 0,
    extra_daily_rate: float = 20.0,
):
    days = (discharge_date - admission_date).days
    if days < 1:
        days = 1

    bed_daily = BED_TYPE_DAILY_RATE.get(bed_type, 80.0)
    care_daily = DISABILITY_CARE_DAILY_RATE.get(disability_level, 30.0)

    bed_fee = round(bed_daily * days, 2)
    care_fee = round(care_daily * days, 2)
    extra_service_fee = round(extra_daily_rate * extra_service_days, 2)
    total = round(bed_fee + care_fee + extra_service_fee, 2)

    return {
        "bed_fee": bed_fee,
        "care_fee": care_fee,
        "extra_service_fee": extra_service_fee,
        "total_amount": total,
        "days": days,
    }


def _generate_ref_no(prefix: str) -> str:
    return f"{prefix}-{datetime.now().strftime('%Y%m%d%H%M%S')}-{id(datetime.now()) % 10000:04d}"


def _create_transaction(
    db: Session,
    bill_id: int = None,
    amount: float = 0.0,
    transaction_type: str = "payment",
    payment_method: str = "在线支付",
    reconciled: bool = False,
) -> Transaction:
    txn = Transaction(
        bill_id=bill_id,
        amount=round(amount, 2),
        transaction_type=transaction_type,
        payment_method=payment_method,
        reference_no=_generate_ref_no(transaction_type.upper()[:3]),
        reconciled=reconciled,
        reconciled_at=datetime.now() if reconciled else None,
    )
    db.add(txn)
    return txn


def _safe_notify(db: Session, **kwargs):
    try:
        create_notification_sync(db=db, **kwargs)
    except Exception:
        pass


def process_departure(db: Session, departure_id: int, approved_by: str, approved: bool):
    departure = db.query(Departure).filter(Departure.id == departure_id).first()
    if not departure:
        return None

    if not approved:
        departure.approval_status = "rejected"
        departure.approved_by = approved_by
        departure.approved_at = datetime.now()
        db.commit()
        db.refresh(departure)
        return departure

    departure.approval_status = "approved"
    departure.approved_by = approved_by
    departure.approved_at = datetime.now()

    assignment = db.query(BedAssignment).filter(
        BedAssignment.id == departure.bed_assignment_id
    ).first()

    if not assignment:
        db.commit()
        db.refresh(departure)
        return departure

    bed = db.query(Bed).filter(Bed.id == assignment.bed_id).first()
    elderly = db.query(Elderly).filter(Elderly.id == departure.elderly_id).first()

    settlement = calculate_settlement(
        bed_type=bed.bed_type if bed else "双人间",
        disability_level=elderly.disability_level if elderly else 0,
        admission_date=assignment.assigned_at.date(),
        discharge_date=departure.departure_date,
    )

    prepaid_account = db.query(PrepaidAccount).filter(
        PrepaidAccount.elderly_id == departure.elderly_id
    ).first()

    prepaid_balance = prepaid_account.balance if prepaid_account else 0.0
    prepaid_deduction = min(prepaid_balance, settlement["total_amount"])
    payable_after_deduction = round(settlement["total_amount"] - prepaid_deduction, 2)

    if prepaid_deduction > 0 and payable_after_deduction <= 0:
        payment_status = "paid"
    else:
        payment_status = "unpaid"

    bill = Bill(
        elderly_id=departure.elderly_id,
        bed_fee=settlement["bed_fee"],
        care_fee=settlement["care_fee"],
        extra_service_fee=settlement["extra_service_fee"],
        total_amount=settlement["total_amount"],
        prepaid_deduction=prepaid_deduction,
        payable_amount=payable_after_deduction,
        payment_status=payment_status,
        payment_method="预存抵扣" if payment_status == "paid" else None,
        payment_time=datetime.now() if payment_status == "paid" else None,
        billing_period_start=assignment.assigned_at.date(),
        billing_period_end=departure.departure_date,
    )
    db.add(bill)
    db.flush()

    if prepaid_deduction > 0 and prepaid_account:
        prepaid_account.balance -= prepaid_deduction
        _create_transaction(
            db=db,
            bill_id=bill.id,
            amount=prepaid_deduction,
            transaction_type="prepaid_deduction",
            payment_method="预存抵扣",
            reconciled=True,
        )

    if payment_status == "paid" and payable_after_deduction <= 0:
        notification_content = (
            f"您的退住申请已审批通过，账单总金额￥{settlement['total_amount']:.2f}，"
            f"床位费￥{settlement['bed_fee']:.2f}，护理费￥{settlement['care_fee']:.2f}，"
            f"预存抵扣￥{prepaid_deduction:.2f}，无需额外支付。"
        )
    else:
        notification_content = (
            f"您的退住申请已审批通过，账单总金额￥{settlement['total_amount']:.2f}，"
            f"床位费￥{settlement['bed_fee']:.2f}，护理费￥{settlement['care_fee']:.2f}，"
            f"预存抵扣￥{prepaid_deduction:.2f}，待付金额￥{payable_after_deduction:.2f}，请及时缴纳。"
        )

    assignment.status = "discharged"
    assignment.discharged_at = datetime.now()

    if bed:
        bed.status = "available"

    care_plans = db.query(CarePlan).filter(
        CarePlan.elderly_id == departure.elderly_id,
        CarePlan.status == "active",
    ).all()
    for plan in care_plans:
        plan.status = "completed"

    db.commit()

    _safe_notify(
        db=db,
        elderly_id=departure.elderly_id,
        target_type="family",
        target_id=departure.elderly_id,
        title="退住审批通过",
        content=notification_content,
        notification_type="bill",
    )

    db.refresh(departure)
    return departure


def process_payment(db: Session, bill_id: int, payment_method: str, use_prepaid: bool = True):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        return None

    if bill.payment_status == "paid":
        return bill

    prepaid_deduction_amount = 0.0
    if use_prepaid and bill.payable_amount > 0:
        prepaid_account = db.query(PrepaidAccount).filter(
            PrepaidAccount.elderly_id == bill.elderly_id
        ).first()
        if prepaid_account and prepaid_account.balance > 0:
            prepaid_deduction_amount = min(prepaid_account.balance, bill.payable_amount)
            prepaid_account.balance -= prepaid_deduction_amount
            bill.prepaid_deduction += prepaid_deduction_amount
            bill.payable_amount = round(bill.payable_amount - prepaid_deduction_amount, 2)

            _create_transaction(
                db=db,
                bill_id=bill.id,
                amount=prepaid_deduction_amount,
                transaction_type="prepaid_deduction",
                payment_method="预存抵扣",
                reconciled=True,
            )

    actual_payment_amount = bill.payable_amount
    if actual_payment_amount > 0:
        _create_transaction(
            db=db,
            bill_id=bill.id,
            amount=actual_payment_amount,
            transaction_type="payment",
            payment_method=payment_method,
            reconciled=False,
        )

    bill.payment_method = payment_method
    bill.payment_status = "paid"
    bill.payment_time = datetime.now()
    bill.payable_amount = 0.0

    db.commit()

    _safe_notify(
        db=db,
        elderly_id=bill.elderly_id,
        target_type="family",
        target_id=bill.elderly_id,
        title="费用支付成功",
        content=(
            f"您的账单已支付成功。总金额￥{bill.total_amount:.2f}，"
            f"床位费￥{bill.bed_fee:.2f}，护理费￥{bill.care_fee:.2f}，"
            f"预存抵扣￥{bill.prepaid_deduction:.2f}，实付￥{actual_payment_amount:.2f}。"
        ),
        notification_type="bill",
    )

    db.refresh(bill)
    return bill


def supplementary_payment(db: Session, bill_id: int, amount: float, payment_method: str = "线下支付"):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        return None

    if bill.payment_status == "paid":
        return {"success": False, "message": "账单已结清，无需补缴", "bill_id": bill_id}

    if amount <= 0:
        return {"success": False, "message": "补缴金额必须大于0", "bill_id": bill_id}

    actual_amount = min(amount, bill.payable_amount)

    _create_transaction(
        db=db,
        bill_id=bill.id,
        amount=actual_amount,
        transaction_type="supplementary_payment",
        payment_method=payment_method,
        reconciled=False,
    )

    bill.payable_amount = round(bill.payable_amount - actual_amount, 2)

    if bill.payable_amount <= 0:
        bill.payment_status = "paid"
        bill.payment_method = payment_method
        bill.payment_time = datetime.now()
        bill.payable_amount = 0.0

    db.commit()

    _safe_notify(
        db=db,
        elderly_id=bill.elderly_id,
        target_type="family",
        target_id=bill.elderly_id,
        title="补缴成功" if bill.payment_status == "paid" else "收到补缴款项",
        content=(
            f"已收到补缴￥{actual_amount:.2f}（{payment_method}），"
            f"账单总金额￥{bill.total_amount:.2f}，"
            f"预存抵扣￥{bill.prepaid_deduction:.2f}，"
            f"已付￥{round(bill.total_amount - bill.prepaid_deduction - bill.payable_amount, 2):.2f}，"
            f"{'账单已结清。' if bill.payment_status == 'paid' else f'剩余待付￥{bill.payable_amount:.2f}。'}"
        ),
        notification_type="bill",
    )

    db.refresh(bill)
    return {
        "success": True,
        "bill_id": bill_id,
        "supplementary_amount": actual_amount,
        "payment_method": payment_method,
        "remaining_payable": bill.payable_amount,
        "payment_status": bill.payment_status,
    }


def recharge_prepaid(db: Session, elderly_id: int, amount: float):
    elderly = db.query(Elderly).filter(Elderly.id == elderly_id).first()
    if not elderly:
        return None

    account = db.query(PrepaidAccount).filter(
        PrepaidAccount.elderly_id == elderly_id
    ).first()
    if not account:
        account = PrepaidAccount(elderly_id=elderly_id, balance=0.0)
        db.add(account)
        db.flush()

    account.balance += amount

    txn = Transaction(
        bill_id=None,
        amount=amount,
        transaction_type="prepaid_recharge",
        payment_method="在线充值",
        reference_no=_generate_ref_no("REC"),
        reconciled=True,
        reconciled_at=datetime.now(),
    )
    db.add(txn)

    db.commit()

    _safe_notify(
        db=db,
        elderly_id=elderly_id,
        target_type="family",
        target_id=elderly_id,
        title="预存账户充值成功",
        content=f"您已成功充值￥{amount:.2f}，当前余额￥{account.balance:.2f}。",
        notification_type="bill",
    )

    db.refresh(account)
    return account


def get_bill_detail(db: Session, bill_id: int):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        return None

    transactions = db.query(Transaction).filter(Transaction.bill_id == bill_id).order_by(
        Transaction.transaction_time.asc()
    ).all()

    txn_list = []
    total_prepaid_deduction = 0.0
    total_paid = 0.0
    total_supplementary = 0.0

    for t in transactions:
        entry = {
            "id": t.id,
            "amount": t.amount,
            "transaction_type": t.transaction_type,
            "payment_method": t.payment_method,
            "transaction_time": t.transaction_time.isoformat() if t.transaction_time else None,
            "reference_no": t.reference_no,
            "reconciled": t.reconciled,
        }
        txn_list.append(entry)

        if t.transaction_type == "prepaid_deduction":
            total_prepaid_deduction += t.amount
        elif t.transaction_type == "payment":
            total_paid += t.amount
        elif t.transaction_type == "supplementary_payment":
            total_supplementary += t.amount

    already_paid = round(total_paid + total_supplementary + total_prepaid_deduction, 2)

    return {
        "bill": {
            "id": bill.id,
            "elderly_id": bill.elderly_id,
            "bed_fee": bill.bed_fee,
            "care_fee": bill.care_fee,
            "extra_service_fee": bill.extra_service_fee,
            "total_amount": bill.total_amount,
            "prepaid_deduction": bill.prepaid_deduction,
            "payable_amount": bill.payable_amount,
            "payment_status": bill.payment_status,
            "payment_method": bill.payment_method,
            "payment_time": bill.payment_time.isoformat() if bill.payment_time else None,
            "billing_period_start": bill.billing_period_start.isoformat() if bill.billing_period_start else None,
            "billing_period_end": bill.billing_period_end.isoformat() if bill.billing_period_end else None,
        },
        "breakdown": {
            "bed_fee": bill.bed_fee,
            "care_fee": bill.care_fee,
            "extra_service_fee": bill.extra_service_fee,
            "total_amount": bill.total_amount,
            "prepaid_deduction": round(total_prepaid_deduction, 2),
            "offline_paid": round(total_paid, 2),
            "supplementary_paid": round(total_supplementary, 2),
            "total_already_paid": already_paid,
            "remaining_payable": bill.payable_amount,
        },
        "transactions": txn_list,
    }


def auto_reconcile(db: Session):
    unreconciled = db.query(Transaction).filter(Transaction.reconciled == False).all()
    reconciled_count = 0
    for txn in unreconciled:
        txn.reconciled = True
        txn.reconciled_at = datetime.now()
        reconciled_count += 1

    db.commit()
    return reconciled_count
