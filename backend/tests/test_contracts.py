"""Contract acceptance tests; no database, Windows APIs or external services."""

import base64
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import TypeAdapter, ValidationError

from shared.contracts.commands import (
    Command, CommandAcknowledgement, HeartbeatRequest, HeartbeatResponse, QuotaSnapshot,
)
from shared.contracts.events import ActivityBatch, ActivityEvent, AuditLog, ClockTamperEvent
from shared.contracts.identity import Child, Ownership, Principal, permits_child_resource
from shared.contracts.ipc import (
    IPC_ENDPOINTS, IPC_ORIGIN, BlockExplanation, ChildAppeal, LocalSession,
    TrayHeartbeat, require_local_session,
)
from shared.contracts.policy import (
    DomainCategory, Policy, PolicyVerificationError, SignedPolicyEnvelope,
    policy_signing_bytes, sign_policy, verify_policy,
)


PARENT = UUID("00000000-0000-0000-0000-000000000001")
CHILD = UUID("00000000-0000-0000-0000-000000000002")
DEVICE = UUID("00000000-0000-0000-0000-000000000003")
NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)


@pytest.fixture
def policy_data():
    return dict(
        policy_id=uuid4(), parent_id=PARENT, child_id=CHILD, device_id=DEVICE,
        policy_version=3, key_id="lab-key-1", issued_at=NOW, expires_at=NOW + timedelta(days=7),
        daily_quotas={"weekday_seconds": 5400, "weekend_seconds": 7200},
        weekly_schedule="1" * 336,
        app_rules=[{"process_name": "notepad.exe", "sha256": "a" * 64, "action": "block"}],
        domain_rules=[{"domain": "school.example", "category": "education", "action": "allow"}],
        category_rules=[{"category": category.value, "action": "allow"} for category in DomainCategory],
        nt6_allowlist={"school_portals": ["school.example"]},
        safesearch=[
            {"provider": "google", "query_domains": ["google.com", "google.com.vn"],
             "cname": "forcesafesearch.google.com"},
            {"provider": "bing", "query_domains": ["bing.com"], "cname": "strict.bing.com"},
        ],
    )


@pytest.fixture
def activity_data():
    return dict(ts=NOW, device_id=DEVICE, child_id=CHILD, type="app_stop",
                subject="notepad.exe", duration_sec=12, policy_id=uuid4())


def verify(envelope, key, **changes):
    arguments = dict(now=NOW, expected_parent_id=PARENT, expected_child_id=CHILD,
                     expected_device_id=DEVICE, minimum_version=3)
    arguments.update(changes)
    return verify_policy(envelope, {"lab-key-1": key.public_key()}, **arguments)


def test_ownership_supports_many_children_and_many_devices_without_cross_parent_links():
    other_child = uuid4()
    data = dict(parent={"parent_id": PARENT}, children=[
        {"child_id": CHILD, "parent_id": PARENT}, {"child_id": other_child, "parent_id": PARENT},
    ], devices=[
        {"device_id": DEVICE, "child_id": CHILD, "parent_id": PARENT},
        {"device_id": uuid4(), "child_id": CHILD, "parent_id": PARENT},
        {"device_id": uuid4(), "child_id": other_child, "parent_id": PARENT},
    ])
    assert len(Ownership(**data).devices) == 3
    data["devices"][1]["parent_id"] = uuid4()
    with pytest.raises(ValidationError, match="ownership"):
        Ownership(**data)


@pytest.mark.parametrize("role,scope,read,write", [
    ("parent", {"parent_id": PARENT}, True, True),
    ("parent", {"parent_id": UUID(int=99)}, False, False),
    ("child-view", {"parent_id": PARENT, "child_id": CHILD}, True, False),
    ("child-view", {"parent_id": PARENT, "child_id": UUID(int=99)}, False, False),
    ("admin", {}, False, False),
])
def test_rbac_has_no_admin_or_sibling_activity_bypass(role, scope, read, write):
    principal = Principal(principal_id=uuid4(), role=role, **scope)
    child = Child(child_id=CHILD, parent_id=PARENT)
    assert permits_child_resource(principal, child) is read
    assert permits_child_resource(principal, child, write=True) is write


