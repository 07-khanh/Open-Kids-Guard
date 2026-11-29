"""Legacy requests workflows; preserve existing transactions and responses."""

import re
from datetime import date
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from .. import models, schemas
from ..dependencies import client_device
from . import curfew
from .classification import extract_target_name
from .realtime import manager
from agent.blocker import process_key
from agent.web_policy import is_adult_host, normalize_host
from .rules import app_rule_for_name, approval_day, effective_rules, effective_web_rules, web_rule_for_host
from .usage import owned_rows, web_usage_seconds


async def create_child_request(req: schemas.ChildRequestCreate, request: Request, db: Session):
    """Gửi yêu cầu xin phép mở Web/Phần mềm hoặc xin thêm giờ."""
    is_web_request = req.request_type in {"PERMISSION_WEB", "PERMISSION_WEBSITE", "UNLOCK_WEB", "UNLOCK_WEBSITE", "WEB_TIME_EXTENSION"}
    clean_target = normalize_host(req.target_detail) if is_web_request else extract_target_name(req.target_detail or "")
    if is_web_request and (not clean_target or is_adult_host(clean_target)):
        raise HTTPException(422, "Tên miền không hợp lệ hoặc thuộc nhóm nội dung 18+ bị chặn.")
    tags_info = []
    if req.category:
        tags_info.append(f"Nhãn: {req.category}")
    if req.requested_minutes and req.requested_minutes > 0:
        tags_info.append(f"Xin: {req.requested_minutes} phút")
    
    detail = clean_target
    if tags_info:
        detail = f"{clean_target} [{' | '.join(tags_info)}]"

    device = client_device(request)
    db_req = models.ChildRequest(
        device_id=device.id if device else None,
        request_type=req.request_type,
        target_detail=detail,
        reason_from_child=req.reason_from_child,
        status="PENDING",
        parent_feedback=None
    )
    db.add(db_req)
    db.commit()
    db.refresh(db_req)

    created_at_str = db_req.created_at.strftime("%Y-%m-%d %H:%M:%S") if db_req.created_at else ""
    await manager.send_to_device("parent_dashboard", {
        "type": "NEW_REQUEST",
        "data": {
            "id": db_req.id,
            "request_type": db_req.request_type,
            "target_detail": db_req.target_detail,
            "clean_target": clean_target,
            "reason_from_child": db_req.reason_from_child,
            "category": req.category,
            "status": db_req.status,
            "created_at": created_at_str
        }
    })
    return db_req


def get_child_requests(request: Request, db: Session):
    """Xem lại toàn bộ lịch sử yêu cầu và phản hồi."""
    device = client_device(request)
    query = db.query(models.ChildRequest).order_by(models.ChildRequest.id.desc())
    if device:
        return owned_rows(query, models.ChildRequest, device).all()
    return [
        schemas.ChildRequestResponse.model_validate(record).model_copy(update={"child_name": name})
        for record, name in query.add_columns(models.ChildProfile.name).outerjoin(
            models.Device, models.ChildRequest.device_id == models.Device.id
        ).outerjoin(models.ChildProfile, models.Device.child_profile_id == models.ChildProfile.id).all()
    ]


async def update_child_request(request_id: int, action: schemas.RequestActionUpdate, db: Session):
    """Phụ huynh phê duyệt/từ chối yêu cầu và gửi lời phản hồi cho con (NT5)."""
    req = db.query(models.ChildRequest).filter(models.ChildRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu")

    claimed = db.query(models.ChildRequest).filter_by(id=request_id, status="PENDING").update(
        {"status": action.status}, synchronize_session=False,
    )
    if not claimed:
        raise HTTPException(409, "Yêu cầu này đã được xử lý hoặc hết hạn.")
    if action.parent_feedback is not None:
        req.parent_feedback = action.parent_feedback

    clean_target = extract_target_name(req.target_detail)
    match = re.search(r"(?:Xin:\s*|thêm\s+)([0-9]{1,4})\s*phút", req.target_detail or "")
    limit_mins = min(1440, max(1, int(match[1]))) if match else 30
    device = db.get(models.Device, req.device_id) if req.device_id else None
    if action.status == "APPROVED":
        if not device:
            raise HTTPException(409, "Yêu cầu không gắn với máy con.")
        day = approval_day(db)
        if req.created_at and req.created_at < curfew.usage_day_start(curfew.household_timezone(db), date.fromisoformat(day)):
            raise HTTPException(409, "Yêu cầu của ngày trước đã hết hiệu lực.")
        kind = req.request_type
        if kind == "TIME_EXTENSION":
            grant_type, target, minutes = "DAILY", "", limit_mins
        elif kind == "WEB_TIME_EXTENSION" or kind in {
            "PERMISSION_WEB", "PERMISSION_WEBSITE", "UNLOCK_WEB", "UNLOCK_WEBSITE",
        }:
            target = normalize_host(clean_target)
            if not target or is_adult_host(target):
                raise HTTPException(403, "Tên miền không hợp lệ hoặc thuộc bộ lọc 18+.")
            rule = web_rule_for_host(target, effective_web_rules(db, device))
            if rule and rule.action == "BLOCK":
                raise HTTPException(409, "Hãy gỡ quy tắc chặn trước khi cấp quyền cho trang này.")
            grant_type, minutes = "WEBSITE", limit_mins
            if kind == "WEB_TIME_EXTENSION":
                if not rule or rule.action != "ALLOW" or not rule.time_limit_minutes:
                    raise HTTPException(409, "Trang web này không có hạn mức để gia hạn.")
                used_seconds = web_usage_seconds(db, device).get(target, 0)
                minutes += max(rule.time_limit_minutes, (used_seconds + 59) // 60)
            elif rule and rule.action == "ASK" and rule.time_limit_minutes:
                minutes = min(minutes, rule.time_limit_minutes)
        elif kind in {"PERMISSION_APP", "UNLOCK_APP"} and clean_target:
            grant_type, target, minutes = "APP", process_key(clean_target), limit_mins
            rule = app_rule_for_name(clean_target, effective_rules(db, device, "APP"))
            if rule and rule.action == "BLOCK":
                raise HTTPException(409, "Hãy gỡ quy tắc chặn trước khi cấp quyền cho ứng dụng này.")
        else:
            raise HTTPException(422, "Loại yêu cầu hoặc mục xin phép không hợp lệ.")

        grant = sqlite_insert(models.DailyApproval).values(
            device_id=device.id, day=day, rule_type=grant_type, target_value=target, minutes=minutes,
        )
        db.execute(grant.on_conflict_do_update(
            index_elements=["device_id", "day", "rule_type", "target_value"],
            set_={"minutes": models.DailyApproval.minutes + minutes if grant_type == "DAILY" else minutes},
        ))

    db.commit()
    db.refresh(req)

    event = {
        "type": "REQUEST_DECIDED",
        "data": {
            "id": req.id,
            "request_type": req.request_type,
            "target_detail": req.target_detail,
            "clean_target": clean_target,
            "status": req.status,
            "parent_feedback": req.parent_feedback,
            "time_limit_minutes": limit_mins
        }
    }
    await manager.send_to_device("parent_dashboard", event)
    if device and device.device_hwid:
        await manager.send_to_device(device.device_hwid, event)
    return req
