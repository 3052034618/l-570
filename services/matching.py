from sqlalchemy.orm import Session
from models import Bed, WaitingQueue, BedAssignment, Elderly
from services.notification_manager import create_notification_sync
from datetime import datetime


def _recalculate_positions(db: Session):
    entries = db.query(WaitingQueue).filter(
        WaitingQueue.status == "waiting"
    ).order_by(WaitingQueue.composite_score.desc(), WaitingQueue.joined_at.asc()).all()
    for idx, entry in enumerate(entries, 1):
        entry.position = idx


def _find_bed_for_entry(db: Session, entry: WaitingQueue) -> Bed:
    query = db.query(Bed).filter(Bed.status == "available")
    if entry.preferred_bed_type:
        preferred_beds = query.filter(Bed.bed_type == entry.preferred_bed_type).all()
        if preferred_beds:
            return preferred_beds[0]
    all_beds = query.all()
    return all_beds[0] if all_beds else None


def _generate_admission_notice(elderly: Elderly, bed: Bed, queue_id: int, composite_score: float) -> str:
    return (
        f"入住通知书\n\n"
        f"尊敬的{elderly.name}：\n"
        f"经审核，您已被分配至{bed.bed_type}，房间号{bed.room_number}，床位号{bed.bed_number}。\n"
        f"综合评分：{composite_score}分\n"
        f"请于收到本通知后7日内办理入住手续。\n"
        f"通知书编号：AN-{datetime.now().strftime('%Y%m%d')}-{queue_id:04d}\n"
        f"签发日期：{datetime.now().strftime('%Y年%m月%d日')}"
    )


def _generate_contract_draft(elderly: Elderly, bed: Bed, queue_id: int) -> str:
    return (
        f"养老服务合同（草稿）\n\n"
        f"甲方（服务机构）：智慧养老院\n"
        f"乙方（入住老人）：{elderly.name}\n"
        f"身份证号：{elderly.id_card}\n\n"
        f"一、服务内容\n"
        f"1. 床位类型：{bed.bed_type}\n"
        f"2. 房间号：{bed.room_number}，床位号：{bed.bed_number}\n"
        f"3. 床位月费：￥{bed.monthly_fee:.2f}\n\n"
        f"二、双方权利与义务\n"
        f"1. 甲方应按照国家标准提供养老服务\n"
        f"2. 乙方应按时缴纳相关费用\n"
        f"3. 具体条款以正式签订合同为准\n\n"
        f"合同编号：CT-{datetime.now().strftime('%Y%m%d')}-{queue_id:04d}\n"
        f"草拟日期：{datetime.now().strftime('%Y年%m月%d日')}"
    )


def match_next_bed(db: Session, bed_type: str = None) -> BedAssignment:
    waiting_entries = db.query(WaitingQueue).filter(
        WaitingQueue.status == "waiting"
    ).order_by(
        WaitingQueue.composite_score.desc(),
        WaitingQueue.joined_at.asc(),
    ).all()

    if not waiting_entries:
        return None

    matched_entry = None
    matched_bed = None

    for entry in waiting_entries:
        query = db.query(Bed).filter(Bed.status == "available")
        if bed_type:
            query = query.filter(Bed.bed_type == bed_type)
        if entry.preferred_bed_type and not bed_type:
            query = query.filter(Bed.bed_type == entry.preferred_bed_type)

        beds = query.all()
        if beds:
            matched_entry = entry
            matched_bed = beds[0]
            break

    if not matched_entry:
        if bed_type:
            return None
        for entry in waiting_entries:
            beds = db.query(Bed).filter(Bed.status == "available").all()
            if beds:
                matched_entry = entry
                matched_bed = beds[0]
                break

    if not matched_entry or not matched_bed:
        return None

    elderly = db.query(Elderly).filter(Elderly.id == matched_entry.elderly_id).first()

    matched_bed.status = "locked"

    admission_notice = _generate_admission_notice(elderly, matched_bed, matched_entry.id, matched_entry.composite_score)
    contract_draft = _generate_contract_draft(elderly, matched_bed, matched_entry.id)

    assignment = BedAssignment(
        elderly_id=matched_entry.elderly_id,
        bed_id=matched_bed.id,
        queue_id=matched_entry.id,
        admission_notice=admission_notice,
        contract_draft=contract_draft,
        status="active",
        assigned_at=datetime.now(),
    )
    db.add(assignment)

    matched_entry.status = "allocated"
    matched_entry.updated_at = datetime.now()

    _recalculate_positions(db)

    create_notification_sync(
        db=db,
        elderly_id=matched_entry.elderly_id,
        target_type="elderly",
        target_id=matched_entry.elderly_id,
        title="床位分配通知",
        content=f"您已成功分配{matched_bed.bed_type}（房间{matched_bed.room_number}，床位{matched_bed.bed_number}），请及时办理入住手续。",
        notification_type="bed_allocation",
    )

    db.commit()
    db.refresh(assignment)
    return assignment


def match_all_available_beds(db: Session) -> list:
    results = []
    while True:
        assignment = match_next_bed(db=db)
        if assignment:
            results.append({
                "elderly_id": assignment.elderly_id,
                "bed_id": assignment.bed_id,
                "composite_score": assignment.queue_entry.composite_score if hasattr(assignment, 'queue_entry') else None,
            })
        else:
            break
    return results
