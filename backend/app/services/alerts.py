"""Legacy alerts workflows; preserve existing transactions and responses."""

from datetime import datetime, timedelta, timezone
from fastapi import Request
from sqlalchemy.orm import Session
from .. import models, schemas
from ..dependencies import client_device
from .realtime import manager


async def log_adult_website_attempt(host, device, db):
    await log_website_alert(host, device, db)


async def log_website_alert(host, device, db):
    category = "ADULT_WEBSITE"
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    alert = db.query(models.AlertLog).filter_by(
        device_id=device.id, target_value=host, category=category
    ).filter(models.AlertLog.timestamp >= now - timedelta(minutes=5)).order_by(
        models.AlertLog.timestamp.desc()
    ).first()
    first_attempt = alert is None
    if first_attempt:
        alert = models.AlertLog(
            device_id=device.id, target_value=host, category=category,
            reason="Tiện ích đã chặn tên miền 18+.", is_web=True, timestamp=now,
        )
        db.add(alert)
    else:
        alert.attempt_count += 1
        alert.timestamp = now
    db.commit()

    profile = db.get(models.ChildProfile, device.child_profile_id)
    await manager.send_to_device("parent_dashboard", {
        "type": "ADULT_WEBSITE_BLOCKED", "domain": host,
        "child_name": profile.name if profile else None,
        "first_attempt": first_attempt,
    })


def get_alerts(db: Session):
    """Lấy danh sách các cảnh báo truy cập gần đây."""
    alerts = db.query(models.AlertLog, models.ChildProfile.name).outerjoin(
        models.Device, models.AlertLog.device_id == models.Device.id
    ).outerjoin(models.ChildProfile, models.Device.child_profile_id == models.ChildProfile.id)
    return [
        schemas.AlertLogResponse.model_validate(alert).model_copy(update={"child_name": name})
        for alert, name in alerts.order_by(models.AlertLog.timestamp.desc()).limit(30)
    ]


async def create_alert(alert: schemas.AlertLogCreate, request: Request, db: Session):
    """Ghi nhận cảnh báo khi trẻ cố tình truy cập web lạ hoặc ứng dụng bị cấm."""
    device = client_device(request)
    new_alert = models.AlertLog(
        device_id=device.id if device else None,
        target_value=alert.target_value.strip(),
        reason=alert.reason.strip(),
        category=alert.category or "UNAPPROVED_ACCESS",
        is_web=alert.is_web
    )
    db.add(new_alert)
    db.commit()
    db.refresh(new_alert)

    # Báo động tức thì tới toàn bộ phụ huynh qua WebSocket
    await manager.send_to_device("parent_dashboard", {
        "type": "UNAPPROVED_ATTEMPT",
        "app_name": alert.target_value,
        "category": new_alert.category,
        "message": f"Con vừa cố truy cập: '{alert.target_value}'. Lý do chặn: {alert.reason}",
        "timestamp": new_alert.timestamp.isoformat()
    })
    return new_alert


def delete_alert(alert_id: int, db: Session):
    """Xóa một thông báo cảnh báo."""
    a = db.query(models.AlertLog).filter(models.AlertLog.id == alert_id).first()
    if a:
        db.delete(a)
        db.commit()
    return {"message": "Đã xóa cảnh báo"}


def clear_all_alerts(db: Session):
    """Xóa tất cả thông báo cảnh báo."""
    db.query(models.AlertLog).delete()
    db.commit()
    return {"message": "Đã xóa sạch tất cả cảnh báo"}
