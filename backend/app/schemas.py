from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Annotated, Literal, Optional, List
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


CurfewTime = Annotated[str, Field(pattern=r"^(?:[01]?[0-9]|2[0-3]):[0-5][0-9]$")]

class TelemetryCreate(BaseModel):
    app_name: str
    domain: Optional[str] = None
    duration_seconds: int = Field(ge=0)

class WebHost(BaseModel):
    host: str = Field(min_length=1, max_length=253)


class WebUsageCreate(WebHost):
    duration_seconds: int = Field(ge=1, le=120)


class CheckPermissionRequest(BaseModel):
    target: str
    rule_type: Optional[Literal["APP", "WEBSITE"]] = None


class ChildRequestCreate(BaseModel):
    request_type: str # 'PERMISSION_WEB', 'PERMISSION_APP', 'TIME_EXTENSION'
    target_detail: Optional[str] = None
    reason_from_child: Optional[str] = "Con xin phép cha mẹ"
    category: Optional[str] = None
    requested_minutes: Optional[int] = Field(default=0, ge=0, le=1440)

class ChildRequestResponse(BaseModel):
    id: int
    child_name: Optional[str] = None
    request_type: str
    target_detail: Optional[str] = None
    reason_from_child: Optional[str] = None
    status: str
    parent_feedback: Optional[str] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class RequestActionUpdate(BaseModel):
    status: Literal["APPROVED", "REJECTED"]
    parent_feedback: Optional[str] = None

# Schemas cho Thống kê thời gian sử dụng & Giới hạn thời gian
class UsageItemResponse(BaseModel):
    app_name: str
    rule_type: Literal["APP", "WEBSITE"]
    duration_minutes: int
    duration_formatted: str
    category: str
    tag: str # 'LEARNING', 'ENTERTAINMENT', 'SOCIAL', 'UTILITIES'
    icon: str
    badge_color: str
    percentage: float
    time_limit_minutes: int # Giới hạn do phụ huynh đặt (0 = Không giới hạn)
    remaining_minutes: int # Thời gian còn lại có thể dùng (phút)
    remaining_formatted: str # "Còn 35 phút" hoặc "Không giới hạn" hoặc "Đã hết giờ"
    is_expired: bool # True nếu đã dùng hết giờ giới hạn

class UsageStatsResponse(BaseModel): #default 
    total_minutes: int
    total_formatted: str
    learning_minutes: int
    learning_seconds: int = 0
    learning_formatted: str
    entertainment_minutes: int
    entertainment_seconds: int = 0
    entertainment_formatted: str
    social_minutes: int
    social_seconds: int = 0
    social_formatted: str
    utilities_minutes: int
    utilities_seconds: int = 0
    unclassified_seconds: int = 0
    adult_seconds: int = 0
    utilities_formatted: str
    is_bedtime: bool = False
    bedtime_hour: str = "22:00"
    timezone: str
    server_time: datetime
    wakeup_hour: str = "06:00"
    child_name: Optional[str] = "Chưa có hồ sơ"
    daily_limit_minutes: Optional[int] = 120
    remaining_minutes: Optional[int] = 120
    total_seconds: Optional[int] = 0
    remaining_seconds: Optional[int] = 7200
    extension_label: Optional[str] = None
    items: List[UsageItemResponse]

# Schemas cho Quy tắc cho phép / chặn Web và App
class AppWebRuleCreate(BaseModel):
    rule_type: str # 'APP' hoặc 'WEBSITE'
    target_value: str
    action: Optional[Literal["ALLOW", "ASK", "BLOCK"]] = "ALLOW"
    time_limit_minutes: Optional[int] = Field(default=60, ge=0, le=1440)

class SetLimitRequest(BaseModel):
    target_name: str
    time_limit_minutes: int

class AppWebRuleResponse(BaseModel):
    id: str
    device_id: Optional[str] = None
    rule_type: str
    target_value: str
    action: str
    time_limit_minutes: int
    used_minutes: int
    used_seconds: int = 0
    remaining_minutes: int
    remaining_formatted: str
    is_expired: bool

    model_config = ConfigDict(from_attributes=True)

# Schemas cho Thiết lập lần đầu (Onboarding Setup)
class OnboardingSetupRequest(BaseModel):
    learning_limit_minutes: int = 180
    entertainment_limit_minutes: int = 45
    bedtime: CurfewTime = "22:00"
    wakeup_time: CurfewTime = "06:00"
    allowed_sites: List[str] = ["khanacademy.org", "wikipedia.org", "duolingo.com"]
    blocked_sites: List[str] = ["youtube.com", "facebook.com", "discord.com", "tiktok.com", "roblox"]

