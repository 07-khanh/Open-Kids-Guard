from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Text, Index
from sqlalchemy.sql import func
from datetime import datetime, timezone
import uuid
from .database import Base
from . import core_models  # Register the clean v1 tables in the shared metadata.


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(50), unique=True, nullable=False)
    role = Column(String(20), default="PARENT") # 'PARENT' hoặc 'CHILD'
    created_at = Column(DateTime, server_default=func.now(), default=_utcnow)

class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (Index("uq_devices_child_profile", "child_profile_id", unique=True),)

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    device_name = Column(String(100), nullable=False)
    device_hwid = Column(String(100), unique=True, index=True, nullable=True)

    pairing_code = Column(String(20), unique=True, index=True, nullable=True)
    pairing_expires_at = Column(DateTime, nullable=True)

    pairing_token = Column(String(100), nullable=True)
    is_paired = Column(Boolean, default=False)

    status = Column(String(20), default="OFFLINE")
    user_id = Column(String, ForeignKey("users.id"), nullable=True)
    child_profile_id = Column(Integer, ForeignKey("child_profiles.id"), nullable=True)

    platform = Column(String(50), default="Linux")
    ip_address = Column(String(50), nullable=True)

    anti_tamper_active = Column(Boolean, default=True)
    content_filter_active = Column(Boolean, default=True)

    last_seen = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime,
        server_default=func.now(),
        default=_utcnow
    )
    
class TimeLimit(Base):
    __tablename__ = "time_limits"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id = Column(String, ForeignKey("devices.id"), nullable=True)
    category = Column(String(50), nullable=False, default="OVERALL") # 'LEARNING', 'ENTERTAINMENT', 'OVERALL'
    daily_limit_minutes = Column(Integer, default=120)
    bedtime = Column(String(10), default="22:00") # Khung giờ bắt đầu giới nghiêm
    wakeup_time = Column(String(10), default="06:00") # Khung giờ mở khóa lại buổi sáng

class CurfewSchedule(Base):
    __tablename__ = "curfew_schedule"

    id = Column(Integer, primary_key=True)
    bedtime = Column(String(5), nullable=False)
    wakeup_time = Column(String(5), nullable=False)
    timezone = Column(String(100), nullable=True)


class AppWebRule(Base):
    __tablename__ = "app_web_rules"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id = Column(String, ForeignKey("devices.id"), nullable=True)
    rule_type = Column(String(10), nullable=False) # 'APP' hoặc 'WEBSITE'
    target_value = Column(String(255), nullable=False) # VD: 'game.exe', 'youtube.com'
    action = Column(String(10), default='BLOCK') # 'BLOCK' hoặc 'ALLOW'
    time_limit_minutes = Column(Integer, default=60) # Giới hạn thời gian (phút), 0 = không giới hạn
    used_minutes = Column(Integer, default=0) # Thời gian đã dùng (phút)

class MinimalTelemetryLog(Base):
    __tablename__ = "minimal_telemetry_logs"
    device_id = Column(String, ForeignKey("devices.id"), index=True)
    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    app_name = Column(String(100), nullable=False)
    domain = Column(String(255), nullable=True)
    duration_seconds = Column(Integer, nullable=False, default=0)
    timestamp = Column(DateTime, server_default=func.now(), default=_utcnow)

# Alias tương thích cho usage_logs
UsageLog = MinimalTelemetryLog

class ChildRequest(Base):
    __tablename__ = "child_requests"
    device_id = Column(String, ForeignKey("devices.id"), index=True)
    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    request_type = Column(String(50), nullable=False) # 'TIME_EXTENSION', 'PERMISSION_WEB', 'PERMISSION_APP'
    target_detail = Column(String(255), nullable=False, default="")
    reason_from_child = Column(Text, nullable=False)
    status = Column(String(20), default="PENDING")    # PENDING, APPROVED, REJECTED
    parent_feedback = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), default=_utcnow)

TimeRequest = ChildRequest

class ChildProfile(Base):
    """Hồ sơ cá nhân của trẻ để đăng nhập và áp dụng cài đặt riêng"""
    __tablename__ = "child_profiles"
    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    name = Column(String(100), nullable=False)
    avatar = Column(String(50), default="🧒")
    age = Column(Integer, default=10)
    pin = Column(String(160))  # Salted PIN hash
    daily_limit_minutes = Column(Integer, default=120)
    is_active = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now(), default=_utcnow)

class DailyApproval(Base):
    __tablename__ = "daily_approvals"

    device_id = Column(String, ForeignKey("devices.id"), primary_key=True)
    day = Column(String(10), primary_key=True)
    rule_type = Column(String(10), primary_key=True)
    target_value = Column(String(255), primary_key=True)
    minutes = Column(Integer, nullable=False)


class DailyRollover(Base):
    __tablename__ = "daily_rollover"
    id = Column(Integer, primary_key=True)
    day = Column(String(10), nullable=False)


class AlertLog(Base):
    """Nhật ký cảnh báo khi trẻ cố truy cập web lạ hoặc app bị cấm"""
    __tablename__ = "alert_logs"
    device_id = Column(String, ForeignKey("devices.id"), nullable=True)
    attempt_count = Column(Integer, default=1, server_default="1", nullable=False)
    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    target_value = Column(String(255), nullable=False)
    reason = Column(String(255), nullable=False)
    category = Column(String(50), default="UNAPPROVED_ACCESS")
    is_web = Column(Boolean, default=True)
    timestamp = Column(DateTime, server_default=func.now(), default=_utcnow)
