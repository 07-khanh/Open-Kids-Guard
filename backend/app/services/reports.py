"""Legacy reports workflows; preserve existing transactions and responses."""

from typing import List, Optional
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from .. import models, schemas
from ..dependencies import client_device
from . import curfew as curfew_service
from .classification import extract_target_name, is_system_process, classify_item
from .formatters import format_remaining, format_usage_duration
from .rules import app_rule_for_name, app_rule_usage, approval_day, daily_limit_for_device, effective_rules, effective_web_rules, web_rule_for_host
from .usage import owned_rows, todays_usage


def get_usage_stats(request: Request, child_id: Optional[int], db: Session):
    """Trả về thống kê thời gian sử dụng, thời gian giới hạn và thời gian còn lại."""
    
    device = client_device(request)
    selected_child = None
    if not device and child_id is not None:
        selected_child = db.get(models.ChildProfile, child_id)
        if selected_child is None:
            raise HTTPException(404, "Không tìm thấy hồ sơ trẻ.")
        device = db.query(models.Device).filter_by(child_profile_id=child_id).first()
    if device:
        selected_child = db.get(models.ChildProfile, device.child_profile_id)
    curfew = curfew_service.current_curfew(db)

    # Chỉ thống kê dữ liệu telemetry ghi trong ngày hiện tại của gia đình.
    real_usage_sec_map = {}

    logs = db.query(
        models.MinimalTelemetryLog.app_name,
        func.sum(models.MinimalTelemetryLog.duration_seconds).label("total_sec")
    )
    if selected_child and not device:
        db_logs = []
    else:
        db_logs = todays_usage(db, device, logs, curfew.timezone).group_by(
            models.MinimalTelemetryLog.app_name
        ).all()

    for app_name, total_sec in db_logs:
        if is_system_process(app_name):
            continue
        clean_n = (extract_target_name(app_name) or app_name).lower()
        if clean_n and not is_system_process(clean_n):
            real_usage_sec_map[clean_n] = real_usage_sec_map.get(clean_n, 0) + int(total_sec or 0)

    total_actual_sec = sum(real_usage_sec_map.values()) or 0
    total_minutes = total_actual_sec // 60

    app_rules = effective_rules(db, device, "APP")
    website_rules = effective_web_rules(db, device)

    items: List[schemas.UsageItemResponse] = []
    web_hosts = {
        host for host, in todays_usage(db, device, db.query(models.MinimalTelemetryLog.domain), curfew.timezone)
        .filter(models.MinimalTelemetryLog.domain.is_not(None)).distinct()
    }
    category_seconds = {"LEARNING": 0, "ENTERTAINMENT": 0, "SOCIAL": 0, "UTILITY": 0, "OTHER": 0, "ADULT": 0}

    for name, seconds in sorted(real_usage_sec_map.items(), key=lambda item: item[1], reverse=True):
        minutes = seconds // 60
        info = classify_item(name, is_web=True if name in web_hosts else None)
        cat = info["category"]
        tag = info["tag"]
        if tag == "OTHER" and name in web_hosts:
            cat = "Chưa phân loại"
        
        if tag == "ADULT":
            limit_m = 0
        elif name in web_hosts:
            rule = web_rule_for_host(name, website_rules)
            limit_m = (rule.time_limit_minutes or 0) if rule else 0
        else:
            app_rule = app_rule_for_name(name, app_rules)
            limit_m = (app_rule.time_limit_minutes or 0) if app_rule and app_rule.action == "ALLOW" else 0
            if limit_m:
                minutes = app_rule_usage(app_rule.target_value, real_usage_sec_map) // 60

        rem_m, rem_str, is_exp = format_remaining(limit_m, minutes)
        if tag == "ADULT":
            rem_m, rem_str = 0, "Chặn theo bộ lọc"

        category = tag if tag != "OTHER" or name in web_hosts else "UTILITY"
        category_seconds[category] += seconds
        pct = round(seconds / total_actual_sec * 100, 1) if total_actual_sec else 0

        items.append(schemas.UsageItemResponse(
            app_name=name,
            rule_type="WEBSITE" if name in web_hosts or tag == "ADULT" else "APP",
            duration_minutes=seconds // 60,
            duration_formatted=format_usage_duration(seconds),
            category=cat,
            tag=tag,
            icon=info["icon"],
            badge_color=info["badge_color"],
            percentage=pct,
            time_limit_minutes=limit_m,
            remaining_minutes=rem_m,
            remaining_formatted=rem_str,
            is_expired=is_exp
        ))

    active_child = selected_child
    child_name = active_child.name if active_child else "Chưa có hồ sơ"
    child_daily_limit = daily_limit_for_device(db, device, active_child)
    child_remaining_seconds = max(0, (child_daily_limit * 60) - total_actual_sec)
    child_remaining = max(0, child_daily_limit - total_minutes)

    last_approved_ext = owned_rows(db.query(models.ChildRequest), models.ChildRequest, device).filter(
        models.ChildRequest.request_type == "TIME_EXTENSION",
        models.ChildRequest.status == "APPROVED"
    ).order_by(models.ChildRequest.id.desc()).first() if (
        device and db.get(models.DailyApproval, (device.id, approval_day(db), "DAILY", ""))
    ) else None
    ext_label = last_approved_ext.target_detail if last_approved_ext else None

    return schemas.UsageStatsResponse(
        total_minutes=total_minutes,
        total_formatted=format_usage_duration(total_actual_sec),
        learning_minutes=category_seconds["LEARNING"] // 60,
        learning_seconds=category_seconds["LEARNING"],
        learning_formatted=format_usage_duration(category_seconds["LEARNING"]),
        entertainment_minutes=category_seconds["ENTERTAINMENT"] // 60,
        entertainment_seconds=category_seconds["ENTERTAINMENT"],
        entertainment_formatted=format_usage_duration(category_seconds["ENTERTAINMENT"]),
        social_minutes=category_seconds["SOCIAL"] // 60,
        social_seconds=category_seconds["SOCIAL"],
        social_formatted=format_usage_duration(category_seconds["SOCIAL"]),
        utilities_minutes=category_seconds["UTILITY"] // 60,
        utilities_seconds=category_seconds["UTILITY"],
        unclassified_seconds=category_seconds["OTHER"],
        adult_seconds=category_seconds["ADULT"],
        utilities_formatted=format_usage_duration(category_seconds["UTILITY"]),
        is_bedtime=curfew.is_within_curfew,
        bedtime_hour=curfew.bedtime,
        wakeup_hour=curfew.wakeup_time,
        timezone=curfew.timezone,
        server_time=curfew.server_time,
        child_name=child_name,
        daily_limit_minutes=child_daily_limit,
        remaining_minutes=child_remaining,
        total_seconds=total_actual_sec,
        remaining_seconds=child_remaining_seconds,
        extension_label=ext_label,
        items=items
    )
