"""Legacy resets workflows; preserve existing transactions and responses."""

from datetime import date
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from .. import models
from . import curfew
from .realtime import manager


def clear_usage(db: Session, cutoff=None):
    logs = db.query(models.MinimalTelemetryLog)
    if cutoff is not None:
        logs = logs.filter(models.MinimalTelemetryLog.timestamp < cutoff)
    logs.delete()
    for rule in db.query(models.AppWebRule).all():
        rule.used_minutes = 0


def perform_daily_reset(db: Session, today_str: Optional[str] = None, *, automatic=False):
    """Reset daily counters and pending requests in one transaction."""
    timezone_name = curfew.household_timezone(db)
    day = date.fromisoformat(today_str) if today_str else curfew.curfew_clock(timezone_name).date()
    today_str = day.isoformat()
    cutoff = curfew.usage_day_start(timezone_name, day)
    if automatic:
        previous_day = db.get(models.DailyRollover, 1)
        if previous_day and previous_day.day >= today_str:
            return False
        # Initialize a migrated database only after checking for stale activity.
        if previous_day is None:
            stale = db.query(models.MinimalTelemetryLog.id).filter(
                models.MinimalTelemetryLog.timestamp < cutoff
            ).first() or db.query(models.ChildRequest.id).filter(
                models.ChildRequest.status == "PENDING",
                models.ChildRequest.created_at < cutoff,
            ).first()
            if not stale:
                db.execute(sqlite_insert(models.DailyRollover).values(id=1, day=today_str)
                           .on_conflict_do_nothing(index_elements=["id"]))
                db.commit()
                return False
    claim = sqlite_insert(models.DailyRollover).values(id=1, day=today_str)
    claimed = db.execute(claim.on_conflict_do_update(
        index_elements=["id"],
        set_={"day": today_str},
        where=models.DailyRollover.day < today_str if automatic else None,
    ))
    if automatic and claimed.rowcount != 1:
        db.rollback()
        return False
    clear_usage(db, cutoff if automatic else None)
    if automatic:
        db.query(models.DailyApproval).filter(models.DailyApproval.day < today_str).delete()
    pending = db.query(models.ChildRequest).filter(models.ChildRequest.status == "PENDING")
    if automatic:
        pending = pending.filter(models.ChildRequest.created_at < cutoff)
    pending.update({models.ChildRequest.status: "EXPIRED"})
    db.commit()
    return True


async def notify_daily_reset():
    await manager.broadcast_json({"type": "DAILY_RESET_TRIGGERED"})


async def reset_daily(db: Session):
    perform_daily_reset(db)
    await notify_daily_reset()
    return {"status": "success", "message": "Đã đặt lại thời gian sử dụng về 0."}


async def reset_usage_time(db: Session):
    """Reset toàn bộ thời gian sử dụng hôm nay về 0 (Thủ công từ Phụ huynh)."""
    clear_usage(db)
    db.commit()
    await manager.broadcast_json({
        "type": "USAGE_RESET",
        "message": "Phụ huynh đã đặt lại toàn bộ thời gian sử dụng hôm nay về 0."
    })
    return {"status": "success", "message": "Đã đặt lại thời gian sử dụng về 0."}


async def reset_rules(db: Session):
    """Reset các quy tắc Web & App về mặc định ban đầu."""
    db.query(models.AppWebRule).delete()
    db.query(models.DailyApproval).filter(models.DailyApproval.rule_type != "DAILY").delete()
    default_rules = [
        models.AppWebRule(rule_type="WEBSITE", target_value="youtube.com", action="ASK", time_limit_minutes=30, used_minutes=0),
        models.AppWebRule(rule_type="WEBSITE", target_value="discord.com", action="ASK", time_limit_minutes=20, used_minutes=0),
        models.AppWebRule(rule_type="WEBSITE", target_value="tiktok.com", action="ASK", time_limit_minutes=20, used_minutes=0),
        models.AppWebRule(rule_type="WEBSITE", target_value="facebook.com", action="ASK", time_limit_minutes=20, used_minutes=0),
    ]
    db.add_all(default_rules)
    db.commit()

    await manager.broadcast_json({
        "type": "RULES_RESET",
        "message": "Các quy tắc web/app đã được đặt lại về mặc định."
    })
    return {"status": "success", "message": "Đã đặt lại quy tắc về mặc định."}


async def reset_requests(db: Session):
    """Xóa sạch lịch sử yêu cầu của con."""
    db.query(models.ChildRequest).delete()
    db.commit()

    await manager.broadcast_json({
        "type": "REQUESTS_RESET",
        "message": "Hộp thư yêu cầu đã được làm sạch."
    })
    return {"status": "success", "message": "Đã làm sạch lịch sử yêu cầu."}


async def reset_all_system(db: Session):
    """Khôi phục cài đặt gốc toàn diện cho hệ thống."""
    db.query(models.MinimalTelemetryLog).delete()
    db.query(models.AppWebRule).delete()
    db.query(models.DailyApproval).delete()
    default_rules = [
        models.AppWebRule(rule_type="WEBSITE", target_value="youtube.com", action="ASK", time_limit_minutes=30, used_minutes=0),
        models.AppWebRule(rule_type="WEBSITE", target_value="discord.com", action="ASK", time_limit_minutes=20, used_minutes=0),
        models.AppWebRule(rule_type="WEBSITE", target_value="tiktok.com", action="ASK", time_limit_minutes=20, used_minutes=0),
        models.AppWebRule(rule_type="WEBSITE", target_value="facebook.com", action="ASK", time_limit_minutes=20, used_minutes=0),
    ]
    db.add_all(default_rules)
    db.query(models.ChildRequest).delete()
    db.commit()

    await manager.broadcast_json({
        "type": "FULL_RESET",
        "message": "Hệ thống đã được khôi phục về cài đặt gốc."
    })
    return {"status": "success", "message": "Hệ thống đã khôi phục cài đặt gốc thành công."}
