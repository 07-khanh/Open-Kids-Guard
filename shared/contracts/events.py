"""F3 activity fields are closed; delivery metadata and security records are separate."""

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, IPvAnyAddress, TypeAdapter, model_validator

from .base import Code, Contract, Domain, ProcessName, SHA256, Seconds, Timestamp
from .identity import Principal, Role
from .policy import AnyPolicy, Policy, DomainCategory


class ActivityType(StrEnum):
    APP_START = "app_start"
    APP_STOP = "app_stop"
    DOMAIN_QUERY = "domain_query"
    BLOCKED_APP = "blocked_app"
    BLOCKED_DOMAIN = "blocked_domain"
    QUOTA_WARNING = "quota_warning"
    LOCKED = "locked"
    UNLOCK_REQUEST = "unlock_request"
    OVERRIDE_GRANTED = "override_granted"


class ActivityEvent(Contract):
    ts: Timestamp
    device_id: UUID
    child_id: UUID
    type: ActivityType
    subject: Annotated[str, Field(strict=True, min_length=1, max_length=253)]
    duration_sec: Seconds
    policy_id: UUID

    @model_validator(mode="after")
    def minimal_subject(self):
        if self.type in {ActivityType.DOMAIN_QUERY, ActivityType.BLOCKED_DOMAIN}:
            TypeAdapter(Domain).validate_python(self.subject)
        elif self.type in {ActivityType.APP_START, ActivityType.APP_STOP, ActivityType.BLOCKED_APP}:
            TypeAdapter(ProcessName).validate_python(self.subject)
        elif self.subject != "mmt-agent.exe":
            raise ValueError("machine-level events use the fixed agent basename")
        if self.type not in {ActivityType.APP_STOP, ActivityType.DOMAIN_QUERY} and self.duration_sec != 0:
            raise ValueError("only completed app/domain intervals carry usage duration")
        return self


class DeliveredEvent(Contract):
    idempotency_key: UUID
    event: ActivityEvent
    # Optional v1 envelope extensions alongside the closed seven F3 fields:
    # - attribution_category: classification made before PSL minimization (no full host).
    # - block_source: distinguishes DNS-level blocks from confirmed browser navigations.
    # - app_sha256: verified executable SHA-256 for renamed-binary identity grouping (no path).
    attribution_category: DomainCategory | None = None
    block_source: Literal["dns_filter", "browser_navigation"] | None = None
    app_sha256: SHA256 | None = None

    @model_validator(mode='after')
    def domain_interval_only(self):
        if self.attribution_category is not None and (self.event.type != ActivityType.DOMAIN_QUERY or not self.event.duration_sec):
            raise ValueError('category attribution requires a measured domain interval')
        if self.block_source is not None and self.event.type != ActivityType.BLOCKED_DOMAIN:
            raise ValueError('block source metadata requires a blocked_domain event')
        if self.app_sha256 is not None and self.event.type not in {
            ActivityType.APP_START, ActivityType.APP_STOP, ActivityType.BLOCKED_APP
        }:
            raise ValueError('executable identity metadata requires an application event')
        return self


class ActivityBatch(Contract):
    schema_version: Literal[1] = 1
    batch_id: UUID
    device_id: UUID
    child_id: UUID
    events: Annotated[tuple[DeliveredEvent, ...], Field(min_length=1, max_length=500)]

    @model_validator(mode="after")
    def consistent_batch(self):
        if len({entry.idempotency_key for entry in self.events}) != len(self.events):
            raise ValueError("duplicate idempotency keys in batch")
        if any((entry.event.device_id, entry.event.child_id) != (self.device_id, self.child_id) for entry in self.events):
            raise ValueError("mixed device/child batch")
        return self


class EventReceipt(Contract):
    idempotency_key: UUID
    status: Literal["accepted", "duplicate", "conflict", "deleted_profile"]


class BatchReceipt(Contract):
    batch_id: UUID
    receipts: tuple[EventReceipt, ...]


class AuditSnapshot(Contract):
    """Allowlisted change data; never an arbitrary request/DB dump or secret."""
    policy: AnyPolicy | None = None
    role: Role | None = None
    child_id: UUID | None = None
    device_id: UUID | None = None
    enabled: bool | None = None
    grant_seconds: Seconds | None = None
    schedule_expires_at: Timestamp | None = None
    request_id: UUID | None = None
    request_status: Literal['pending', 'answered', 'approved', 'denied'] | None = None
    command_action: Literal['lock_now', 'unlock', 'add_15m', 'schedule_exception',
                            'wipe_local_data', 'reply', 'deny', 'allow_domain', 'allow_app'] | None = None


class AuditLog(Contract):
    audit_id: UUID
    ts: Timestamp
    actor: Principal
    source_ip: IPvAnyAddress
    parent_id: UUID
    child_id: UUID | None = None
    action: Literal["policy_changed", "device_enrolled", "device_revoked", "role_changed",
                    "override_granted", "data_deleted", "credentials_reset", "command_issued",
                    "request_reviewed", "child_created", "pairing_created"]
    before: AuditSnapshot | None
    after: AuditSnapshot | None


class SecurityEvent(Contract):
    security_event_id: UUID
    ts: Timestamp
    device_id: UUID
    child_id: UUID
    type: Literal["clock_rollback", "clock_jump", "untrusted_reboot_time", "policy_rejected",
                  "tray_unavailable", "dns_unavailable", "queue_pressure", "enforcement_fault", "local_recovery"]
    policy_id: UUID | None = None
    reason_code: Code


class ClockTamperEvent(SecurityEvent):
    type: Literal["clock_rollback", "clock_jump", "untrusted_reboot_time"]
    previous_wall_time: Timestamp
    observed_wall_time: Timestamp
    elapsed_monotonic_sec: Seconds


class SecurityBatch(Contract):
    events: Annotated[tuple[ClockTamperEvent | SecurityEvent, ...], Field(min_length=1, max_length=500)]

    @model_validator(mode='after')
    def unique_ids(self):
        if len({e.security_event_id for e in self.events}) != len(self.events):
            raise ValueError('duplicate security event IDs')
        if any(event.type in {'clock_rollback', 'clock_jump', 'untrusted_reboot_time'} and
               not isinstance(event, ClockTamperEvent) for event in self.events):
            raise ValueError('clock events require trusted diagnostic fields')
        return self