def test_policy_round_trip_and_ed25519_verification(policy_data):
    policy = Policy(**policy_data)
    key = Ed25519PrivateKey.generate()
    envelope = sign_policy(policy, key)
    parsed = SignedPolicyEnvelope.model_validate_json(envelope.model_dump_json())
    assert verify(parsed, key) == policy
    assert policy_signing_bytes(policy) == policy_signing_bytes(parsed.policy)
    # Equivalent timestamp offsets and object-key order have identical signing bytes.
    serialized = policy.model_dump(mode="json")
    serialized["issued_at"] = "2026-11-29T19:00:00+07:00"
    assert policy_signing_bytes(Policy(**dict(reversed(list(serialized.items()))))) == policy_signing_bytes(policy)


def test_policy_signed_bytes_cover_identity_rules_and_metadata(policy_data):
    key = Ed25519PrivateKey.generate()
    original = sign_policy(Policy(**policy_data), key)
    for name, value in [("key_id", "unknown"), ("device_id", uuid4()), ("policy_version", 4),
                        ("weekly_schedule", "0" * 336),
                        ("daily_quotas", {"weekday_seconds": 8000, "weekend_seconds": 8000})]:
        changed = dict(policy_data, **{name: value})
        envelope = SignedPolicyEnvelope(policy=Policy(**changed), signature=original.signature)
        with pytest.raises(PolicyVerificationError):
            verify(envelope, key)
    with pytest.raises(PolicyVerificationError):
        verify(original, Ed25519PrivateKey.generate())


@pytest.mark.parametrize("context", [
    {"now": NOW - timedelta(microseconds=1)},
    {"now": NOW + timedelta(days=7)},
    {"now": NOW.replace(tzinfo=None)},
    {"minimum_version": 4},
    {"expected_parent_id": UUID(int=99)},
    {"expected_child_id": UUID(int=99)},
    {"expected_device_id": UUID(int=99)},
])
def test_valid_signature_does_not_bypass_expiry_binding_or_rollback(policy_data, context):
    key = Ed25519PrivateKey.generate()
    with pytest.raises(PolicyVerificationError):
        verify(sign_policy(Policy(**policy_data), key), key, **context)


@pytest.mark.parametrize("field,value", [
    ("weekly_schedule", "1" * 335), ("weekly_schedule", "1" * 337),
    ("weekly_schedule", "x" * 336), ("policy_version", 0), ("policy_version", True),
    ("timezone", "Invalid/Zone"), ("issued_at", NOW.replace(tzinfo=None)),
    ("expires_at", NOW + timedelta(days=8)), ("expires_at", NOW + timedelta(days=6)),
    ("daily_quotas", {"weekday_seconds": -1, "weekend_seconds": 1}),
    ("category_rules", [{"category": "education", "action": "allow"}] * 6),
    ("nt6_allowlist", {"school_portals": []}),
    ("nt6_allowlist", {"school_portals": ["school.example"], "os_emergency": False}),
    ("nt6_allowlist", {"school_portals": ["school.example"], "hotline_domain": "other.example"}),
    ("nt6_allowlist", {"school_portals": ["school.example"], "hotline_domain": "111.vn"}),
    ("nt6_allowlist", {"school_portals": ["school.example"], "hotline_domain": "vietsi.net"}),
    ("app_rules", [{"process_name": "C:\\private\\notepad.exe", "sha256": "a" * 64, "action": "block"}]),
    ("app_rules", [{"process_name": "notepad.exe", "sha256": "abc", "action": "allow"}]),
    ("domain_rules", [{"domain": "https://private.example/path", "category": "education", "action": "allow"}]),
    ("domain_rules", [{"domain": "safe.example", "category": "utility", "action": "allow"}]),
    ("safesearch", []),
])
def test_invalid_policy_is_rejected(policy_data, field, value):
    with pytest.raises(ValidationError):
        Policy(**dict(policy_data, **{field: value}))


