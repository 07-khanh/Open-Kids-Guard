"""Legacy onboarding workflows; preserve existing transactions and responses."""

from sqlalchemy.orm import Session
from .. import models, schemas
from . import curfew as curfew_service
from .classification import extract_target_name
from .realtime import manager


def get_onboarding_config(db: Session):
    """Lấy cấu hình quy chuẩn gốc."""
    learn_limit = db.query(models.TimeLimit).filter(models.TimeLimit.category == "LEARNING").first()
    ent_limit = db.query(models.TimeLimit).filter(models.TimeLimit.category == "ENTERTAINMENT").first()
    
    curfew = curfew_service.current_curfew(db)
    rules = db.query(models.AppWebRule).all()
    allowed = [r.target_value for r in rules if r.action == "ALLOW"]
    blocked = [r.target_value for r in rules if r.action == "BLOCK"]

    return {
        "learning_limit_minutes": learn_limit.daily_limit_minutes if learn_limit else 180,
        "entertainment_limit_minutes": ent_limit.daily_limit_minutes if ent_limit else 45,
        "bedtime": curfew.bedtime,
        "wakeup_time": curfew.wakeup_time,
        "allowed_sites": allowed or [],
        "blocked_sites": blocked or ["youtube.com", "facebook.com", "discord.com", "tiktok.com"]
    }


async def save_onboarding_setup(config: schemas.OnboardingSetupRequest, db: Session):
    """Lưu cấu hình quy chuẩn gốc từ Onboarding Setup Wizard."""
    # Cập nhật hoặc tạo TimeLimit
    learn_limit = db.query(models.TimeLimit).filter(models.TimeLimit.category == "LEARNING").first()
    if not learn_limit:
        learn_limit = models.TimeLimit(
            category="LEARNING", 
            daily_limit_minutes=config.learning_limit_minutes, 
            bedtime=config.bedtime,
            wakeup_time=config.wakeup_time or "06:00"
        )
        db.add(learn_limit)
    else:
        learn_limit.daily_limit_minutes = config.learning_limit_minutes
        learn_limit.bedtime = config.bedtime
        learn_limit.wakeup_time = config.wakeup_time or "06:00"

    ent_limit = db.query(models.TimeLimit).filter(models.TimeLimit.category == "ENTERTAINMENT").first()
    if not ent_limit:
        ent_limit = models.TimeLimit(
            category="ENTERTAINMENT", 
            daily_limit_minutes=config.entertainment_limit_minutes, 
            bedtime=config.bedtime,
            wakeup_time=config.wakeup_time or "06:00"
        )
        db.add(ent_limit)
    else:
        ent_limit.daily_limit_minutes = config.entertainment_limit_minutes
        ent_limit.bedtime = config.bedtime
        ent_limit.wakeup_time = config.wakeup_time or "06:00"

    # Xóa và nạp lại quy tắc Web & App
    db.query(models.AppWebRule).delete()
    db.query(models.DailyApproval).filter(models.DailyApproval.rule_type != "DAILY").delete()
    for site in config.allowed_sites:
        clean = extract_target_name(site)
        if clean:
            r_type = "WEBSITE" if "." in clean else "APP"
            db.add(models.AppWebRule(rule_type=r_type, target_value=clean, action="ALLOW", time_limit_minutes=config.learning_limit_minutes, used_minutes=0))

    for site in config.blocked_sites:
        clean = extract_target_name(site)
        if clean:
            r_type = "WEBSITE" if "." in clean else "APP"
            db.add(models.AppWebRule(rule_type=r_type, target_value=clean, action="BLOCK", time_limit_minutes=config.entertainment_limit_minutes, used_minutes=0))

    curfew_service.store_curfew(db, config.bedtime, config.wakeup_time)
    db.commit()

    await manager.broadcast_json({
        "type": "ONBOARDING_UPDATED",
        "message": "Cấu hình gốc của hệ thống đã được cập nhật thành công!"
    })

    return {"status": "success", "message": "Đã lưu cấu hình gốc thành công!"}
