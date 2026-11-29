"""Legacy permissions workflows; preserve existing transactions and responses."""

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from .. import models, schemas
from ..dependencies import client_device
from . import curfew as curfew_service
from .classification import extract_target_name, classify_item
from agent.web_policy import is_adult_host, normalize_host
from .rules import app_rule_for_name, app_rule_usage, daily_limit_for_device, effective_rules, effective_web_rules, web_rule_for_host
from .alerts import log_adult_website_attempt
from .usage import todays_usage, web_usage_seconds


async def check_permission(payload: schemas.CheckPermissionRequest, request: Request, db: Session):
    """Kiểm tra một web/app có được phép hay không, đồng thời phân loại và trả về hạn mức."""
    device = client_device(request)
    raw_target = payload.target
    host = normalize_host(raw_target)
    is_web = payload.rule_type == "WEBSITE" or (payload.rule_type is None and host and not host.endswith(".exe"))
    target = host if is_web else extract_target_name(raw_target)
    if not target:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp địa chỉ web hoặc tên ứng dụng")

    classification = classify_item(target, is_web=bool(is_web))
    if is_web and is_adult_host(host):
        if device:
            await log_adult_website_attempt(host, device, db)
        return {"allowed": False, "target": host, "classification": classification,
                "reason": "Trang web thuộc nhóm nội dung 18+ bị chặn."}

    # 1. Kiểm tra giờ giới nghiêm (Bedtime Mode)
    curfew = curfew_service.current_curfew(db)
    if curfew.is_within_curfew:
        return {
            "allowed": False,
            "target": target,
            "classification": classification,
            "reason": (
                f"Đang trong giờ giới nghiêm ({curfew.bedtime}–{curfew.wakeup_time}). "
                f"Giờ app đang dùng là {curfew.current_time} ({curfew.timezone})."
            ),
            "is_curfew": True
        }

    # 2. Kiểm tra hạn mức chung hôm nay của trẻ
    child_limit = daily_limit_for_device(db, device)
    sums = db.query(func.sum(models.MinimalTelemetryLog.duration_seconds))
    telemetry = todays_usage(db, device, sums, curfew.timezone)
    db_total_sec = telemetry.scalar() or 0
    total_mins = db_total_sec // 60
    if total_mins >= child_limit and child_limit > 0:
        return {
            "allowed": False,
            "target": target,
            "classification": classification,
            "reason": f"Đã dùng hết {child_limit} phút sử dụng máy tính hôm nay. Vui lòng xin cha mẹ thêm giờ.",
            "is_expired": True
        }

    # 3. Kiểm tra quy tắc cụ thể trong Database
    if is_web:
        matched_rule = web_rule_for_host(target, effective_web_rules(db, device))
    else:
        matched_rule = app_rule_for_name(target, effective_rules(db, device, "APP"))

    if matched_rule:
        if matched_rule.action == "ASK":
            return {
                "allowed": False, "target": target, "classification": classification,
                "reason": "Trang web này cần phụ huynh cho phép.", "requires_permission": True,
            }
        if matched_rule.action == "BLOCK":
            return {
                "allowed": False,
                "target": target,
                "classification": classification,
                "reason": f"'{target}' đã bị Cha Mẹ đưa vào danh sách chặn truy cập."
            }
        
        limit_m = matched_rule.time_limit_minutes if matched_rule.time_limit_minutes is not None else 60
        usage = web_usage_seconds(db, device, curfew.timezone)
        used_seconds = usage.get(target, 0) if is_web else app_rule_usage(matched_rule.target_value, usage)
        used_m = used_seconds // 60
        if limit_m > 0 and used_m >= limit_m:
            return {
                "allowed": False,
                "target": target,
                "classification": classification,
                "reason": f"Đã dùng hết {limit_m} phút dành cho mục này hôm nay.",
                "is_expired": True,
                "time_limit_minutes": limit_m,
                "used_minutes": used_m
            }
        return {
            "allowed": True,
            "target": target,
            "classification": classification,
            "time_limit_minutes": limit_m,
            "used_minutes": used_m,
            "used_seconds": used_seconds,
            "remaining_minutes": max(0, limit_m - used_m)
        }

    if is_web:
        return {"allowed": True, "target": host, "classification": classification}

    # 4. Kiểm tra danh sách cấm mặc định
    blocked_defaults = ["youtube.com", "facebook.com", "discord.com", "tiktok.com", "roblox"]
    if any(b in target.lower() for b in blocked_defaults):
        return {
            "allowed": False,
            "target": target,
            "classification": classification,
            "reason": f"'{target}' thuộc danh sách mạng xã hội / giải trí bị giới hạn. Cần xin phép Cha Mẹ."
        }

    # 5. Nếu chưa có quy tắc cho phép: cảnh báo web lạ
    return {
        "allowed": False,
        "target": target,
        "classification": classification,
        "reason": f"'{target}' là trang web/ứng dụng lạ chưa có trong danh sách được duyệt của Cha Mẹ."
    }


def api_classify(payload: schemas.CheckPermissionRequest):
    """Assign a reporting category from the hostname or application name."""
    target = extract_target_name(payload.target)
    is_web = payload.rule_type == "WEBSITE" if payload.rule_type else None
    return classify_item(target, is_web=is_web)