def test_model_copy_cannot_bypass_policy_validation(policy_data):
    key = Ed25519PrivateKey.generate()
    envelope = sign_policy(Policy(**policy_data), key)
    invalid = envelope.model_copy(update={"policy": envelope.policy.model_copy(update={"weekly_schedule": "1"})})
    with pytest.raises(PolicyVerificationError):
        verify(invalid, key)


def test_malformed_or_tampered_signature_is_rejected(policy_data):
    key = Ed25519PrivateKey.generate()
    signed = sign_policy(Policy(**policy_data), key)
    tampered = signed.model_copy(update={"signature": base64.b64encode(bytes(64)).decode()})
    with pytest.raises(PolicyVerificationError):
        verify(tampered, key)
    for signature in ("!" * 88, base64.b64encode(bytes(65)).decode()):
        with pytest.raises(ValidationError):
            SignedPolicyEnvelope(policy=signed.policy, signature=signature)


def test_legacy_hotline_policy_compatibility_preserves_signature_and_rejects_rewrites(policy_data):
    from shared.contracts.policy import LegacyPolicy

    key = Ed25519PrivateKey.generate()
    legacy_data = dict(
        policy_data,
        nt6_allowlist={"school_portals": ["school.example"], "hotline_domain": "111.vn", "os_emergency": True},
    )
    legacy = LegacyPolicy.model_validate(legacy_data)
    with pytest.raises(TypeError):
        sign_policy(legacy, key)

    raw_bytes = policy_signing_bytes(legacy)
    assert b'"hotline_domain":"111.vn"' in raw_bytes
    sig = base64.b64encode(key.sign(raw_bytes)).decode("ascii")
    envelope = SignedPolicyEnvelope.model_validate({"policy": legacy.model_dump(mode="json"), "signature": sig})
    assert isinstance(envelope.policy, LegacyPolicy)

    verified = verify(envelope, key)
    assert isinstance(verified, LegacyPolicy)
    assert verified.nt6_allowlist.hotline_domain == "111.vn"

    # Rewriting hotline_domain without re-signing MUST fail Ed25519 signature verification.
    rewritten = legacy.model_dump(mode="json")
    rewritten["nt6_allowlist"]["hotline_domain"] = "tongdai111.vn"
    tampered = SignedPolicyEnvelope.model_validate({"policy": rewritten, "signature": sig})
    with pytest.raises(PolicyVerificationError):
        verify(tampered, key)

    # Expiry, binding, and rollback checks still apply to LegacyPolicy.
    with pytest.raises(PolicyVerificationError):
        verify(envelope, key, now=NOW + timedelta(days=7))
    with pytest.raises(PolicyVerificationError):
        verify(envelope, key, expected_device_id=uuid4())
    with pytest.raises(PolicyVerificationError):
        verify(envelope, key, minimum_version=legacy.policy_version + 1)

    # Arbitrary non-hotline values (including vietsi.net) remain rejected.
    bad_redirect = legacy.model_dump(mode="json")
    bad_redirect["nt6_allowlist"]["hotline_domain"] = "vietsi.net"
    with pytest.raises(ValidationError):
        SignedPolicyEnvelope.model_validate({"policy": bad_redirect, "signature": sig})


def test_activity_has_exact_f3_fields_and_idempotency_is_outside_event(activity_data):
    event = ActivityEvent(**activity_data)
    assert set(event.model_dump()) == {"ts", "device_id", "child_id", "type", "subject", "duration_sec", "policy_id"}
    batch = ActivityBatch(batch_id=uuid4(), device_id=DEVICE, child_id=CHILD,
                          events=[{"idempotency_key": uuid4(), "event": event}])
    assert ActivityBatch.model_validate_json(batch.model_dump_json()) == batch


