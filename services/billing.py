from datetime import date, datetime
from sqlalchemy.orm import Session
from models import (
    Bill, Transaction, Departure, BedAssignment, Bed,
    Elderly, CarePlan, PrepaidAccount, Notification
)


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


def process_departure(db: Session, departure_id: int, approved_by: str, approved: bool):
    departure = db.query(Departure).filter(Departure.id == departure_id).first()
    if not departure:
        return None

    if approved:
        departure.approval_status = "approved"
        departure.approved_by = approved_by
        departure.approved_at = datetime.now()

        assignment = db.query(BedAssignment).filter(
            BedAssignment.id == departure.bed_assignment_id
        ).first()

        if assignment:
            bed = db.query(Bed).filter(Bed.id == assignment.bed_id).first()

            settlement = calculate_settlement(
                bed_type=bed.bed_type if bed else "双人间",
                disability_level=departure.elderly.disability_level if departure.elderly else 0,
                admission_date=assignment.assigned_at.date(),
                discharge_date=departure.departure_date,
            )

            prepaid_account = db.query(PrepaidAccount).filter(
                PrepaidAccount.elderly_id == departure.elderly_id
            ).first()
            prepaid_balance = prepaid_account.balance if prepaid_account else 0.0
            prepaid_deduction = min(prepaid_balance, settlement["total_amount"])
            payable = round(settlement["total_amount"] - prepaid_deduction, 2)

            bill = Bill(
                elderly_id=departure.elderly_id,
                bed_fee=settlement["bed_fee"],
                care_fee=settlement["care_fee"],
                extra_service_fee=settlement["extra_service_fee"],
                total_amount=settlement["total_amount"],
                prepaid_deduction=prepaid_deduction,
                payable_amount=payable,
                payment_status="unpaid",
                billing_period_start=assignment.assigned_at.date(),
                billing_period_end=departure.departure_date,
            )
            db.add(bill)

            if prepaid_deduction > 0 and prepaid_account:
                prepaid_account.balance -= prepaid_deduction
                txn = Transaction(
                    bill_id=bill.id,
                    amount=prepaid_deduction,
                    transaction_type="prepaid_deduction",
                    payment_method="预存抵扣",
                    reference_no=f"PPD-{datetime.now().strftime('%Y%m%d%H%M%S')}",
                    reconciled=True,
                    reconciled_at=datetime.now(),
                )
                db.add(txn)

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

        notification = Notification(
            elderly_id=departure.elderly_id,
            target_type="elderly",
            target_id=departure.elderly_id,
            title="退住审批通过",
            content=f"您的退住申请已审批通过，结算金额￥{payable:.2f}，请及时缴纳。",
            notification_type="departure",
        )
        db.add(notification)
    else:
        departure.approval_status = "rejected"
        departure.approved_by = approved_by
        departure.approved_at = datetime.now()

    db.commit()
    db.refresh(departure)
    return departure


def process_payment(db: Session, bill_id: int, payment_method: str, prepaid_deduction: float = 0.0):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        return None

    actual_prepaid = min(prepaid_deduction, bill.payable_amount)

    if actual_prepaid > 0:
        prepaid_account = db.query(PrepaidAccount).filter(
            PrepaidAccount.elderly_id == bill.elderly_id
        ).first()
        if prepaid_account and prepaid_account.balance >= actual_prepaid:
            prepaid_account.balance -= actual_prepaid
            bill.prepaid_deduction += actual_prepaid

    bill.payment_method = payment_method
    bill.payment_status = "paid"
    bill.payment_time = datetime.now()
    bill.payable_amount -= actual_prepaid

    txn = Transaction(
        bill_id=bill.id,
        amount=bill.total_amount - bill.prepaid_deduction,
        transaction_type="payment",
        payment_method=payment_method,
        reference_no=f"PAY-{datetime.now().strftime('%Y%m%d%H%M%S')}",
        reconciled=False,
    )
    db.add(txn)

    notification = Notification(
        elderly_id=bill.elderly_id,
        target_type="elderly",
        target_id=bill.elderly_id,
        title="费用支付成功",
        content=f"您的账单已支付成功，金额￥{bill.total_amount - bill.prepaid_deduction:.2f}。",
        notification_type="payment",
    )
    db.add(notification)

    db.commit()
    db.refresh(bill)
    return bill


def auto_reconcile(db: Session):
    unreconciled = db.query(Transaction).filter(Transaction.reconciled == False).all()
    reconciled_count = 0
    for txn in unreconciled:
        txn.reconciled = True
        txn.reconciled_at = datetime.now()
        reconciled_count += 1

    db.commit()
    return reconciled_count
