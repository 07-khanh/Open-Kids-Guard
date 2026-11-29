"""Legacy children workflows; preserve existing transactions and responses."""

import time
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from .. import models, schemas, security
from ..dependencies import client_device
from . import enrollment
from .realtime import manager


_pin_attempts = {}


def child_response(profile, device=None):
    return schemas.ChildProfileResponse.model_validate(profile).model_copy(
        update={"device": schemas.DeviceResponse.model_validate(device) if device else None}
    )


def get_children(db: Session):
    return [
        child_response(child, device)
        for child, device in db.query(models.ChildProfile, models.Device).outerjoin(
            models.Device, models.Device.child_profile_id == models.ChildProfile.id
        ).order_by(models.ChildProfile.id).all()
    ]


async def create_child(child: schemas.ChildProfileCreate, db: Session):
    name = child.name.strip()
    device_name = child.device_name.strip() if child.device_name is not None else f"Máy của {name}"[:100]
    if not name or not device_name:
        raise HTTPException(422, "Tên trẻ và tên máy không được để trống.")
    profile = models.ChildProfile(
        name=name, avatar=child.avatar or "🧒", age=child.age,
        pin=security.hash_pin(child.pin), daily_limit_minutes=child.daily_limit_minutes,
    )
    try:
        db.add(profile)
        db.flush()
        device = enrollment.register_child_device(db, profile, device_name)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Không thể tạo mã ghép nối. Vui lòng thử lại.") from exc
    await manager.send_to_device("parent_dashboard", {"type": "PROFILES_UPDATED"})
    return child_response(profile, device)


async def renew_child_pairing(child_id: int, db: Session):
    profile = db.get(models.ChildProfile, child_id)
    if not profile:
        raise HTTPException(404, "Không tìm thấy hồ sơ trẻ.")
    device = db.query(models.Device).filter_by(child_profile_id=child_id).first()
    old_hwid = device.device_hwid if device else None
    try:
        if device is None:
            device = enrollment.register_child_device(db, profile, f"Máy của {profile.name}"[:100])
        else:
            device.device_hwid = device.pairing_token = None
            device.is_paired = False
            device.status = "PENDING_PAIR"
            enrollment.refresh_pairing_code(db, device)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Không thể tạo mã ghép nối. Vui lòng thử lại.") from exc
    _pin_attempts.pop(device.id, None)
    if old_hwid:
        await manager.close_device(old_hwid)
    return device


async def delete_child(child_id: int, db: Session):
    profile = db.get(models.ChildProfile, child_id)
    if not profile:
        raise HTTPException(404, "Không tìm thấy hồ sơ trẻ.")
    device = db.query(models.Device).filter_by(child_profile_id=child_id).first()
    hwid = device.device_hwid if device else None
    if device:
        for model in (models.TimeLimit, models.AppWebRule, models.MinimalTelemetryLog, models.ChildRequest, models.DailyApproval):
            db.query(model).filter_by(device_id=device.id).delete()
        db.delete(device)
    db.delete(profile)
    db.commit()
    if device:
        _pin_attempts.pop(device.id, None)
    if hwid:
        await manager.close_device(hwid)
    return {"message": "Đã xóa hồ sơ trẻ và thiết bị liên kết."}


def get_assigned_child(request: Request, db: Session):
    return db.get(models.ChildProfile, request.state.device.child_profile_id)


async def login_child(req: schemas.ChildLoginRequest, request: Request, db: Session):
    device = request.state.device
    if device.child_profile_id != req.child_id:
        raise HTTPException(403, "Hồ sơ này không thuộc thiết bị.")
    profile = db.get(models.ChildProfile, req.child_id)
    now = time.monotonic()
    failures, expires = _pin_attempts.get(device.id, (0, now + 300))
    if now >= expires:
        failures, expires = 0, now + 300
    if failures >= 5:
        raise HTTPException(429, "Sai PIN quá nhiều lần. Vui lòng thử lại sau.")
    if not profile or not security.verify_pin(req.pin, profile.pin):
        _pin_attempts[device.id] = (failures + 1, expires)
        raise HTTPException(401, "PIN không chính xác.")
    _pin_attempts.pop(device.id, None)
    response = JSONResponse({"success": True, "message": "Đăng nhập thành công."})
    response.set_cookie(
        security.CHILD_COOKIE, security.dashboard_session(device), httponly=True,
        samesite="strict", secure=request.url.scheme == "https", max_age=8 * 3600,
    )
    return response


def get_active_child(request: Request, db: Session):
    device = client_device(request)
    return db.get(models.ChildProfile, device.child_profile_id) if device else None