# Schemas cho Hồ sơ trẻ em & Đăng nhập máy
class ChildProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    device_name: Optional[str] = Field(default=None, max_length=100)
    avatar: Optional[str] = "🧒"
    age: int = Field(default=10, ge=4, le=18)
    pin: str = Field(pattern=r"^[0-9]{4}$")
    daily_limit_minutes: int = Field(default=120, ge=1, le=1440)

class ChildProfileResponse(BaseModel):
    id: int
    name: str
    avatar: str
    age: int
    daily_limit_minutes: int
    is_active: bool
    created_at: Optional[datetime] = None
    device: Optional["DeviceResponse"] = None

    model_config = ConfigDict(from_attributes=True)


class ChildLoginRequest(BaseModel):
    child_id: int
    pin: str = Field(pattern=r"^[0-9]{4}$")

# Schemas cho Cảnh báo truy cập web lạ / chưa phép & AI Content Filter
class AlertLogCreate(BaseModel):
    target_value: str
    reason: Optional[str] = "Truy cập web lạ chưa được cha mẹ cho phép"
    category: Optional[str] = "UNAPPROVED_ACCESS" # 'AI_CONTENT_TEXT', 'AI_CONTENT_IMAGE', 'ANTI_TAMPER_ATTEMPT', 'UNAPPROVED_ACCESS'
    is_web: Optional[bool] = True

class AlertLogResponse(BaseModel):
    id: int
    child_name: Optional[str] = None
    attempt_count: int = 1
    target_value: str
    reason: str
    category: Optional[str] = "UNAPPROVED_ACCESS"
    is_web: bool
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)

# Schemas cho Cập nhật Khung giờ giới nghiêm
class CurfewUpdateRequest(BaseModel):
    bedtime: CurfewTime = "22:00"
    wakeup_time: CurfewTime = "06:00"
    timezone: str | None = Field(default=None, max_length=100)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value):
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("Múi giờ không hợp lệ.") from None
        return value


class CurfewResponse(BaseModel):
    bedtime: str
    wakeup_time: str
    timezone: str
    current_time: str
    server_time: datetime
    is_within_curfew: bool

# ==========================================
# SCHEMAS CHO QUẢN LÝ THIẾT BỊ & GHÉP NỐI (DEVICE PAIRING & CLOUD SYNC)
# ==========================================
class DeviceCreateRequest(BaseModel):
    device_name: str
    child_profile_id: Optional[int] = None
    daily_limit_minutes: Optional[int] = 120
    bedtime: Optional[str] = "22:00"
    wakeup_time: Optional[str] = "06:00"
    blocked_items: Optional[List[str]] = None

class DevicePairRequest(BaseModel):
    device_hwid: str
    pairing_code: str
    device_name: Optional[str] = None
    platform: Optional[str] = "Linux"
    ip_address: Optional[str] = None

class DeviceResponse(BaseModel):
    id: str
    device_name: str
    device_hwid: Optional[str] = None
    pairing_code: Optional[str] = None
    pairing_expires_at: Optional[datetime] = None
    is_paired: bool
    status: str
    child_profile_id: Optional[int] = None
    child_name: Optional[str] = None
    platform: Optional[str] = "Linux" 
    anti_tamper_active: bool = True
    content_filter_active: bool = True
    last_seen: Optional[datetime] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class DeviceConfigResponse(BaseModel):
    device_hwid: str
    device_name: str
    child_name: str

    daily_limit_minutes: int
    bedtime: str
    wakeup_time: str

    allowed_rules: List[str]
    blocked_rules: List[str]

    anti_tamper_enabled: bool = True
    content_filter_enabled: bool = True

class DevicePairResponse(DeviceConfigResponse):
    device_credential: str


# Schemas cho AI Content Filter
class ContentFilterAnalysisRequest(BaseModel):
    text_content: Optional[str] = Field(default=None, max_length=8000)
    window_title: Optional[str] = Field(default=None, max_length=512)
    url: Optional[str] = Field(default=None, max_length=2048)
    image_base64: Optional[str] = None

class ContentFilterResult(BaseModel):
    is_safe: bool
    violation_category: Optional[str] = None # 'ADULT', 'VIOLENCE', 'GAMBLING', 'TOXIC', None
    confidence: float = 0.0
    reason: Optional[str] = None
    suggested_action: str = "ALLOW" # 'ALLOW', 'BLOCK_AND_CLOSE', 'WARN'



ChildProfileResponse.model_rebuild()
