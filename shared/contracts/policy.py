"""Signed policy v1. No key generation, disk I/O, network calls or enforcement."""

import base64
import binascii
import json
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal, Mapping
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import Field, StrictInt, ValidationError, field_validator, model_serializer, model_validator

from .base import Code, Contract, Domain, ProcessName, SHA256, Timestamp, Version


OFFLINE_TTL = timedelta(days=7)
WeeklyBitmap = Annotated[str, Field(strict=True, pattern=r"^[01]{336}$")]
DailySeconds = Annotated[StrictInt, Field(ge=0, le=86400)]


class DomainCategory(StrEnum):
    EDUCATION = "education"
    ENTERTAINMENT = "entertainment"
    SOCIAL = "social"
    GAMES = "games"
    AGE_INAPPROPRIATE = "age_inappropriate"
    UNCLASSIFIED = "unclassified"


class AppGroup(StrEnum):
    STUDY = "study"
    GAMES = "games"
    ENTERTAINMENT = "entertainment"
    SOCIAL = "social"
    OTHER = "other"


class RuleAction(StrEnum):
    ALLOW = "allow"
    ASK = "ask"
    BLOCK = "block"


class DailyQuotas(Contract):
    weekday_seconds: DailySeconds
    weekend_seconds: DailySeconds


class AppRule(Contract):
    process_name: ProcessName
    sha256: SHA256
    action: RuleAction
    daily_limit_seconds: DailySeconds | None = None
    group: AppGroup | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        data = handler(self)
        if data.get("group") is None:
            data.pop("group", None)
        return data


class AppGroupRule(Contract):
    group: AppGroup
    daily_limit_seconds: DailySeconds | None = None


class DomainRule(Contract):
    domain: Domain
    category: DomainCategory
    action: RuleAction
    include_subdomains: Literal[True] = True
    daily_limit_seconds: DailySeconds | None = None


class CategoryRule(Contract):
    category: DomainCategory
    action: RuleAction
    daily_limit_seconds: DailySeconds | None = None


class NT6Allowlist(Contract):
    # No disable flag; omission or replacement of permanent entries is invalid.
    school_portals: Annotated[tuple[Domain, ...], Field(min_length=1)]
    hotline_domain: Literal["tongdai111.vn"] = "tongdai111.vn"
    os_emergency: Literal[True] = True


class LegacyNT6Allowlist(Contract):
    """Read-only compatibility schema for v1 policies signed before the tongdai111.vn correction.

    Preserves original signed payload bytes for Ed25519 verification only.
    Runtime enforcers never grant an exemption for 111.vn; effective safety exemptions
    always come from PERMANENT_SAFE (tongdai111.vn, moet.gov.vn, bocongan.gov.vn).
    """
    school_portals: Annotated[tuple[Domain, ...], Field(min_length=1)]
    hotline_domain: Literal["111.vn"]
    os_emergency: Literal[True] = True


class SafeSearchMapping(Contract):
    provider: Literal["google", "bing"]
    query_domains: Annotated[tuple[Domain, ...], Field(min_length=1)]
    cname: Domain

    @model_validator(mode="after")
    def validate_provider(self):
        targets = {"google": "forcesafesearch.google.com", "bing": "strict.bing.com"}
        if self.cname != targets[self.provider] or len(set(self.query_domains)) != len(self.query_domains):
            raise ValueError("invalid or duplicate SafeSearch mapping")
        return self


class _PolicyBody(Contract):
    schema_version: Literal[1] = 1
    policy_id: UUID
    parent_id: UUID
    child_id: UUID
    device_id: UUID
    policy_version: Version
    key_id: Code
    issued_at: Timestamp
    expires_at: Timestamp
    timezone: str = "Asia/Ho_Chi_Minh"
    daily_quotas: DailyQuotas
    weekly_schedule: WeeklyBitmap
    app_rules: tuple[AppRule, ...] = ()
    app_group_rules: tuple[AppGroupRule, ...] = ()
    domain_rules: tuple[DomainRule, ...] = ()
    category_rules: Annotated[tuple[CategoryRule, ...], Field(min_length=6, max_length=6)]
    safesearch: Annotated[tuple[SafeSearchMapping, ...], Field(min_length=2, max_length=2)]

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("unknown IANA timezone") from None
        return value

    @model_validator(mode="after")
    def consistent_policy(self):
        if self.expires_at - self.issued_at != OFFLINE_TTL:
            raise ValueError("policy TTL must be exactly seven days")
        categories = {rule.category for rule in self.category_rules}
        if categories != set(DomainCategory):
            raise ValueError("each of the six categories must occur exactly once")
        if {item.provider for item in self.safesearch} != {"google", "bing"}:
            raise ValueError("both supported SafeSearch providers are required")
        if len({r.domain for r in self.domain_rules}) != len(self.domain_rules):
            raise ValueError("duplicate domain rules")
        app_ids = {(r.process_name.lower(), r.sha256) for r in self.app_rules}
        if len(app_ids) != len(self.app_rules):
            raise ValueError("duplicate executable rules")
        if len({r.group for r in self.app_group_rules}) != len(self.app_group_rules):
            raise ValueError("duplicate application group rules")
        return self


