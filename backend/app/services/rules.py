"""Legacy rules workflows; preserve existing transactions and responses."""

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from .. import models, schemas
from ..dependencies import client_device
from . import curfew
from .classification import extract_target_name
from .formatters import format_remaining
from .realtime import manager
from agent.blocker import matches_app_rule, process_key
from agent.web_policy import is_adult_host, normalize_host
from .usage import web_usage_seconds


def device_rules(db, device):
    query = db.query(models.AppWebRule)
    if device:
        query = query.filter(
            models.AppWebRule.device_id.is_(None) | (models.AppWebRule.device_id == device.id)
        ).order_by(models.AppWebRule.device_id.is_not(None).desc())
    return query


def approval_day(db):
    return curfew.curfew_clock(curfew.household_timezone(db)).date().isoformat()


def daily_limit_for_device(db, device, profile=None):
    if profile is None and device:
        profile = db.get(models.ChildProfile, device.child_profile_id)
    base = (profile.daily_limit_minutes or 120) if profile else 120
    grant = db.get(models.DailyApproval, (device.id, approval_day(db), "DAILY", "")) if device else None
    return base + grant.minutes if grant else base


def effective_rules(db, device, rule_type):
    rules = {}
    normalize = normalize_host if rule_type == "WEBSITE" else process_key
    for rule in device_rules(db, device).filter(models.AppWebRule.rule_type == rule_type):
        target = normalize(rule.target_value)
        if target:
            rules.setdefault(target, rule)
    if device:
        grants = db.query(models.DailyApproval).filter_by(
            device_id=device.id, day=approval_day(db), rule_type=rule_type,
        )
        for grant in grants:
            existing = rules.get(grant.target_value)
            if existing and existing.action == "BLOCK":
                continue
            rules[grant.target_value] = models.AppWebRule(
                id=f"daily:{device.id}:{rule_type}:{grant.target_value}", device_id=device.id,
                rule_type=rule_type, target_value=grant.target_value, action="ALLOW",
                time_limit_minutes=grant.minutes, used_minutes=0,
            )
    return rules


def effective_web_rules(db, device):
    return effective_rules(db, device, "WEBSITE")


def app_rule_for_name(name, rules):
    matching = [rule for rule in rules.values() if matches_app_rule(name, rule.target_value)]
    blocked = next((rule for rule in matching if rule.action == "BLOCK"), None)
    if blocked:
        return blocked
    return rules.get(process_key(name)) or (matching[0] if matching else None)


def app_rule_usage(target, usage):
    return sum(seconds for name, seconds in usage.items() if matches_app_rule(name, target))


def web_rule_for_host(host, rules):
    labels = host.split(".")
    for index in range(len(labels)):
        rule = rules.get(".".join(labels[index:]))
        if rule and rule.action == "BLOCK":
            return rule
    return rules.get(host)


def get_rules(request: Request, db: Session):
    """Lấy danh sách các trang web / ứng dụng kèm thời gian giới hạn và thời gian còn lại."""
    count = db.query(models.AppWebRule).count()
    if count == 0:
        default_rules = [
            models.AppWebRule(rule_type="WEBSITE", target_value="youtube.com", action="ASK", time_limit_minutes=30, used_minutes=0),
            models.AppWebRule(rule_type="WEBSITE", target_value="discord.com", action="ASK", time_limit_minutes=20, used_minutes=0),
            models.AppWebRule(rule_type="WEBSITE", target_value="tiktok.com", action="ASK", time_limit_minutes=20, used_minutes=0),
            models.AppWebRule(rule_type="WEBSITE", target_value="facebook.com", action="ASK", time_limit_minutes=20, used_minutes=0),
        ]
        db.add_all(default_rules)
        db.commit()

    device = client_device(request)
    website_rules = effective_web_rules(db, device) if device else {}
    rules = ([*website_rules.values(), *effective_rules(db, device, "APP").values()]
             if device else device_rules(db, device).all())
    usage = {}
    if device:
        for target, seconds in web_usage_seconds(db, device).items():
            key = target.lower().removeprefix("www.")
            usage[key] = usage.get(key, 0) + seconds
    seen = set()
    results = []
    for r in rules:
        is_web = r.rule_type == "WEBSITE"
        target = normalize_host(r.target_value) if is_web else r.target_value.lower()
        if device and (r.rule_type, target) in seen:
            continue
        seen.add((r.rule_type, target))
        limit_m = r.time_limit_minutes if r.time_limit_minutes is not None else 60
        if not device:
            used_seconds = (r.used_minutes or 0) * 60
        elif is_web:
            used_seconds = usage.get(target, 0)
        else:
            used_seconds = app_rule_usage(target, usage)
        used_m = used_seconds // 60
        rem_m, rem_str, expired = format_remaining(limit_m, used_m)
        matched_web_rule = web_rule_for_host(target, website_rules) if is_web else None
        action = r.action
        if is_web and (is_adult_host(target) or (matched_web_rule and matched_web_rule.action == "BLOCK")):
            action = "BLOCK"
        results.append(schemas.AppWebRuleResponse(
            id=r.id,
            device_id=r.device_id,
            rule_type=r.rule_type,
            target_value=target if is_web and target else r.target_value,
            action=action,
            time_limit_minutes=limit_m,
            used_minutes=used_m,
            used_seconds=used_seconds,
            remaining_minutes=rem_m,
            remaining_formatted=rem_str,
            is_expired=expired
        ))
    return results