@pytest.mark.parametrize("field", ["url", "window_title", "text_content", "keys", "screenshot",
                                   "image_base64", "password", "idempotency_key", "unexpected"])
def test_activity_rejects_all_extra_or_sensitive_fields(activity_data, field):
    with pytest.raises(ValidationError, match="Extra inputs"):
        ActivityEvent(**dict(activity_data, **{field: "private"}))


@pytest.mark.parametrize("changes", [
    {"subject": "https://safe.example/private?q=secret"},
    {"subject": "C:\\Users\\child\\secret.exe"}, {"subject": "Private document title"},
    {"duration_sec": -1}, {"duration_sec": True}, {"duration_sec": "10"},
    {"type": "screenshot"}, {"ts": NOW.replace(tzinfo=None)},
    {"type": "blocked_domain", "subject": "school.example/private", "duration_sec": 0},
    {"type": "domain_query", "subject": "127.0.0.1"},
    {"type": "locked", "subject": "private title", "duration_sec": 0},
])
def test_activity_rejects_sensitive_subjects_and_invalid_types(activity_data, changes):
    with pytest.raises(ValidationError):
        ActivityEvent(**dict(activity_data, **changes))


def test_batch_rejects_duplicate_delivery_ids_and_mixed_scope(activity_data):
    entry = {"idempotency_key": uuid4(), "event": activity_data}
    arguments = dict(batch_id=uuid4(), device_id=DEVICE, child_id=CHILD)
    for events in ([], [entry, entry], [{**entry, "event": dict(activity_data, child_id=uuid4())}]):
        with pytest.raises(ValidationError):
            ActivityBatch(**arguments, events=events)
    with pytest.raises(ValidationError):
        ActivityBatch(**arguments, events=[{**entry, "event": dict(activity_data, url="private")}])


def test_audit_and_clock_events_are_separate_and_closed():
    audit = dict(audit_id=uuid4(), ts=NOW, actor={"principal_id": uuid4(), "role": "parent", "parent_id": PARENT},
                 source_ip="127.0.0.1", parent_id=PARENT, child_id=CHILD,
                 action="role_changed", before={"role": "child-view"}, after={"role": "parent"})
    assert AuditLog(**audit).source_ip.is_loopback
    with pytest.raises(ValidationError):
        AuditLog(**dict(audit, after={"password": "secret"}))
    clock = dict(security_event_id=uuid4(), ts=NOW, device_id=DEVICE, child_id=CHILD,
                 type="clock_rollback", reason_code="wall_time_reversed", previous_wall_time=NOW,
                 observed_wall_time=NOW - timedelta(hours=3), elapsed_monotonic_sec=5)
    assert ClockTamperEvent(**clock).type == "clock_rollback"
    with pytest.raises(ValidationError):
        ClockTamperEvent(**dict(clock, window_title="private"))


@pytest.fixture
def command_data():
    return dict(command_id=uuid4(), device_id=DEVICE, child_id=CHILD, sequence=1,
                issued_at=NOW, expires_at=NOW + timedelta(minutes=5), action="lock_now")


@pytest.mark.parametrize("action,payload", [
    ("lock_now", {}), ("unlock", {}), ("add_15m", {"period_id": UUID(int=88)}),
    ("wipe_local_data", {"deletion_id": UUID(int=77)}),
])
def test_urgent_command_variants_round_trip(command_data, action, payload):
    adapter = TypeAdapter(Command)
    command = adapter.validate_python(dict(command_data, action=action, **payload))
    assert adapter.validate_json(command.model_dump_json()) == command


@pytest.mark.parametrize("changes", [
    {"action": "run_shell"}, {"expires_at": NOW}, {"sequence": 0},
    {"action": "add_15m", "period_id": UUID(int=88), "added_seconds": 1800},
    {"action": "wipe_local_data"}, {"authorization": "secret"},
])
def test_command_rejects_invalid_or_privilege_expanding_payloads(command_data, changes):
    with pytest.raises(ValidationError):
        TypeAdapter(Command).validate_python(dict(command_data, **changes))


