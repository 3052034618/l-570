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


def _get_month_bounds(month_str: str):
    month_start = datetime.strptime(month_str + "-01", "%Y-%m-%d").date()
    _, last_day = calendar.monthrange(month_start.year, month_start.month)
    month_end = month_start.replace(day=last_day)
    return month_start, month_end


def _get_facility_admissions(db: Session, facility_id: int, month_start: date, month_end: date) -> int:
    assignments = db.query(BedAssignment).join(
        Bed, BedAssignment.bed_id == Bed.id
    ).filter(
        Bed.facility_id == facility_id,
    ).all()
    count = 0
    for a in assignments:
        if a.assigned_at and month_start <= a.assigned_at.date() <= month_end:
            count += 1
    return count


def _get_facility_discharges(db: Session, facility_id: int, month_start: date, month_end: date) -> list:
    departures = db.query(Departure).join(
        BedAssignment, Departure.bed_assignment_id == BedAssignment.id
    ).join(
        Bed, BedAssignment.bed_id == Bed.id
    ).filter(
        Bed.facility_id == facility_id,
        Departure.departure_date >= month_start,
        Departure.departure_date <= month_end,
        Departure.approval_status == "approved",
    ).all()
    return departures


def _get_facility_avg_waiting_days(db: Session, facility_id: int, month_start: date, month_end: date) -> float:
    assignments = db.query(BedAssignment).join(
        Bed, BedAssignment.bed_id == Bed.id
    ).filter(
        Bed.facility_id == facility_id,
        BedAssignment.queue_id.isnot(None),
    ).all()

    waiting_days_list = []
    for assignment in assignments:
        if not (assignment.assigned_at and month_start <= assignment.assigned_at.date() <= month_end):
            continue
        if assignment.queue_id:
            queue_entry = db.query(WaitingQueue).filter(
                WaitingQueue.id == assignment.queue_id
            ).first()
            if queue_entry and queue_entry.joined_at and assignment.assigned_at:
                days = (assignment.assigned_at.date() - queue_entry.joined_at.date()).days
                waiting_days_list.append(days)

    return round(sum(waiting_days_list) / len(waiting_days_list), 1) if waiting_days_list else 0.0


def generate_single_facility_report(db: Session, facility_id: int, month: str) -> MonthlyReport:
    fac = db.query(Facility).filter(Facility.id == facility_id).first()
    if not fac:
        return None

    month_start, month_end = _get_month_bounds(month)

    total_beds = db.query(Bed).filter(Bed.facility_id == facility_id).count()
    occupied_beds = db.query(Bed).filter(
        Bed.facility_id == facility_id,
        Bed.status.in_(["locked", "occupied", "active"]),
    ).count()
    occupied_beds += db.query(BedAssignment).join(
        Bed, BedAssignment.bed_id == Bed.id
    ).filter(
        Bed.facility_id == facility_id,
        BedAssignment.status == "active",
    ).count()
    occupancy_rate = round(occupied_beds / total_beds * 100, 2) if total_beds > 0 else 0.0

    facility_nurse_ids = [n.id for n in db.query(Nurse).filter(Nurse.facility_id == facility_id).all()]

    total_tasks = db.query(CareTask).filter(
        CareTask.nurse_id.in_(facility_nurse_ids),
        CareTask.task_date >= month_start,
        CareTask.task_date <= month_end,
    ).count() if facility_nurse_ids else 0

    completed_tasks = db.query(CareTask).filter(
        CareTask.nurse_id.in_(facility_nurse_ids),
        CareTask.task_date >= month_start,
        CareTask.task_date <= month_end,
        CareTask.status == "completed",
    ).count() if facility_nurse_ids else 0

    care_compliance_rate = round(completed_tasks / total_tasks * 100, 2) if total_tasks > 0 else 0.0

    avg_waiting_days = _get_facility_avg_waiting_days(db, facility_id, month_start, month_end)

    total_admissions = _get_facility_admissions(db, facility_id, month_start, month_end)

    discharges = _get_facility_discharges(db, facility_id, month_start, month_end)
    reason_counter = Counter(d.reason for d in discharges)
    departure_reasons = dict(reason_counter)

    report = MonthlyReport(
        facility_id=facility_id,
        report_month=month,
        occupancy_rate=occupancy_rate,
        care_compliance_rate=care_compliance_rate,
        avg_waiting_days=avg_waiting_days,
        total_admissions=total_admissions,
        total_discharges=len(discharges),
        departure_reasons=str(departure_reasons),
    )
    db.add(report)
    return report


@router.post("/generate")
def generate_monthly_report(
    facility_id: Optional[int] = None,
    month: Optional[str] = None,
    db: Session = Depends(get_db),
):
    if month is None:
        month = datetime.now().strftime("%Y-%m")

    if facility_id:
        facilities = [facility_id]
    else:
        facilities = [f.id for f in db.query(Facility).all()]

    reports = []
    for fid in facilities:
        report = generate_single_facility_report(db, fid, month)
        if report:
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
    reports = query.order_by(MonthlyReport.report_month.desc(), MonthlyReport.facility_id).all()

    wb = Workbook()
    ws = wb.active
    ws.title = "运营报表"

    facility_name_map = {}
    for f in db.query(Facility).all():
        facility_name_map[f.id] = f.name

    headers = [
        "院区ID", "院区名称", "报表月份", "入住率(%)", "护理达标率(%)",
        "平均轮候天数", "新增入住", "退住人数", "退住原因分布"
    ]
    ws.append(headers)

    for r in reports:
        ws.append([
            r.facility_id,
            facility_name_map.get(r.facility_id, "未知"),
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

    fname_facility = f"facility_{facility_id}" if facility_id else "all_facilities"
    fname_range = f"{start_month or 'all'}_to_{end_month or 'all'}"
    filename = f"report_{fname_facility}_{fname_range}.xlsx"

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
