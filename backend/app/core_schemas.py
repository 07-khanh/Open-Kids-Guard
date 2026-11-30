"""Closed request models for the server core API."""
from typing import Annotated, Literal
from datetime import date
from uuid import UUID
from pydantic import Field, model_validator
from shared.contracts.base import Contract, Domain, Timestamp


class Login(Contract):
    username: Annotated[str, Field(min_length=1, max_length=100)]
    password: Annotated[str, Field(min_length=1, max_length=1024)]


class NewChild(Contract):
    name: Annotated[str, Field(min_length=1, max_length=100)]


class Pair(Contract):
    code: Annotated[str, Field(pattern=r'^[A-Z2-9]{8}$')]
    fingerprint: Annotated[str, Field(min_length=1, max_length=100)]


class Refresh(Contract):
    refresh_token: Annotated[str, Field(min_length=32, max_length=128)]


class RequestReason(Contract):
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class NewCommand(Contract):
    action: Literal['lock_now', 'unlock', 'add_15m', 'wipe_local_data', 'schedule_exception']
    expires_at: Timestamp | None = None

    @model_validator(mode='after')
    def explicit_expiry(self):
        if (self.action == 'schedule_exception') != (self.expires_at is not None):
            raise ValueError('only schedule exceptions require explicit expires_at')
        return self


class UsageObservation(Contract):
    day: date
    used_seconds: Annotated[int, Field(strict=True, ge=0)]


class RequestFeedback(Contract):
    feedback: Annotated[str, Field(min_length=1, max_length=2000)]


class SetChildPIN(Contract):
    pin: Annotated[str, Field(pattern=r'^[0-9]{6,12}$')]


class ChildLogin(SetChildPIN):
    device_id: UUID


class TimingPulse(Contract):
    # No client duration, identity, timestamp, URL or page content is accepted.
    domain: Domain | None = None
    browser: Literal['chrome.exe', 'msedge.exe'] = 'chrome.exe'


class CollectionHealth(Contract):
    gaps: Annotated[dict[str, Annotated[int, Field(strict=True, ge=0)]], Field(max_length=40)]

    @model_validator(mode='after')
    def bounded_keys(self):
        import re
        for key in self.gaps:
            if not re.fullmatch(r'(activity|security|appeal|ack|critical:(clock_rollback|clock_jump|untrusted_reboot_time|policy_rejected|tray_unavailable|dns_unavailable|queue_pressure|enforcement_fault|local_recovery|blocked_app|blocked_domain|locked|quota_warning)):(admission|retention)', key):
                raise ValueError('unknown collection-gap counter')
        return self