def test_heartbeat_quota_ordering_and_acknowledgements(command_data):
    quota = dict(period_id=uuid4(), day=NOW.date(), limit_seconds=120, used_seconds=140, remaining_seconds=0)
    ack = dict(command_id=command_data["command_id"], device_id=DEVICE, sequence=1, ts=NOW, status="applied")
    request = dict(device_id=DEVICE, child_id=CHILD, ts=NOW, policy_version=0, period_id=quota["period_id"],
                   local_used_seconds=140, last_command_sequence=1, tray_visible=True, acknowledgements=[ack])
    assert HeartbeatRequest(**request).policy_version == 0
    with pytest.raises(ValidationError):
        HeartbeatRequest(**dict(request, acknowledgements=[dict(ack, device_id=uuid4())]))
    with pytest.raises(ValidationError):
        CommandAcknowledgement(**dict(ack, status="failed"))
    response = dict(device_id=DEVICE, child_id=CHILD, server_time=NOW, latest_policy_version=3,
                    quota=quota, commands=[command_data])
    assert HeartbeatResponse(**response).heartbeat_interval_sec == 60
    for changes in ({"heartbeat_interval_sec": 30}, {"commands": [command_data, command_data]},
                    {"commands": [dict(command_data, child_id=uuid4())]}):
        with pytest.raises(ValidationError):
            HeartbeatResponse(**dict(response, **changes))
    with pytest.raises(ValidationError):
        QuotaSnapshot(**dict(quota, remaining_seconds=1))


@pytest.fixture
def local_session():
    return LocalSession(session_id=uuid4(), windows_session_id=1, user_sid="S-1-5-21-1000",
                        issued_at=NOW, token="A" * 43)


def test_ipc_authentication_checks_peer_host_origin_token_and_session(local_session):
    valid = dict(peer_host="127.0.0.1", host_header="127.0.0.1:8765", origin=None,
                 authorization="Bearer " + "A" * 43, session_id=local_session.session_id, windows_session_id=1)
    require_local_session(local_session, **valid)
    require_local_session(local_session, **dict(valid, origin=IPC_ORIGIN))
    for changes in ({"peer_host": "192.168.1.2"}, {"host_header": "evil.example:8765"},
                    {"origin": "https://evil.example"}, {"authorization": None},
                    {"authorization": "Bearer wrong"}, {"session_id": uuid4()}, {"windows_session_id": 2}):
        with pytest.raises(PermissionError):
            require_local_session(local_session, **dict(valid, **changes))
    assert "A" * 43 not in repr(local_session)
    assert {endpoint.path for endpoint in IPC_ENDPOINTS} == {
        "/v1/tray/remaining-time", "/v1/tray/block-explanation", "/v1/tray/appeals", "/v1/tray/heartbeat",
    }


def test_ipc_payloads_do_not_accept_privileged_credentials(local_session):
    session = local_session.session_id
    assert ChildAppeal(request_id=uuid4(), session_id=session, kind="request_more_time").label == "Xin them gio"
    appeal = ChildAppeal(request_id=uuid4(), session_id=session, kind="appeal_block",
                        target_type="domain", subject="school.example")
    assert appeal.label == "Con nghi trang nay bi chan nham"
    with pytest.raises(ValidationError):
        ChildAppeal(request_id=uuid4(), session_id=session, kind="appeal_block")
    with pytest.raises(ValidationError):
        TrayHeartbeat(session_id=session, ts=NOW, icon_visible=True, device_token="secret")
    with pytest.raises(ValidationError):
        BlockExplanation(explanation_id=uuid4(), session_id=session, target_type="domain",
                         subject="https://private.example/document", reason_code="parent_rule", policy_id=uuid4())


