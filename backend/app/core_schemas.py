"""Closed request models for the server core API."""
from typing import Annotated, Literal
from datetime import date
from uuid import UUID
from pydantic import Field, model_validator
from shared.contracts.base import Contract, Domain, Timestamp, ProcessName, SHA256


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
    target_type: Literal['domain', 'app', 'time', 'unlock'] | None = None
    domain: Domain | None = None
    process_name: ProcessName | None = None
    block_kind: Literal['blocked', 'adult', 'ask', 'expired', 'daily', 'curfew'] | None = None

    @model_validator(mode='after')
    def consistent_context(self):
        if self.domain is not None and self.process_name is not None:
            raise ValueError('request cannot specify both domain and process_name')
        if self.domain is not None and self.target_type not in (None, 'domain'):
            raise ValueError('domain context requires target_type="domain"')
        if self.process_name is not None and self.target_type not in (None, 'app'):
            raise ValueError('app context requires target_type="app"')
        return self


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


class RequestReview(Contract):
    feedback: Annotated[str, Field(max_length=2000)] = ''
    action: Literal['reply', 'deny', 'unlock', 'add_15m', 'allow_domain', 'allow_app']
    device_id: UUID | None = None
    domain: Domain | None = None
    process_name: ProcessName | None = None
    sha256: SHA256 | None = None

    @model_validator(mode='after')
    def explicit_domain(self):
        if self.action == 'reply' and not (self.feedback or '').strip():
            raise ValueError('feedback is required for reply action')
        if self.action != 'allow_domain' and self.domain is not None:
            raise ValueError('domain is only for explicit domain approval')
        if self.action != 'allow_app' and (self.process_name is not None or self.sha256 is not None):
            raise ValueError('executable identity is only for app approval')
        return self


class SetChildPIN(Contract):
    pin: Annotated[str, Field(pattern=r'^[0-9]{6,12}$')]


class ChildLogin(SetChildPIN):
    device_id: UUID


class TimingPulse(Contract):
    # No client duration, identity, timestamp, URL or page content is accepted.
    domain: Domain | None = None
    browser: Literal['chrome.exe', 'msedge.exe'] = 'chrome.exe'
    navigation_enforcing: bool = False
    policy_version: Annotated[int, Field(strict=True, ge=1)] | None = None


class BlockedNavigationReport(Contract):
    # Confirmed browser main-frame navigation block only (registrable domain, never URL/path).
    domain: Domain
    kind: Literal['blocked', 'adult', 'ask', 'expired', 'daily', 'curfew'] = 'blocked'


class DiscoveredAppItem(Contract):
    # Path-free verified executable identity reported by the paired Agent.
    process_name: ProcessName
    sha256: SHA256
    display_name: Annotated[str, Field(strict=True, min_length=1, max_length=100)]
    source: Literal['installed', 'running', 'both'] = 'running'
    available: bool = True
    observed_names: Annotated[tuple[ProcessName, ...], Field(max_length=16)] = ()
    last_seen: Timestamp | None = None

    @model_validator(mode='after')
    def no_path_in_display_name(self):
        if '\\' in self.display_name or '/' in self.display_name:
            raise ValueError('display_name must not contain filesystem paths')
        return self


class AppInventoryReport(Contract):
    apps: Annotated[tuple[DiscoveredAppItem, ...], Field(max_length=250)]

    @model_validator(mode='after')
    def unique_sha256(self):
        if len({item.sha256 for item in self.apps}) != len(self.apps):
            raise ValueError('duplicate executable SHA-256 in inventory')
        return self


class CollectionHealth(Contract):
    gaps: Annotated[dict[str, Annotated[int, Field(strict=True, ge=0)]], Field(max_length=40)]

    @model_validator(mode='after')
    def bounded_keys(self):
        import re
        for key in self.gaps:
            if not re.fullmatch(r'(activity|security|appeal|ack|critical:(clock_rollback|clock_jump|untrusted_reboot_time|policy_rejected|tray_unavailable|dns_unavailable|queue_pressure|enforcement_fault|local_recovery|blocked_app|blocked_domain|locked|quota_warning)):(admission|retention)', key):
                raise ValueError('unknown collection-gap counter')
        return self
