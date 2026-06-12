from datetime import datetime, date
from io import BytesIO
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
from database import get_db
from models import (
    Facility, Bed, BedAssignment, WaitingQueue,
    CareTask, CarePlan, Nurse, Departure, MonthlyReport, Elderly,
)
from schemas import MonthlyReportOut, ReportQuery
from typing import Optional, List
import calendar
from collections import Counter

router = APIRouter(prefix="/api/reports", tags=["运营报表"])


@router.post("/generate")
def generate_monthly_report(
    facility_id: Optional[int] = None,
    month: Optional[str] = None,
    db: Session = Depends(get_db),
):
    if month is None:
        month = datetime.now().strftime("%Y-%m")

    facilities = db.query(Facility).all()
    if facility_id:
        facilities = [f for f in facilities if f.id == facility_id]

    reports = []
    for fac in facilities:
        total_beds = db.query(Bed).filter(Bed.facility_id == fac.id).count()
        occupied_beds = db.query(Bed).filter(
            Bed.facility_id == fac.id,
            Bed.status.in_(["locked", "occupied"]),
        ).count()
        occupancy_rate = round(occupied_beds / total_beds * 100, 2) if total_beds > 0 else 0.0

        month_start = datetime.strptime(month + "-01", "%Y-%m-%d").date()
        _, last_day = calendar.monthrange(month_start.year, month_start.month)
        month_end = month_start.replace(day=last_day)

        facility_nurse_ids = [n.id for n in db.query(Nurse).filter(Nurse.facility_id == fac.id).all()]
        facility_plan_ids = [p.id for p in db.query(CarePlan).filter(CarePlan.elderly_id.in_(
            db.query(BedAssignment.elderly_id).filter(BedAssignment.status == "active")
        )).all()] if facility_nurse_ids else []

        total_tasks = db.query(CareTask).filter(
            CareTask.nurse_id.in_(facility_nurse_ids),
            CareTask.task_date >= month_start,
            CareTask.task_date <= month_end,
        ).count()

        completed_tasks = db.query(CareTask).filter(
            CareTask.nurse_id.in_(facility_nurse_ids),
            CareTask.task_date >= month_start,
            CareTask.task_date <= month_end,
            CareTask.status == "completed",
        ).count()

        care_compliance_rate = round(completed_tasks / total_tasks * 100, 2) if total_tasks > 0 else 0.0

        allocated_in_month = db.query(WaitingQueue).filter(
            WaitingQueue.status == "allocated",
        ).all()
        allocated_in_month = [
            e for e in allocated_in_month
            if e.updated_at and month_start <= e.updated_at.date() <= month_end
        ]

        waiting_days_list = []
        for entry in allocated_in_month:
            days = (entry.updated_at.date() - entry.joined_at.date()).days
            waiting_days_list.append(days)
        avg_waiting_days = round(sum(waiting_days_list) / len(waiting_days_list), 1) if waiting_days_list else 0.0

        admissions = db.query(BedAssignment).filter(
            BedAssignment.status == "active",
        ).all()
        admissions = sum(
            1 for a in admissions
            if a.assigned_at and month_start <= a.assigned_at.date() <= month_end
        )

        discharges = db.query(Departure).filter(
            Departure.departure_date >= month_start,
            Departure.departure_date <= month_end,
            Departure.approval_status == "approved",
        ).all()

        reason_counter = Counter(d.reason for d in discharges)
        departure_reasons = dict(reason_counter)

        report = MonthlyReport(
            facility_id=fac.id,
            report_month=month,
            occupancy_rate=occupancy_rate,
            care_compliance_rate=care_compliance_rate,
            avg_waiting_days=avg_waiting_days,
            total_admissions=admissions,
            total_discharges=len(discharges),
            departure_reasons=str(departure_reasons),
        )
        db.add(report)
        reports.append(report)

    db.commit()
    return {
        "generated_count": len(reports),
        "month": month,
        "facility_ids": [r.facility_id for r in reports],
    }


@router.get("/", response_model=List[MonthlyReportOut])
def list_reports(
    facility_id: Optional[int] = None,
    start_month: Optional[str] = None,
    end_month: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(MonthlyReport)
    if facility_id:
        query = query.filter(MonthlyReport.facility_id == facility_id)
    if start_month:
        query = query.filter(MonthlyReport.report_month >= start_month)
    if end_month:
        query = query.filter(MonthlyReport.report_month <= end_month)
    return query.order_by(MonthlyReport.report_month.desc()).offset(skip).limit(limit).all()


@router.get("/export")
def export_report_excel(
    facility_id: Optional[int] = None,
    start_month: Optional[str] = None,
    end_month: Optional[str] = None,
    db: Session = Depends(get_db),
):
    from openpyxl import Workbook

    query = db.query(MonthlyReport)
    if facility_id:
        query = query.filter(MonthlyReport.facility_id == facility_id)
    if start_month:
        query = query.filter(MonthlyReport.report_month >= start_month)
    if end_month:
        query = query.filter(MonthlyReport.report_month <= end_month)
    reports = query.order_by(MonthlyReport.report_month.desc()).all()

    wb = Workbook()
    ws = wb.active
    ws.title = "运营报表"

    headers = ["院区ID", "报表月份", "入住率(%)", "护理达标率(%)", "平均轮候天数", "新增入住", "退住人数", "退住原因分布"]
    ws.append(headers)

    for r in reports:
        ws.append([
            r.facility_id,
            r.report_month,
            r.occupancy_rate,
            r.care_compliance_rate,
            r.avg_waiting_days,
            r.total_admissions,
            r.total_discharges,
            r.departure_reasons,
        ])

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"report_{start_month or 'all'}_{end_month or 'all'}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
