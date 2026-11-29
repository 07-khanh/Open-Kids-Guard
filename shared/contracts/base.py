"""Common wire primitives: closed models, UTC timestamps, bounded scalars."""

import re
from datetime import datetime, timezone
from ipaddress import ip_address
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StrictInt


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True)


def utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


Timestamp = Annotated[AwareDatetime, AfterValidator(utc)]
Seconds = Annotated[StrictInt, Field(ge=0)]
Version = Annotated[StrictInt, Field(ge=1)]
SHA256 = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]
Code = Annotated[str, Field(strict=True, pattern=r"^[a-z][a-z0-9_.-]{0,63}$")]


def domain(value: str) -> str:
    # Wire values are canonical ASCII/IDNA hostnames, never URLs, IPs or paths.
    if len(value) > 253 or value != value.lower() or value.endswith("."):
        raise ValueError("use a canonical lowercase hostname")
    labels = value.split(".")
    if len(labels) < 2 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels):
        raise ValueError("expected a hostname without URL, port, path or content")
    try:
        ip_address(value)
    except ValueError:
        return value
    raise ValueError("IP literals are not activity domains")


Domain = Annotated[str, Field(strict=True), AfterValidator(domain)]


def process_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. +()-]{0,122}\.exe", value, re.IGNORECASE):
        raise ValueError("expected a Windows executable basename, not a path or window title")
    return value


ProcessName = Annotated[str, Field(strict=True), AfterValidator(process_name)]
