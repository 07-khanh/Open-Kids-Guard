"""Heartbeat and urgent command wire contracts; no transport implementation."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, model_validator

from .base import Code, Contract, Seconds, Timestamp, Version


HEARTBEAT_INTERVAL_SECONDS = 60
URGENT_COMMAND_DEADLINE_SECONDS = 5


class QuotaSnapshot(Contract):
    period_id: UUID
    day: date
    limit_seconds: Seconds
    used_seconds: Seconds
    remaining_seconds: Seconds

    @model_validator(mode="after")
    def validate_remaining(self):
        if self.remaining_seconds != max(0, self.limit_seconds - self.used_seconds):
            raise ValueError("remaining quota must match the authoritative total")
        return self


class CommandBase(Contract):
    schema_version: Literal[1] = 1
    command_id: UUID
    device_id: UUID
    child_id: UUID
    sequence: Version
    issued_at: Timestamp
    expires_at: Timestamp

    @model_validator(mode="after")
    def valid_window(self):
        if self.expires_at <= self.issued_at:
            raise ValueError("command expiry must follow issue time")
        return self


class LockNow(CommandBase):
    action: Literal["lock_now"]


class Unlock(CommandBase):
    action: Literal["unlock"]


class Add15Minutes(CommandBase):
    action: Literal["add_15m"]
    # This changes the shared child budget; device_id is the delivery target.
    added_seconds: Literal[900] = 900
    scope: Literal["child_daily_quota"] = "child_daily_quota"
    period_id: UUID


class WipeLocalData(CommandBase):
    action: Literal["wipe_local_data"]
    deletion_id: UUID


class ScheduleException(CommandBase):
    action: Literal['schedule_exception']
    scope: Literal['device_schedule'] = 'device_schedule'


Command = Annotated[LockNow | Unlock | Add15Minutes | WipeLocalData | ScheduleException, Field(discriminator="action")]


class CommandAcknowledgement(Contract):
    command_id: UUID
    device_id: UUID
    sequence: Version
    ts: Timestamp
    status: Literal["pending", "applied", "expired", "failed"]
    error_code: Code | None = None

    @model_validator(mode="after")
    def failure_code(self):
        if (self.status == "failed") != (self.error_code is not None):
            raise ValueError("only failed acknowledgements require an error code")
        return self


class HeartbeatRequest(Contract):
    schema_version: Literal[1] = 1
    device_id: UUID
    child_id: UUID
    ts: Timestamp
    policy_version: Annotated[StrictInt, Field(ge=0)]
    period_id: UUID
    local_used_seconds: Seconds
    last_command_sequence: Annotated[StrictInt, Field(ge=0)]
    tray_visible: StrictBool
    acknowledgements: tuple[CommandAcknowledgement, ...] = ()

    @model_validator(mode="after")
    def own_acknowledgements(self):
        if any(ack.device_id != self.device_id for ack in self.acknowledgements):
            raise ValueError("acknowledgement belongs to a different device")
        if len({ack.command_id for ack in self.acknowledgements}) != len(self.acknowledgements):
            raise ValueError("duplicate acknowledgement")
        return self


class HeartbeatResponse(Contract):
    schema_version: Literal[1] = 1
    device_id: UUID
    child_id: UUID
    server_time: Timestamp
    heartbeat_interval_sec: Literal[60] = HEARTBEAT_INTERVAL_SECONDS
    latest_policy_version: Version
    quota: QuotaSnapshot
    commands: Annotated[tuple[Command, ...], Field(max_length=100)] = ()

    @model_validator(mode="after")
    def own_commands(self):
        if any((c.device_id, c.child_id) != (self.device_id, self.child_id) for c in self.commands):
            raise ValueError("command ownership mismatch")
        sequences = [c.sequence for c in self.commands]
        if sequences != sorted(set(sequences)) or len({c.command_id for c in self.commands}) != len(self.commands):
            raise ValueError("commands must have unique IDs and increasing sequences")
        return self
