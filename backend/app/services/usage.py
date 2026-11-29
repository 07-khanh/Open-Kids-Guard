"""Legacy usage workflows; preserve existing transactions and responses."""

from fastapi import Request
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from .. import models, schemas
from ..dependencies import client_device
from . import curfew
from .classification import extract_target_name, is_system_process


def owned_rows(query, model, device):
    return query.filter(model.device_id == device.id) if device else query


def todays_usage(db, device, query, timezone_name=None):
    cutoff = curfew.usage_day_start(timezone_name or curfew.household_timezone(db))
    return owned_rows(query, models.MinimalTelemetryLog, device).filter(
        models.MinimalTelemetryLog.timestamp >= cutoff
    )


def web_usage_seconds(db, device, timezone_name=None):
    logs = todays_usage(db, device, db.query(
        models.MinimalTelemetryLog.app_name, func.sum(models.MinimalTelemetryLog.duration_seconds)
    ), timezone_name).group_by(models.MinimalTelemetryLog.app_name)
    return dict(logs.all())


def receive_telemetry(data: schemas.TelemetryCreate, request: Request, db: Session):
    """Nhận siêu dữ liệu thời lượng hoạt động từ Agent hoặc Web tracker."""
    clean_target = extract_target_name(data.app_name) or data.app_name
    if is_system_process(clean_target):
        return {"status": "ignored", "message": "Tiến trình hệ thống bị bỏ qua."}
        
    device = client_device(request)
    db_log = models.MinimalTelemetryLog(
        device_id=device.id if device else None,
        app_name=clean_target,
        domain=data.domain,
        duration_seconds=data.duration_seconds
    )
    db.add(db_log)
    db.flush()

    # Đồng bộ used_minutes cho quy tắc (nếu có)
    if not device:  # Keep the legacy aggregate counter for parent-originated telemetry.
        total = db.query(func.sum(models.MinimalTelemetryLog.duration_seconds))
        target_total_sec = todays_usage(db, device, total).filter(
            models.MinimalTelemetryLog.app_name == clean_target
        ).scalar() or 0
        matched_rule = db.query(models.AppWebRule).filter_by(target_value=clean_target).first()
        if matched_rule:
            matched_rule.used_minutes = target_total_sec // 60
    db.commit()

    return {"status": "success", "message": "Telemetry logged safely.", "target": clean_target}
