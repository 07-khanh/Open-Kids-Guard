"""GENERATED FILE — DO NOT EDIT MANUALLY.

Source: design-system/tokens.json & design-system/terminology.json
Regenerate with: python design-system/generate.py
"""
from __future__ import annotations

DESIGN_SYSTEM_VERSION: str = '1.0.0'

COLORS: dict[str, str] = {
    "canvas": "#F5F7FA",
    "surface": "#FFFFFF",
    "subtle": "#F8F9FC",
    "border": "#E5E8EF",
    "border_subtle": "#EDF0F5",
    "border_strong": "#CBD5E1",
    "text_primary": "#1E2433",
    "text_secondary": "#475569",
    "text_muted": "#5A6577",
    "on_primary": "#FFFFFF",
    "primary": "#2E54DB",
    "primary_hover": "#2344BC",
    "primary_soft": "#EEF2FF",
    "primary_tint": "#F0F4FF",
    "primary_outline": "#C7D2FE",
    "amber": "#F6B91E",
    "amber_soft": "#FEF6E0",
    "amber_hover": "#B45309",
    "amber_ink": "#92400E",
    "amber_border": "#FDE68A",
    "success": "#2EC46C",
    "success_soft": "#E9F9F0",
    "success_hover": "#15803D",
    "success_ink": "#166534",
    "success_border": "#A7F3D0",
    "danger": "#EF4444",
    "danger_solid": "#DC2626",
    "danger_soft": "#FEECEC",
    "danger_ink": "#B91C1C",
    "danger_border": "#FECACA",
    "neutral_bg": "#F1F5F9",
    "neutral_ink": "#475569",
    "neutral_border": "#CBD5E1",
    "track": "#EEF1F6",
    "disabled_bg": "#EEF1F6",
    "disabled_fg": "#64748B"
}

SPACING: dict[str, int] = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
    "2xl": 32,
    "3xl": 48
}

RADII: dict[str, int] = {
    "sm": 6,
    "md": 10,
    "lg": 14,
    "xl": 18,
    "pill": 9999
}

DESKTOP_TYPOGRAPHY: dict[str, object] = {
    "windowsFamily": "Segoe UI",
    "macFamily": "SF Pro Text",
    "linuxFamily": "DejaVu Sans",
    "windowsMono": "Consolas",
    "macMono": "Menlo",
    "linuxMono": "DejaVu Sans Mono",
    "scale": {
        "brand": {
            "size": 12,
            "weight": "bold"
        },
        "title": {
            "size": 14,
            "weight": "bold"
        },
        "section": {
            "size": 11,
            "weight": "bold"
        },
        "cardLabel": {
            "size": 9,
            "weight": "bold"
        },
        "hero": {
            "size": 22,
            "weight": "bold"
        },
        "body": {
            "size": 10,
            "weight": "normal"
        },
        "bodyBold": {
            "size": 10,
            "weight": "bold"
        },
        "caption": {
            "size": 9,
            "weight": "normal"
        },
        "pill": {
            "size": 9,
            "weight": "bold"
        },
        "button": {
            "size": 10,
            "weight": "bold"
        },
        "mono": {
            "size": 9,
            "weight": "normal"
        }
    }
}

