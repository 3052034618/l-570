from datetime import date, datetime
from sqlalchemy import Column, Integer, String, Float, Date, DateTime, Boolean, Text, ForeignKey, Enum as SAEnum
from sqlalchemy.orm import relationship
from database import Base


class Elderly(Base):
    __tablename__ = "elderly"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), nullable=False)
    id_card = Column(String(18), unique=True, nullable=False)
    gender = Column(String(4), nullable=False)
    birth_date = Column(Date, nullable=False)
    phone = Column(String(20))
    address = Column(String(200))
    emergency_contact = Column(String(50))
    emergency_phone = Column(String(20))
    disability_level = Column(Integer, default=0)
    monthly_income = Column(Float, default=0.0)
    medical_history = Column(Text)
    created_at = Column(DateTime, default=datetime.now)

    assessments = relationship("Assessment", back_populates="elderly")
    queue_entries = relationship("WaitingQueue", back_populates="elderly")
    bed_assignments = relationship("BedAssignment", back_populates="elderly")
    care_plans = relationship("CarePlan", back_populates="elderly")
    bills = relationship("Bill", back_populates="elderly")
    notifications = relationship("Notification", back_populates="elderly")


class Assessment(Base):
    __tablename__ = "assessments"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    daily_living_score = Column(Integer, nullable=False)
    mental_status_score = Column(Integer, nullable=False)
    mobility_score = Column(Integer, nullable=False)
    sensory_score = Column(Integer, nullable=False)
    social_participation_score = Column(Integer, nullable=False)
    income_level = Column(String(20), nullable=False)
    housing_need = Column(String(20), nullable=False)
    composite_score = Column(Float, nullable=False)
    assessed_at = Column(DateTime, default=datetime.now)

    elderly = relationship("Elderly", back_populates="assessments")


class WaitingQueue(Base):
    __tablename__ = "waiting_queue"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    composite_score = Column(Float, nullable=False)
    preferred_bed_type = Column(String(20))
    preferred_area = Column(String(50))
    status = Column(String(20), default="waiting")
    position = Column(Integer)
    joined_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    elderly = relationship("Elderly", back_populates="queue_entries")


class Facility(Base):
    __tablename__ = "facilities"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    area = Column(String(50), nullable=False)
    address = Column(String(200))
    total_beds = Column(Integer, default=0)
    contact_phone = Column(String(20))

    beds = relationship("Bed", back_populates="facility")
    nurses = relationship("Nurse", back_populates="facility")


class Bed(Base):
    __tablename__ = "beds"

    id = Column(Integer, primary_key=True, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    room_number = Column(String(20), nullable=False)
    bed_number = Column(String(20), nullable=False)
    bed_type = Column(String(20), nullable=False)
    monthly_fee = Column(Float, default=0.0)
    status = Column(String(20), default="available")
    created_at = Column(DateTime, default=datetime.now)

    facility = relationship("Facility", back_populates="beds")
    assignments = relationship("BedAssignment", back_populates="bed")


class BedAssignment(Base):
    __tablename__ = "bed_assignments"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    bed_id = Column(Integer, ForeignKey("beds.id"), nullable=False)
    queue_id = Column(Integer, ForeignKey("waiting_queue.id"))
    admission_notice = Column(Text)
    contract_draft = Column(Text)
    status = Column(String(20), default="active")
    assigned_at = Column(DateTime, default=datetime.now)
    discharged_at = Column(DateTime)

    elderly = relationship("Elderly", back_populates="bed_assignments")
    bed = relationship("Bed", back_populates="assignments")


class Nurse(Base):
    __tablename__ = "nurses"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), nullable=False)
    phone = Column(String(20))
    skill_level = Column(String(20))
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    shift = Column(String(20))
    status = Column(String(20), default="on_duty")

    facility = relationship("Facility", back_populates="nurses")
    care_tasks = relationship("CareTask", back_populates="nurse")


class CarePlan(Base):
    __tablename__ = "care_plans"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    disability_level = Column(Integer, nullable=False)
    daily_care_items = Column(Text, nullable=False)
    frequency = Column(String(50), nullable=False)
    special_notes = Column(Text)
    status = Column(String(20), default="active")
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    elderly = relationship("Elderly", back_populates="care_plans")
    tasks = relationship("CareTask", back_populates="care_plan")