class Policy(_PolicyBody):
    nt6_allowlist: NT6Allowlist


class LegacyPolicy(_PolicyBody):
    """Existing schema_version=1 policy signed with the historical 111.vn literal."""
    nt6_allowlist: LegacyNT6Allowlist


AnyPolicy = Policy | LegacyPolicy


class SignedPolicyEnvelope(Contract):
    policy: AnyPolicy
    signature: Annotated[str, Field(strict=True, min_length=88, max_length=88)]

    @field_validator("signature")
    @classmethod
    def valid_signature(cls, value):
        try:
            raw = base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error):
            raise ValueError("signature must be standard base64") from None
        if len(raw) != 64 or base64.b64encode(raw).decode("ascii") != value:
            raise ValueError("expected a canonical 64-byte Ed25519 signature")
        return value


def policy_signing_bytes(policy: AnyPolicy) -> bytes:
    """MMT v1 canonical JSON: sorted keys, compact separators, ASCII escapes, UTC."""
    model = LegacyPolicy if isinstance(policy, LegacyPolicy) else Policy
    validated = model.model_validate(policy.model_dump(mode="json"))
    data = validated.model_dump(mode="json")
    # Preserve byte-for-byte Ed25519 compatibility for previously signed v1
    # policies that do not configure optional desktop application groups.
    if not data.get("app_group_rules"):
        data.pop("app_group_rules", None)
    for rule in data.get("app_rules", ()):
        if rule.get("group") is None:
            rule.pop("group", None)
    return json.dumps(data, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


def sign_policy(policy: Policy, private_key: Ed25519PrivateKey) -> SignedPolicyEnvelope:
    if not isinstance(policy, Policy):
        raise TypeError("new policy signatures require canonical Policy with hotline_domain='tongdai111.vn'")
    validated = Policy.model_validate(policy.model_dump(mode="json"))
    return SignedPolicyEnvelope(policy=validated, signature=base64.b64encode(
        private_key.sign(policy_signing_bytes(validated))).decode("ascii"))


class PolicyVerificationError(ValueError):
    """Invalid policy, signature, binding, lifetime or rollback."""


def verify_policy(envelope: SignedPolicyEnvelope, trusted_keys: Mapping[str, Ed25519PublicKey], *,
                  now: datetime, expected_parent_id: UUID, expected_child_id: UUID,
                  expected_device_id: UUID, minimum_version: int) -> AnyPolicy:
    # Revalidate even model_copy/model_construct inputs; never trust a parsed object alone.
    try:
        envelope = SignedPolicyEnvelope.model_validate(envelope.model_dump(mode="json"))
        policy = envelope.policy
        trusted_keys[policy.key_id].verify(base64.b64decode(envelope.signature), policy_signing_bytes(policy))
    except (InvalidSignature, KeyError, ValidationError, ValueError) as exc:
        raise PolicyVerificationError("invalid policy or untrusted signature") from exc
    if now.tzinfo is None or now.utcoffset() is None:
        raise PolicyVerificationError("verification requires trusted aware time")
    if not policy.issued_at <= now < policy.expires_at:
        raise PolicyVerificationError("policy is not yet valid or has expired")
    if (policy.parent_id, policy.child_id, policy.device_id) != (expected_parent_id, expected_child_id, expected_device_id):
        raise PolicyVerificationError("policy ownership/device binding mismatch")
    if policy.policy_version < minimum_version:
        raise PolicyVerificationError("policy rollback rejected")
    return policy
