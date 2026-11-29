"""Pairing and configuration helpers shared by children and devices."""

import secrets
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session
from .. import models, schemas
from .curfew import current_curfew


PAIRING_CODE_TTL_MINUTES = 10


def generate_pairing_code() -> str:
    """Generate a short-lived, single-use enrollment code."""
    return f"MMT-{secrets.token_hex(6).upper()}"


def _generate_unique_pairing_code(db: Session) -> str:
    for _ in range(100):
        code = generate_pairing_code()

        exists = (
            db.query(models.Device)
            .filter(models.Device.pairing_code == code)
            .first()
        )

        if not exists:
            return code

    raise HTTPException(
        status_code=503,
        detail="Không thể tạo mã ghép nối. Vui lòng thử lại."
    )


def _build_device_config(
    db: Session,
    device: models.Device,
    hwid_fallback: str | None = None
) -> schemas.DeviceConfigResponse:

    child = None

    if device.child_profile_id:
        child = (
            db.query(models.ChildProfile)
            .filter(
                models.ChildProfile.id == device.child_profile_id
            )
            .first()
        )

    curfew = current_curfew(db)

    # Chỉ lấy rule riêng của thiết bị và rule dùng chung.
    rules = (
        db.query(models.AppWebRule)
        .filter(
            or_(
                models.AppWebRule.device_id == device.id,
                models.AppWebRule.device_id.is_(None)
            )
        )
        .order_by(models.AppWebRule.device_id.is_not(None).desc())
        .all()
    )
    by_target = {}
    for rule in rules:
        by_target.setdefault(rule.target_value, rule)
    rules = by_target.values()

    allowed_rules = [
        rule.target_value
        for rule in rules
        if rule.action == "ALLOW"
    ]

    blocked_rules = [
        rule.target_value
        for rule in rules
        if rule.action == "BLOCK"
    ]

    return schemas.DeviceConfigResponse(
        device_hwid=device.device_hwid or hwid_fallback or "",
        device_name=device.device_name,
        child_name=child.name if child else "Chưa gán",
        daily_limit_minutes=(
            child.daily_limit_minutes if child else 120
        ),
        bedtime=curfew.bedtime,
        wakeup_time=curfew.wakeup_time,
        allowed_rules=allowed_rules,
        blocked_rules=blocked_rules,
        anti_tamper_enabled=device.anti_tamper_active,
        content_filter_enabled=device.content_filter_active,
    )


def refresh_pairing_code(db, device):
    device.pairing_code = _generate_unique_pairing_code(db)
    device.pairing_expires_at = (
        datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=PAIRING_CODE_TTL_MINUTES)
    )


def register_child_device(db, child, device_name):
    device = models.Device(
        child_profile_id=child.id,
        device_name=device_name,
        status="PENDING_PAIR",
        is_paired=False,
    )
    refresh_pairing_code(db, device)
    db.add(device)
    return device

