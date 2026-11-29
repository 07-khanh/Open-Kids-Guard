"""Legacy web_tracking workflows; preserve existing transactions and responses."""

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from .. import models, schemas
from ..dependencies import client_device
from . import curfew as curfew_service
from .classification import WEB_CATEGORIES
from agent.web_policy import additional_adult_hosts, is_adult_host, normalize_host
from .rules import daily_limit_for_device, effective_web_rules, web_rule_for_host
from .usage import web_usage_seconds


def remaining_web_seconds(rule, used_seconds):
    limit = rule.time_limit_minutes if rule else 0
    return max(0, limit * 60 - used_seconds) if limit else None


def browser_web_policy(db, device):
    rules = effective_web_rules(db, device)
    curfew = curfew_service.current_curfew(db)
    usage = web_usage_seconds(db, device, curfew.timezone)
    policy = {
        "targets": [], "blocked": [], "ask": [], "expired": [],
        "remaining": {}, "expired_usage": {}, "track_unrestricted": True, "adult": sorted(additional_adult_hosts()),
        "classified": sorted(set().union(*WEB_CATEGORIES.values())),
    }
    for host, rule in rules.items():
        effective = web_rule_for_host(host, rules)
        if effective.action == "BLOCK" or is_adult_host(host):
            policy["blocked"].append(host)
        elif effective.action == "ASK":
            policy["ask"].append(host)
        elif effective.action == "ALLOW":
            remaining = remaining_web_seconds(rule, usage.get(host, 0))
            if remaining == 0:
                policy["expired"].append(host)
                policy["expired_usage"][host] = usage.get(host, 0)
            else:
                policy["targets"].append(host)
                if remaining is not None:
                    policy["remaining"][host] = remaining

    daily_limit = daily_limit_for_device(db, device)
    daily_remaining = max(0, daily_limit * 60 - sum(usage.values()))
    policy["daily_remaining"] = daily_remaining
    policy["daily_used_seconds"] = sum(usage.values())
    policy["restriction"] = (
        "curfew" if curfew.is_within_curfew else "daily" if daily_remaining == 0 else None
    )
    return policy


def record_web_usage(data: schemas.WebUsageCreate, request: Request, db: Session):
    device = client_device(request)
    host = normalize_host(data.host)
    rule = web_rule_for_host(host, effective_web_rules(db, device))
    if not host or is_adult_host(host) or (rule and rule.action != "ALLOW"):
        raise HTTPException(403, "Tên miền chưa được phép theo dõi.")

    usage = web_usage_seconds(db, device)
    remaining = remaining_web_seconds(rule, usage.get(host, 0))
    daily_limit = daily_limit_for_device(db, device)
    daily_remaining = max(0, daily_limit * 60 - sum(usage.values()))
    counted_seconds = min(data.duration_seconds, daily_remaining, remaining if remaining is not None else data.duration_seconds)
    if counted_seconds:
        db.add(models.MinimalTelemetryLog(
            device_id=device.id, app_name=host, domain=host, duration_seconds=counted_seconds
        ))
        db.commit()
    return {
        "status": "success",
        "recorded_seconds": counted_seconds,
        "used_seconds": usage.get(host, 0) + counted_seconds,
        "daily_used_seconds": sum(usage.values()) + counted_seconds,
        "remaining_seconds": remaining - counted_seconds if remaining is not None else None,
        "daily_remaining": daily_remaining - counted_seconds,
    }