def test_content_inspection_modules_are_not_imported_by_active_python_paths():
    import json
    root = Path(__file__).resolve().parents[2]
    assert not (root / "agent" / "ai_filter").exists()
    paths = list((root / "backend" / "app").rglob("*.py"))
    paths += list((root / "agent").rglob("*.py"))
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert not any("ai_filter" in name.name for name in node.names), path
            elif isinstance(node, ast.ImportFrom):
                assert "ai_filter" not in (node.module or ""), path
    # SPEC F2: no real adult domains may be shipped in extension fixture rules or manifest static rulesets.
    manifest = json.loads((root / "browser-extension" / "manifest.json").read_text(encoding="utf-8"))
    assert "declarative_net_request" not in manifest
    adult_rules = json.loads((root / "browser-extension" / "adult-rules.json").read_text(encoding="utf-8"))
    for rule in adult_rules:
        for domain in rule.get("condition", {}).get("requestDomains", []):
            assert domain.endswith(".example"), domain


def test_policy_signing_bytes_preserves_legacy_compatibility_and_signs_app_groups(policy_data):
    import json
    key = Ed25519PrivateKey.generate()
    # 1. Policy without optional desktop app groups omits those keys from signed bytes
    # so previously signed policies keep verifying bit-for-bit without re-enrollment.
    plain = Policy(**policy_data)
    plain_bytes = json.loads(policy_signing_bytes(plain).decode("utf-8"))
    assert "app_group_rules" not in plain_bytes
    assert all("group" not in rule for rule in plain_bytes["app_rules"])

    # 2. Policy with desktop app groups signs them and rejects tampering.
    grouped_payload = dict(policy_data)
    grouped_payload["app_rules"] = [
        {"process_name": "study.exe", "sha256": "1" * 64, "action": "allow", "group": "study"},
        {"process_name": "game1.exe", "sha256": "2" * 64, "action": "allow", "group": "games"},
        {"process_name": "game2.exe", "sha256": "3" * 64, "action": "allow", "group": "games"},
    ]
    grouped_payload["app_group_rules"] = [
        {"group": "study", "daily_limit_seconds": None},
        {"group": "games", "daily_limit_seconds": 2700},
    ]
    grouped = Policy(**grouped_payload)
    signed_bytes = json.loads(policy_signing_bytes(grouped).decode("utf-8"))
    assert signed_bytes["app_group_rules"][1] == {"daily_limit_seconds": 2700, "group": "games"}
    assert signed_bytes["app_rules"][1]["group"] == "games"

    env = sign_policy(grouped, key)
    verified = verify_policy(
        env, {"lab-key-1": key.public_key()}, now=NOW,
        expected_parent_id=grouped.parent_id, expected_child_id=grouped.child_id,
        expected_device_id=grouped.device_id, minimum_version=1,
    )
    assert len(verified.app_group_rules) == 2

    # Tampering with group budget or dropping app_group_rules fails signature check.
    tampered = env.model_dump(mode="json")
    tampered["policy"]["app_group_rules"][1]["daily_limit_seconds"] = 7200
    with pytest.raises(PolicyVerificationError):
        verify_policy(
            SignedPolicyEnvelope.model_validate(tampered), {"lab-key-1": key.public_key()}, now=NOW,
            expected_parent_id=grouped.parent_id, expected_child_id=grouped.child_id,
            expected_device_id=grouped.device_id, minimum_version=1,
        )
    dropped = env.model_dump(mode="json")
    dropped["policy"]["app_group_rules"] = []
    with pytest.raises(PolicyVerificationError):
        verify_policy(
            SignedPolicyEnvelope.model_validate(dropped), {"lab-key-1": key.public_key()}, now=NOW,
            expected_parent_id=grouped.parent_id, expected_child_id=grouped.child_id,
            expected_device_id=grouped.device_id, minimum_version=1,
        )

    # Duplicate app_group_rules for the same group are rejected.
    dup = dict(policy_data)
    dup["app_group_rules"] = [
        {"group": "games", "daily_limit_seconds": 1800},
        {"group": "games", "daily_limit_seconds": 2700},
    ]
    with pytest.raises(ValidationError):
        Policy(**dup)
