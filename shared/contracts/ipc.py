"""Authenticated loopback HTTP interface contract, not a running HTTP server."""

import secrets
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, StrictBool, TypeAdapter, field_validator, model_validator

from .base import Code, Contract, Domain, ProcessName, Seconds, Timestamp


IPC_HOST = "127.0.0.1"
IPC_PORT = 8765
IPC_ORIGIN = f"http://{IPC_HOST}:{IPC_PORT}"
TRAY_HEARTBEAT_SECONDS = 5
TRAY_RECOVERY_SECONDS = 15


class LocalSession(Contract):
    session_id: UUID
    windows_session_id: Annotated[int, Field(strict=True, ge=0)]
    user_sid: Annotated[str, Field(strict=True, pattern=r"^S-1-(?:[0-9]+-)*[0-9]+$")]
    issued_at: Timestamp
    token: SecretStr

    @field_validator("token")
    @classmethod
    def token_format(cls, value):
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", value.get_secret_value()):
            raise ValueError("expected a 256-bit URL-safe session token")
        return value


def require_local_session(session: LocalSession, *, peer_host: str, host_header: str,
                          origin: str | None, authorization: str | None,
                          session_id: UUID, windows_session_id: int) -> None:
    """Fail closed on peer, Host, Origin, token or session mismatch; no CORS wildcard."""
    expected = "Bearer " + session.token.get_secret_value()
    if (peer_host != IPC_HOST or host_header != f"{IPC_HOST}:{IPC_PORT}"
            or origin not in {None, IPC_ORIGIN} or session_id != session.session_id
            or windows_session_id != session.windows_session_id
            or not secrets.compare_digest((authorization or "").encode(), expected.encode())):
        raise PermissionError("invalid local session")


class RemainingTime(Contract):
    session_id: UUID
    child_id: UUID
    remaining_seconds: Seconds
    source: Literal["online_shared", "offline_local", "expired_fail_open"]
    locked: StrictBool


class BlockExplanation(Contract):
    explanation_id: UUID
    session_id: UUID
    target_type: Literal["app", "domain"]
    subject: str
    reason_code: Literal["parent_rule", "category_rule", "daily_quota", "schedule", "manual_lock"]
    rule_author: Literal["parent"] = "parent"
    policy_id: UUID

    @field_validator("subject")
    @classmethod
    def safe_subject(cls, value, info):
        TypeAdapter(ProcessName if info.data.get("target_type") == "app" else Domain).validate_python(value)
        return value


class ChildAppeal(Contract):
    request_id: UUID
    session_id: UUID
    kind: Literal["request_more_time", "appeal_block"]
    target_type: Literal["app", "domain"] | None = None
    subject: str | None = None

    @field_validator("subject")
    @classmethod
    def minimal_subject(cls, value, info):
        if value is not None:
            TypeAdapter(ProcessName if info.data.get("target_type") == "app" else Domain).validate_python(value)
        return value

    @property
    def label(self) -> str:
        return "Xin them gio" if self.kind == "request_more_time" else "Con nghi trang nay bi chan nham"

    # No child_id/role supplied by the caller: the service resolves authenticated scope.
    @model_validator(mode="after")
    def target_required(self):
        if self.kind == "appeal_block" and (self.target_type is None or self.subject is None):
            raise ValueError("block appeal requires a target")
        if self.kind == "request_more_time" and (self.target_type is not None or self.subject is not None):
            raise ValueError("overall time requests must not carry a target")
        return self


class AppealReceipt(Contract):
    request_id: UUID
    status: Literal["queued"] = "queued"


class TrayHeartbeat(Contract):
    session_id: UUID
    ts: Timestamp
    icon_visible: StrictBool


class TrayState(Contract):
    session_id: UUID
    state: Literal["visible", "recovering", "stopped"]
    reason_code: Code | None = None


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str
    request_model: type[Contract] | None
    response_model: type[Contract]


# Every endpoint requires the local bearer token and session binding.
# UI polls the next explanation; arbitrary callers cannot trigger popup execution.
IPC_ENDPOINTS = (
    Endpoint("GET", "/v1/tray/remaining-time", None, RemainingTime),
    Endpoint("GET", "/v1/tray/block-explanation", None, BlockExplanation),
    Endpoint("POST", "/v1/tray/appeals", ChildAppeal, AppealReceipt),
    Endpoint("POST", "/v1/tray/heartbeat", TrayHeartbeat, TrayState),
)
