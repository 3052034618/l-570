from sqlalchemy.orm import Session
from models import Bed, WaitingQueue, BedAssignment, Elderly, Notification
from datetime import datetime


def match_best_bed(db: Session, elderly_id: int, queue_id: int, composite_score: float, preferred_bed_type: str = None):
    query = db.query(Bed).filter(Bed.status == "available")
    if preferred_bed_type:
        query = query.filter(Bed.bed_type == preferred_bed_type)
    available_beds = query.order_by(Bed.monthly_fee.desc()).all()

    if not available_beds and preferred_bed_type:
        available_beds = db.query(Bed).filter(Bed.status == "available").order_by(Bed.monthly_fee.desc()).all()

    if not available_beds:
        return None

    best_bed = available_beds[0]

    elderly = db.query(Elderly).filter(Elderly.id == elderly_id).first()

    best_bed.status = "locked"

    admission_notice = (
        f"入住通知书\n\n"
        f"尊敬的{elderly.name}：\n"
        f"经审核，您已被分配至{best_bed.bed_type}，房间号{best_bed.room_number}，床位号{best_bed.bed_number}。\n"
        f"综合评分：{composite_score}分\n"
        f"请于收到本通知后7日内办理入住手续。\n"
        f"通知书编号：AN-{datetime.now().strftime('%Y%m%d')}-{queue_id:04d}\n"
        f"签发日期：{datetime.now().strftime('%Y年%m月%d日')}"
    )

    contract_draft = (
        f"养老服务合同（草稿）\n\n"
        f"甲方（服务机构）：智慧养老院\n"
        f"乙方（入住老人）：{elderly.name}\n"
        f"身份证号：{elderly.id_card}\n\n"
        f"一、服务内容\n"
        f"1. 床位类型：{best_bed.bed_type}\n"
        f"2. 房间号：{best_bed.room_number}，床位号：{best_bed.bed_number}\n"
        f"3. 床位月费：￥{best_bed.monthly_fee:.2f}\n\n"
        f"二、双方权利与义务\n"
        f"1. 甲方应按照国家标准提供养老服务\n"
        f"2. 乙方应按时缴纳相关费用\n"
        f"3. 具体条款以正式签订合同为准\n\n"
        f"合同编号：CT-{datetime.now().strftime('%Y%m%d')}-{queue_id:04d}\n"
        f"草拟日期：{datetime.now().strftime('%Y年%m月%d日')}"
    )

    assignment = BedAssignment(
        elderly_id=elderly_id,
        bed_id=best_bed.id,
        queue_id=queue_id,
        admission_notice=admission_notice,
        contract_draft=contract_draft,
        status="active",
        assigned_at=datetime.now(),
    )
    db.add(assignment)

    queue_entry = db.query(WaitingQueue).filter(WaitingQueue.id == queue_id).first()
    if queue_entry:
        queue_entry.status = "allocated"

    notification = Notification(
        elderly_id=elderly_id,
        target_type="elderly",
        target_id=elderly_id,
        title="床位分配通知",
        content=f"您已成功分配{best_bed.bed_type}（房间{best_bed.room_number}，床位{best_bed.bed_number}），请及时办理入住手续。",
        notification_type="bed_allocation",
    )
    db.add(notification)

    db.commit()
    db.refresh(assignment)
    return assignment