async def create_rule(rule_data: schemas.AppWebRuleCreate, db: Session):
    """Phụ huynh thêm quy tắc và cài đặt giới hạn thời gian."""
    is_web = rule_data.rule_type == "WEBSITE"
    clean_val = normalize_host(rule_data.target_value) if is_web else extract_target_name(rule_data.target_value)
    if not is_web and rule_data.action == "ASK":
        raise HTTPException(422, "Chế độ xin phép chỉ hỗ trợ website.")
    if not clean_val:
        raise HTTPException(422, "Tên miền hoặc ứng dụng không hợp lệ.")
    if is_web and is_adult_host(clean_val) and rule_data.action != "BLOCK":
        raise HTTPException(403, "Không thể cho phép tên miền thuộc nhóm nội dung 18+.")
    matching = db.query(models.AppWebRule).filter(
        models.AppWebRule.rule_type == rule_data.rule_type,
        func.lower(models.AppWebRule.target_value) == clean_val.lower(),
    )
    existing = matching.filter(models.AppWebRule.device_id.is_(None)).first()
    db.query(models.DailyApproval).filter_by(
        rule_type=rule_data.rule_type, target_value=clean_val if is_web else process_key(clean_val),
    ).delete()
    if is_web:
        matching.filter(models.AppWebRule.device_id.is_not(None)).update({
            "action": rule_data.action or "ALLOW",
            "time_limit_minutes": rule_data.time_limit_minutes if rule_data.time_limit_minutes is not None else 60,
        }, synchronize_session=False)
    if existing:
        existing.rule_type = rule_data.rule_type
        existing.action = rule_data.action or "ALLOW"
        if rule_data.time_limit_minutes is not None:
            existing.time_limit_minutes = rule_data.time_limit_minutes
        db.commit()
        db.refresh(existing)
        await manager.broadcast_json({"type": "RULES_UPDATED"})
        rem_m, rem_str, expired = format_remaining(existing.time_limit_minutes, existing.used_minutes or 0)
        return schemas.AppWebRuleResponse(
            id=existing.id,
            device_id=existing.device_id,
            rule_type=existing.rule_type,
            target_value=existing.target_value,
            action=existing.action,
            time_limit_minutes=existing.time_limit_minutes,
            used_minutes=existing.used_minutes or 0,
            remaining_minutes=rem_m,
            remaining_formatted=rem_str,
            is_expired=expired
        )

    new_rule = models.AppWebRule(
        rule_type=rule_data.rule_type,
        target_value=clean_val,
        action=rule_data.action or "ALLOW",
        time_limit_minutes=rule_data.time_limit_minutes if rule_data.time_limit_minutes is not None else 60,
        used_minutes=0
    )
    db.add(new_rule)
    db.commit()
    db.refresh(new_rule)
    await manager.broadcast_json({"type": "RULES_UPDATED"})

    rem_m, rem_str, expired = format_remaining(new_rule.time_limit_minutes, 0)
    return schemas.AppWebRuleResponse(
        id=new_rule.id,
        device_id=new_rule.device_id,
        rule_type=new_rule.rule_type,
        target_value=new_rule.target_value,
        action=new_rule.action,
        time_limit_minutes=new_rule.time_limit_minutes,
        used_minutes=0,
        remaining_minutes=rem_m,
        remaining_formatted=rem_str,
        is_expired=expired
    )


async def update_rule_limit(rule_id: str, limit_data: schemas.SetLimitRequest, db: Session):
    """Phụ huynh điều chỉnh giới hạn thời gian cho một quy tắc cụ thể."""
    rule = db.query(models.AppWebRule).filter(models.AppWebRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Không tìm thấy quy tắc")
    
    rule.time_limit_minutes = limit_data.time_limit_minutes
    db.commit()
    db.refresh(rule)

    rem_m, rem_str, expired = format_remaining(rule.time_limit_minutes, rule.used_minutes or 0)
    
    await manager.broadcast_json({
        "type": "LIMIT_UPDATED",
        "target_value": rule.target_value,
        "time_limit_minutes": rule.time_limit_minutes,
        "remaining_minutes": rem_m,
        "remaining_formatted": rem_str
    })

    return {
        "status": "success", 
        "target_value": rule.target_value, 
        "time_limit_minutes": rule.time_limit_minutes,
        "remaining_formatted": rem_str
    }


async def delete_rule(rule_id: str, db: Session):
    """Xóa / thu hồi quy tắc."""
    rule = db.query(models.AppWebRule).filter(models.AppWebRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule không tồn tại")
    target = normalize_host(rule.target_value) if rule.rule_type == "WEBSITE" else process_key(rule.target_value)
    approvals = db.query(models.DailyApproval).filter_by(rule_type=rule.rule_type, target_value=target)
    if rule.device_id:
        approvals = approvals.filter_by(device_id=rule.device_id)
    approvals.delete()
    db.delete(rule)
    db.commit()
    await manager.broadcast_json({"type": "RULES_UPDATED"})
    return {"status": "success", "message": "Đã xóa quy tắc thành công"}
