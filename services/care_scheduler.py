from datetime import date, timedelta
from sqlalchemy.orm import Session
from models import CarePlan, CareTask, Nurse, AlertWorkOrder, Notification


CARE_TEMPLATES = {
    0: {"items": "日常健康监测,用药提醒,餐饮协助", "frequency": "每日1次"},
    1: {"items": "日常健康监测,用药提醒,餐饮协助,如厕协助,洗浴协助", "frequency": "每日2次"},
    2: {"items": "日常健康监测,用药管理,餐饮护理,如厕护理,洗浴护理,体位转换,康复训练", "frequency": "每日3次"},
    3: {"items": "24小时监护,用药管理,鼻饲护理,压疮预防,体位转换,康复训练,心理慰藉,紧急呼叫响应", "frequency": "每日4次"},
}

SPECIAL_CARE_MAP = {
    "高血压": "血压监测,低盐饮食管理",
    "糖尿病": "血糖监测,饮食控制,足部护理",
    "心脏病": "心电监护,活动量控制",
    "脑卒中": "肢体康复训练,吞咽功能训练",
    "骨折": "体位护理,康复训练",
    "阿尔茨海默病": "认知训练,防走失监护",
    "帕金森病": "步态训练,防跌倒护理",
}


def generate_care_plan(db: Session, elderly_id: int, disability_level: int, medical_history: str = ""):
    template = CARE_TEMPLATES.get(disability_level, CARE_TEMPLATES[0])
    items = template["items"]
    frequency = template["frequency"]

    special_notes_list = []
    if medical_history:
        for disease, care in SPECIAL_CARE_MAP.items():
            if disease in medical_history:
                special_notes_list.append(f"{disease}：{care}")
                items += f",{care}"

    special_notes = "；".join(special_notes_list) if special_notes_list else None

    plan = CarePlan(
        elderly_id=elderly_id,
        disability_level=disability_level,
        daily_care_items=items,
        frequency=frequency,
        special_notes=special_notes,
        status="active",
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


def assign_daily_tasks(db: Session, facility_id: int, target_date: date = None):
    if target_date is None:
        target_date = date.today()

    active_plans = db.query(CarePlan).filter(CarePlan.status == "active").all()
    on_duty_nurses = db.query(Nurse).filter(
        Nurse.facility_id == facility_id,
        Nurse.status == "on_duty",
    ).all()

    if not on_duty_nurses:
        return []

    created_tasks = []
    nurse_idx = 0

    for plan in active_plans:
        existing = db.query(CareTask).filter(
            CareTask.care_plan_id == plan.id,
            CareTask.task_date == target_date,
        ).first()
        if existing:
            continue

        freq_map = {"每日1次": 1, "每日2次": 2, "每日3次": 3, "每日4次": 4}
        required = freq_map.get(plan.frequency, 1)

        items = plan.daily_care_items.split(",")
        for i, item in enumerate(items):
            nurse = on_duty_nurses[nurse_idx % len(on_duty_nurses)]
            nurse_idx += 1

            task = CareTask(
                care_plan_id=plan.id,
                nurse_id=nurse.id,
                task_date=target_date,
                task_type=item.strip(),
                task_description=f"执行{item.strip()}护理项目",
                required_count=required,
                completed_count=0,
                status="pending",
            )
            db.add(task)
            created_tasks.append(task)

    db.commit()
    return created_tasks


def check_incomplete_care(db: Session, check_date: date = None):
    if check_date is None:
        check_date = date.today()

    yesterday = check_date - timedelta(days=1)
    day_before = check_date - timedelta(days=2)

    alerts_created = []

    tasks_yesterday = db.query(CareTask).filter(
        CareTask.task_date == yesterday,
        CareTask.completed_count < CareTask.required_count,
    ).all()

    for task_y in tasks_yesterday:
        task_dby = db.query(CareTask).filter(
            CareTask.care_plan_id == task_y.care_plan_id,
            CareTask.nurse_id == task_y.nurse_id,
            CareTask.task_date == day_before,
        ).first()

        if task_dby and task_dby.completed_count < task_dby.required_count:
            existing_alert = db.query(AlertWorkOrder).filter(
                AlertWorkOrder.nurse_id == task_y.nurse_id,
                AlertWorkOrder.elderly_id == task_y.care_plan.elderly_id,
                AlertWorkOrder.status == "pending",
            ).first()

            if not existing_alert:
                alert = AlertWorkOrder(
                    elderly_id=task_y.care_plan.elderly_id,
                    nurse_id=task_y.nurse_id,
                    care_task_id=task_y.id,
                    alert_type="care_incomplete",
                    description=f"护工{task_y.nurse.name}连续两日未完成{task_y.task_type}护理，"
                                f"前日完成{task_dby.completed_count}/{task_dby.required_count}，"
                                f"昨日完成{task_y.completed_count}/{task_y.required_count}",
                    status="pending",
                )
                db.add(alert)

                notification = Notification(
                    target_type="supervisor",
                    target_id=task_y.nurse.facility_id,
                    title="护理未完成预警",
                    content=f"护工{task_y.nurse.name}连续两日未完成{task_y.task_type}护理任务，请及时处理。",
                    notification_type="care_alert",
                )
                db.add(notification)
                alerts_created.append(alert)

    db.commit()
    return alerts_created
