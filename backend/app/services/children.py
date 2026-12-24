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


# v1 PIN state lives in SQLite, separate from the legacy in-memory flow above.
def set_device_pin(db, device, pin, *, pin_hash=None, account_password_hash=None):
    import secrets
    from .. import core_models as m
    from . import core_auth as auth
    record = db.get(m.ChildPIN, device.id)
    if record is None:
        record = m.ChildPIN(device_id=device.id)
        db.add(record)
    record.pin_hash = pin_hash if pin_hash is not None else auth.PASSWORD.hash(pin)
    record.failures, record.locked_until = 0, 0
    # A child-view principal contains no usable password. PINs are per device.
    account = db.query(m.Account).filter_by(role='child-view', child_id=device.child_id,
                                           parent_id=device.parent_id).first()
    if account is None:
        pw_hash = account_password_hash if account_password_hash is not None else auth.hash_password(secrets.token_urlsafe(32))
        db.add(m.Account(username='child-' + device.child_id, role='child-view',
            child_id=device.child_id, parent_id=device.parent_id,
            password_hash=pw_hash))
    revoke_child_access(db, device.id)


def revoke_child_access(db, device_id):
    from .. import core_models as m
    db.query(m.Session).filter_by(device_id=device_id).delete()
    db.query(m.ExtensionCredential).filter_by(device_id=device_id).delete()
    db.query(m.ChildPIN).filter_by(device_id=device_id).update({'failures': 0, 'locked_until': 0})


def login_device_pin(db, device_id, pin, ip):
    import secrets
    from sqlalchemy import text
    from .. import core_models as m
    from . import core_auth as auth

    # Phase 1: short BEGIN IMMEDIATE to enforce IP rate limit and lockout state.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        instant = auth.now()
        auth.limit_login_ip(db, ip)
        device = db.query(m.Device).filter_by(id=str(device_id), revoked=0).first()
        record = db.get(m.ChildPIN, str(device_id)) if device else None
        if record and record.locked_until > instant:
            db.commit()
            raise HTTPException(429, 'PIN temporarily locked')
        target_hash = record.pin_hash if record else auth.DUMMY_HASH
        db.commit()
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise

    # Phase 2: CPU/memory-intensive Argon2id verification OUTSIDE SQLite write lock.
    valid = auth.PASSWORD.verify(pin, target_hash)

    # Phase 3: short BEGIN IMMEDIATE to record failure/lockout or create session.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        instant = auth.now()
        device = db.query(m.Device).filter_by(id=str(device_id), revoked=0).first()
        record = db.get(m.ChildPIN, str(device_id)) if device else None
        if record and record.locked_until > instant:
            db.commit()
            raise HTTPException(429, 'PIN temporarily locked')
        account = db.query(m.Account).filter_by(role='child-view', child_id=device.child_id,
            parent_id=device.parent_id).first() if device else None
        if not valid or record is None or account is None:
            if record:
                if record.locked_until:
                    record.failures, record.locked_until = 0, 0
                record.failures += 1
                if record.failures >= 5:
                    record.locked_until = instant + 900
            db.commit()
            raise HTTPException(401, 'Invalid device or PIN')
        record.failures, record.locked_until = 0, 0
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        db.add(m.Session(digest=auth.digest(token), csrf_digest=auth.digest(csrf),
            account_id=account.id, device_id=device.id, expires=instant + 43200))
        db.commit()
        return token, csrf
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