class CareTask(Base):
    __tablename__ = "care_tasks"

    id = Column(Integer, primary_key=True, index=True)
    care_plan_id = Column(Integer, ForeignKey("care_plans.id"), nullable=False)
    nurse_id = Column(Integer, ForeignKey("nurses.id"))
    task_date = Column(Date, nullable=False)
    task_type = Column(String(50), nullable=False)
    task_description = Column(Text)
    required_count = Column(Integer, default=1)
    completed_count = Column(Integer, default=0)
    status = Column(String(20), default="pending")
    executed_at = Column(DateTime)
    notes = Column(Text)

    care_plan = relationship("CarePlan", back_populates="tasks")
    nurse = relationship("Nurse", back_populates="care_tasks")


class AlertWorkOrder(Base):
    __tablename__ = "alert_work_orders"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    nurse_id = Column(Integer, ForeignKey("nurses.id"), nullable=False)
    care_task_id = Column(Integer, ForeignKey("care_tasks.id"))
    alert_type = Column(String(50), nullable=False)
    description = Column(Text)
    status = Column(String(20), default="pending")
    created_at = Column(DateTime, default=datetime.now)
    resolved_at = Column(DateTime)


class Bill(Base):
    __tablename__ = "bills"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    bed_fee = Column(Float, default=0.0)
    care_fee = Column(Float, default=0.0)
    extra_service_fee = Column(Float, default=0.0)
    total_amount = Column(Float, default=0.0)
    prepaid_deduction = Column(Float, default=0.0)
    payable_amount = Column(Float, default=0.0)
    payment_status = Column(String(20), default="unpaid")
    payment_method = Column(String(20))
    payment_time = Column(DateTime)
    billing_period_start = Column(Date)
    billing_period_end = Column(Date)
    created_at = Column(DateTime, default=datetime.now)

    elderly = relationship("Elderly", back_populates="bills")
    transactions = relationship("Transaction", back_populates="bill")


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    bill_id = Column(Integer, ForeignKey("bills.id"), nullable=True)
    amount = Column(Float, nullable=False)
    transaction_type = Column(String(20), nullable=False)
    payment_method = Column(String(20))
    transaction_time = Column(DateTime, default=datetime.now)
    reference_no = Column(String(50))
    reconciled = Column(Boolean, default=False)
    reconciled_at = Column(DateTime)


    bill = relationship("Bill", back_populates="transactions")


class Departure(Base):
    __tablename__ = "departures"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    bed_assignment_id = Column(Integer, ForeignKey("bed_assignments.id"), nullable=False)
    reason = Column(String(50), nullable=False)
    reason_detail = Column(Text)
    departure_date = Column(Date, nullable=False)
    approval_status = Column(String(20), default="pending")
    approved_by = Column(String(50))
    approved_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.now)


class PrepaidAccount(Base):
    __tablename__ = "prepaid_accounts"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=False)
    balance = Column(Float, default=0.0)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    elderly_id = Column(Integer, ForeignKey("elderly.id"))
    target_type = Column(String(20), nullable=False)
    target_id = Column(Integer)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    notification_type = Column(String(50), nullable=False)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.now)

    elderly = relationship("Elderly", back_populates="notifications")


class MonthlyReport(Base):
    __tablename__ = "monthly_reports"

    id = Column(Integer, primary_key=True, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"))
    report_month = Column(String(7), nullable=False)
    occupancy_rate = Column(Float)
    care_compliance_rate = Column(Float)
    avg_waiting_days = Column(Float)
    total_admissions = Column(Integer, default=0)
    total_discharges = Column(Integer, default=0)
    departure_reasons = Column(Text)
    generated_at = Column(DateTime, default=datetime.now)


class NotificationSubscription(Base):
    __tablename__ = "notification_subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    subscriber_type = Column(String(20), nullable=False)
    subscriber_id = Column(Integer, nullable=False)
    elderly_id = Column(Integer, ForeignKey("elderly.id"), nullable=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=True)
    notification_types = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.now)
