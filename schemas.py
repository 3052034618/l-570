from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel


class AssessmentCreate(BaseModel):
    elderly_id: int
    daily_living_score: int
    mental_status_score: int
    mobility_score: int
    sensory_score: int
    social_participation_score: int
    income_level: str
    housing_need: str


class AssessmentOut(BaseModel):
    id: int
    elderly_id: int
    daily_living_score: int
    mental_status_score: int
    mobility_score: int
    sensory_score: int
    social_participation_score: int
    income_level: str
    housing_need: str
    composite_score: float
    assessed_at: datetime

    class Config:
        from_attributes = True


class WaitingQueueJoin(BaseModel):
    elderly_id: int
    preferred_bed_type: Optional[str] = None
    preferred_area: Optional[str] = None


class WaitingQueueOut(BaseModel):
    id: int
    elderly_id: int
    composite_score: float
    preferred_bed_type: Optional[str]
    preferred_area: Optional[str]
    status: str
    position: Optional[int]
    joined_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class BedCreate(BaseModel):
    facility_id: int
    room_number: str
    bed_number: str
    bed_type: str
    monthly_fee: float


class BedOut(BaseModel):
    id: int
    facility_id: int
    room_number: str
    bed_number: str
    bed_type: str
    monthly_fee: float
    status: str

    class Config:
        from_attributes = True


class BedMatchResult(BaseModel):
    bed_id: int
    elderly_id: int
    queue_id: int
    bed_type: str
    composite_score: float
    admission_notice: str
    contract_draft: str


class BedAssignmentOut(BaseModel):
    id: int
    elderly_id: int
    bed_id: int
    queue_id: Optional[int]
    admission_notice: Optional[str]
    contract_draft: Optional[str]
    status: str
    assigned_at: datetime

    class Config:
        from_attributes = True


class CarePlanOut(BaseModel):
    id: int
    elderly_id: int
    disability_level: int
    daily_care_items: str
    frequency: str
    special_notes: Optional[str]
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class CareTaskOut(BaseModel):
    id: int
    care_plan_id: int
    nurse_id: Optional[int]
    task_date: date
    task_type: str
    task_description: Optional[str]
    required_count: int
    completed_count: int
    status: str
    executed_at: Optional[datetime]
    notes: Optional[str]

    class Config:
        from_attributes = True


class CareTaskComplete(BaseModel):
    completed_count: int
    notes: Optional[str] = None


class AlertWorkOrderOut(BaseModel):
    id: int
    elderly_id: int
    nurse_id: int
    care_task_id: Optional[int]
    alert_type: str
    description: Optional[str]
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class DepartureCreate(BaseModel):
    elderly_id: int
    bed_assignment_id: int
    reason: str
    reason_detail: Optional[str] = None
    departure_date: date


class DepartureOut(BaseModel):
    id: int
    elderly_id: int
    bed_assignment_id: int
    reason: str
    reason_detail: Optional[str]
    departure_date: date
    approval_status: str
    approved_by: Optional[str]
    approved_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class DepartureApprove(BaseModel):
    approved_by: str
    approved: bool


class BillOut(BaseModel):
    id: int
    elderly_id: int
    bed_fee: float
    care_fee: float
    extra_service_fee: float
    total_amount: float
    prepaid_deduction: float
    payable_amount: float
    payment_status: str
    payment_method: Optional[str]
    payment_time: Optional[datetime]
    billing_period_start: Optional[date]
    billing_period_end: Optional[date]
    created_at: datetime

    class Config:
        from_attributes = True


class PaymentRequest(BaseModel):
    bill_id: int
    payment_method: str
    use_prepaid: bool = True


class PrepaidDeposit(BaseModel):
    elderly_id: int
    amount: float


class NotificationOut(BaseModel):
    id: int
    elderly_id: Optional[int]
    target_type: str
    target_id: Optional[int]
    title: str
    content: str
    notification_type: str
    is_read: bool
    created_at: datetime

    class Config:
        from_attributes = True


class MonthlyReportOut(BaseModel):
    id: int
    facility_id: Optional[int]
    report_month: str
    occupancy_rate: Optional[float]
    care_compliance_rate: Optional[float]
    avg_waiting_days: Optional[float]
    total_admissions: int
    total_discharges: int
    departure_reasons: Optional[str]
    generated_at: datetime

    class Config:
        from_attributes = True


class ReportQuery(BaseModel):
    facility_id: Optional[int] = None
    start_month: Optional[str] = None
    end_month: Optional[str] = None


class FacilityCreate(BaseModel):
    name: str
    area: str
    address: Optional[str] = None
    total_beds: int = 0
    contact_phone: Optional[str] = None


class FacilityOut(BaseModel):
    id: int
    name: str
    area: str
    address: Optional[str]
    total_beds: int
    contact_phone: Optional[str]

    class Config:
        from_attributes = True


class NurseCreate(BaseModel):
    name: str
    phone: Optional[str] = None
    skill_level: Optional[str] = None
    facility_id: int
    shift: Optional[str] = None


class NurseOut(BaseModel):
    id: int
    name: str
    phone: Optional[str]
    skill_level: Optional[str]
    facility_id: int
    shift: Optional[str]
    status: str

    class Config:
        from_attributes = True


class ElderlyCreate(BaseModel):
    name: str
    id_card: str
    gender: str
    birth_date: date
    phone: Optional[str] = None
    address: Optional[str] = None
    emergency_contact: Optional[str] = None
    emergency_phone: Optional[str] = None
    disability_level: int = 0
    monthly_income: float = 0.0
    medical_history: Optional[str] = None


class ElderlyOut(BaseModel):
    id: int
    name: str
    id_card: str
    gender: str
    birth_date: date
    phone: Optional[str]
    address: Optional[str]
    emergency_contact: Optional[str]
    emergency_phone: Optional[str]
    disability_level: int
    monthly_income: float
    medical_history: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class SubscriptionCreate(BaseModel):
    subscriber_type: str
    subscriber_id: int
    elderly_id: Optional[int] = None
    facility_id: Optional[int] = None
    notification_types: str


class SubscriptionOut(BaseModel):
    id: int
    subscriber_type: str
    subscriber_id: int
    elderly_id: Optional[int]
    facility_id: Optional[int]
    notification_types: str
    created_at: datetime

    class Config:
        from_attributes = True