TERMINOLOGY: dict[str, object] = {
    "$schema": "https://openguardkids.local/schemas/terminology.v1.json",
    "meta": {
        "locale": "vi-VN",
        "version": "1.0.0",
        "description": "Canonical Vietnamese user-facing terminology shared across Parent Web, Child Web, Browser Extension, and Windows Companion."
    },
    "brand": {
        "productName": "OpenGuard Kids",
        "tagline": "Đồng hành cùng con dùng máy tính an toàn và minh bạch",
        "parentDashboard": "Bảng điều khiển phụ huynh",
        "childPortal": "Góc của con",
        "extensionTitle": "OpenGuard Kids — Bảo vệ trình duyệt",
        "companionTitle": "OpenGuard Kids"
    },
    "connectivity": {
        "online": "Trực tuyến",
        "onlineCompanion": "Đang kết nối",
        "offline": "Ngoại tuyến",
        "neverConnected": "Chưa kết nối",
        "noDevice": "Chưa có thiết bị",
        "disconnected": "Chưa kết nối",
        "connecting": "Đang kết nối…",
        "expired": "Hết hạn",
        "lastContactLabel": "Kết nối gần nhất"
    },
    "policySync": {
        "notApplied": "Chưa áp dụng quy tắc",
        "unsavedChanges": "Có thay đổi chưa lưu",
        "waitingDevice": "Đã lưu · Chờ thiết bị kết nối",
        "pendingSync": "Đang chờ máy con đồng bộ",
        "applied": "Đã áp dụng",
        "syncedShort": "Đã đồng bộ",
        "waitingSyncShort": "Chờ đồng bộ",
        "saveAndApplyAction": "Lưu & áp dụng"
    },
    "enforcement": {
        "manualLocked": "Đang khóa thủ công",
        "manualUnlocked": "Đã mở khóa thủ công",
        "scheduledAndLimited": "Theo lịch & giới hạn",
        "expiredFailOpen": "Tạm ngưng hạn chế (hết hạn ngoại tuyến)"
    },
    "screenTime": {
        "remainingToday": "Còn lại hôm nay",
        "remainingTodayChild": "Thời gian còn lại",
        "usedToday": "Đã dùng hôm nay",
        "dailyLimit": "Giới hạn hôm nay",
        "weeklyScheduleTitle": "Lịch sử dụng hàng tuần",
        "appGroupLimitsTitle": "Giới hạn theo nhóm ứng dụng",
        "noLimit": "Không giới hạn"
    },
    "requests": {
        "statuses": {
            "pending": "Đang chờ",
            "approved": "Đã duyệt",
            "denied": "Đã từ chối",
            "answered": "Đã phản hồi"
        },
        "childStatuses": {
            "pending": "Đang chờ bố mẹ",
            "approved": "Bố mẹ đã đồng ý",
            "denied": "Bố mẹ chưa đồng ý",
            "answered": "Bố mẹ đã phản hồi"
        },
        "kinds": {
            "time": "Xin thêm giờ",
            "appeal": "Báo chặn nhầm",
            "other": "Yêu cầu của con"
        },
        "pageTitle": "Yêu cầu của con"
    },
    "blocking": {
        "appBlocked": "Ứng dụng đang bị chặn",
        "domainBlocked": "Trang web đang bị chặn",
        "ageInappropriate": "Nội dung không phù hợp lứa tuổi",
        "askRequired": "Trang này cần xin phép",
        "quotaExhausted": "Đã hết thời gian sử dụng hôm nay",
        "siteQuotaExhausted": "Trang web đã hết thời gian hôm nay",
        "curfewActive": "Đang ngoài khung giờ cho phép",
        "alwaysAllowedSafety": "Trang học tập & an toàn luôn được phép",
        "ruleAuthorLabel": "Người đặt quy tắc"
    },
    "enrollment": {
        "connectDevice": "Kết nối thiết bị mới",
        "repairDevice": "Ghép đôi lại thiết bị",
        "revokeDevice": "Gỡ kết nối & thu hồi quyền",
        "consentHistoryTitle": "Lịch sử xác nhận ghép đôi",
        "oneTimeCodeHint": "Mã dùng một lần",
        "verifyFingerprintTitle": "Vân tay chứng chỉ máy chủ (SHA-256)"
    },
    "categories": {
        "education": "Giáo dục",
        "entertainment": "Giải trí",
        "social": "Mạng xã hội",
        "games": "Trò chơi",
        "age_inappropriate": "Không phù hợp lứa tuổi",
        "unclassified": "Chưa phân loại"
    },
    "appGroups": {
        "study": "Học tập",
        "games": "Trò chơi",
        "entertainment": "Giải trí",
        "social": "Mạng xã hội",
        "other": "Khác"
    },
    "systemApps": {
        "groupLabel": "Ứng dụng hệ thống & nền",
        "showAction": "Hiện ứng dụng hệ thống & nền",
        "hideAction": "Ẩn ứng dụng hệ thống & nền"
    },
    "ruleActions": {
        "allow": "Cho phép",
        "ask": "Cần xin phép",
        "block": "Chặn"
    },
    "commands": {
        "actions": {
            "lock_now": "Khóa máy ngay",
            "unlock": "Mở khóa thủ công",
            "add_15m": "Thêm 15 phút",
            "schedule_exception": "Cho phép ngoài lịch",
            "wipe_local_data": "Xóa dữ liệu trên máy con",
            "reply": "Gửi phản hồi",
            "deny": "Từ chối yêu cầu",
            "allow_domain": "Cho phép trang web",
            "allow_app": "Cho phép ứng dụng"
        },
        "states": {
            "pending": "Đang chờ máy con",
            "applied": "Đã áp dụng",
            "expired": "Hết hạn",
            "failed": "Thất bại"
        },
        "errorHints": {
            "tray_unavailable": "Biểu tượng ứng dụng chưa hiển thị trên khay hệ thống",
            "untrusted_command_time": "Đồng hồ máy con bị lệch giờ",
            "quota_period_mismatch": "Đã chuyển sang ngày mới",
            "command_effect_failed": "Không thực thi được trên máy con"
        },
        "historyTitle": "Lịch sử điều khiển"
    },
    "audit": {
        "sectionTitle": "Lịch sử thay đổi quy tắc",
        "technicalDetails": "Thông tin kỹ thuật",
        "actions": {
            "policy_changed": "Cập nhật quy tắc sử dụng",
            "override_granted": "Cấp thêm thời gian / Ngoại lệ lịch",
            "command_issued": "Điều khiển thiết bị từ xa",
            "request_reviewed": "Phản hồi yêu cầu của con",
            "device_enrolled": "Kết nối thiết bị mới",
            "device_revoked": "Gỡ kết nối thiết bị",
            "credentials_reset": "Cập nhật mã PIN Góc của con",
            "role_changed": "Thay đổi quyền tài khoản",
            "child_created": "Tạo hồ sơ của con",
            "pairing_created": "Tạo mã kết nối thiết bị",
            "data_deleted": "Xóa dữ liệu hồ sơ của con"
        },
        "roles": {
            "parent": "Phụ huynh",
            "child-view": "Trẻ em",
            "admin": "Quản trị viên",
            "system": "Hệ thống"
        }
    },
    "dataStates": {
        "loading": "Đang tải dữ liệu…",
        "noTelemetryYet": "Chưa có dữ liệu",
        "notRecorded": "Chưa ghi nhận",
        "emptyDefault": "Chưa có dữ liệu.",
        "loadError": "Không thể tải dữ liệu. Vui lòng thử lại.",
        "savedSuccess": "Đã lưu thành công."
    },
    "extension": {
        "badges": {
            "connected": {
                "text": "ON",
                "tone": "success",
                "title": "OpenGuard Kids: Bảo vệ trình duyệt đang hoạt động",
                "label": "Đang bảo vệ · Đã đồng bộ quy tắc"
            },
            "offline_cached": {
                "text": "OFFL",
                "tone": "warning",
                "title": "OpenGuard Kids: Ngoại tuyến — đang dùng quy tắc đã lưu",
                "label": "Ngoại tuyến · Đang dùng quy tắc đã lưu"
            },
            "awaiting_policy": {
                "text": "WAIT",
                "tone": "primary",
                "title": "OpenGuard Kids: Đã kết nối — đang chờ phụ huynh áp dụng quy tắc",
                "label": "Đã kết nối · Chờ áp dụng quy tắc"
            },
            "expired": {
                "text": "EXP",
                "tone": "warning",
                "title": "OpenGuard Kids: Quy tắc ngoại tuyến đã hết hạn — tạm ngưng chặn",
                "label": "Hết hạn · Đã tạm ngưng hạn chế"
            },
            "disconnected": {
                "text": "OFF",
                "tone": "warning",
                "title": "OpenGuard Kids: Chưa kết nối — mở Góc của con để kết nối lại",
                "label": "Chưa kết nối · Chưa đồng bộ trình duyệt"
            }
        }
    }
}
