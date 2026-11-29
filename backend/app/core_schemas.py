"""Closed request models for the server core API."""
from typing import Annotated, Literal
from datetime import date
from pydantic import Field
from shared.contracts.base import Contract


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
    action: Literal['lock_now', 'unlock', 'add_15m', 'wipe_local_data']


class UsageObservation(Contract):
    day: date
    used_seconds: Annotated[int, Field(strict=True, ge=0)]


class RequestFeedback(Contract):
    feedback: Annotated[str, Field(min_length=1, max_length=2000)]
