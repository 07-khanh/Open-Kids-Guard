"""Server protocol workflows. No imports from routers or the app entry point."""
import json
import secrets
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from shared.contracts.events import AuditLog, AuditSnapshot
from shared.contracts.identity import Principal
from shared.contracts.policy import sign_policy, SignedPolicyEnvelope
from .. import core_models as m
from ..crypto import signing_key
from .core_auth import digest, now


def stamp():
    return datetime.now(timezone.utc)


def audit(db, account, child, ip, action, before=None, after=None, *, parent_id=None):
    owner_id = child.parent_id if child is not None else parent_id
    target_child_id = child.id if child is not None else None
    actor = Principal(principal_id=account.id, role=account.role,
                      parent_id=account.id if account.role == 'parent' else account.parent_id,
                      child_id=account.child_id)
    record = AuditLog(audit_id=uuid4(), ts=stamp(), actor=actor, source_ip=ip,
                      parent_id=owner_id, child_id=target_child_id, action=action,
                      before=before, after=after)
    db.add(m.AuditRecord(id=str(record.audit_id), parent_id=owner_id,
                         child_id=target_child_id, ts=record.ts.timestamp(), document=record.model_dump_json()))


def create_pairing(db, child, device=None):
    # Store a digest: a DB dump must not expose redeemable pairing codes.
    code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(8))
    db.add(m.Pairing(digest=digest(code), parent_id=child.parent_id,
                     child_id=child.id, device_id=device.id if device else None, expires=now() + 600))
    return {'code': code, 'expires_in': 600}


def pair(db, data, ip):
    from .core_auth import issue_tokens
    pairing = db.query(m.Pairing).filter_by(digest=digest(data.code)).filter(m.Pairing.expires > now()).first()
    if pairing is None:
        raise HTTPException(401, 'Invalid or expired pairing code')
    child = db.query(m.Child).filter_by(id=pairing.child_id, parent_id=pairing.parent_id).first()
    if child is None:
        raise HTTPException(401, 'Pairing profile unavailable')
    if pairing.device_id:
        device = db.query(m.Device).filter_by(id=pairing.device_id, child_id=child.id, parent_id=child.parent_id).first()
        if device is None:
            raise HTTPException(401, 'Pairing device unavailable')
        device.fingerprint, device.revoked = data.fingerprint, 0
    else:
        device = m.Device(child_id=child.id, parent_id=child.parent_id, fingerprint=data.fingerprint)
        db.add(device)
    db.flush()
    db.delete(pairing)
    audit(db, db.get(m.Account, child.parent_id), child, ip, 'device_enrolled',
          after=AuditSnapshot(device_id=device.id, enabled=True))
    return issue_tokens(db, device)


def device_query(db, account, device_id, write=False):
    from .core_auth import children_query
    allowed = children_query(db, account, write).with_entities(m.Child.id)
    device = db.query(m.Device).filter(m.Device.id == str(device_id),
        m.Device.child_id.in_(allowed), m.Device.revoked == 0).first()
    if device is None:
        raise HTTPException(404, 'Device not found')
    return device


def latest_policy(db, device_id):
    return db.query(m.PolicyRecord).filter_by(device_id=device_id).order_by(m.PolicyRecord.version.desc()).first()


def active_child_policy(db, child_id):
    """Return the most recently issued policy among active (non-revoked) devices for a child."""
    active_devices = db.query(m.Device.id).filter_by(child_id=str(child_id), revoked=0).all()
    best_key = None
    best_policy = None
    for (dev_id,) in active_devices:
        rec = latest_policy(db, dev_id)
        if rec is None:
            continue
        pol = SignedPolicyEnvelope.model_validate_json(rec.envelope).policy
        key = (pol.issued_at, pol.policy_version, str(pol.device_id))
        if best_key is None or key > best_key:
            best_key = key
            best_policy = pol
    return best_policy


def peek_quota_period(child_id, timezone_name, db=None):
    """Read-only quota period resolution matching quota_period() without mutating SQLite."""
    from uuid import uuid5, NAMESPACE_URL
    from zoneinfo import ZoneInfo
    day = stamp().astimezone(ZoneInfo(timezone_name)).date()
    if db is not None:
        from shared.quota_period import advance
        row = db.get(m.QuotaPeriodState, str(child_id))
        value = advance(json.loads(row.document) if row else None, stamp(), timezone_name)
        day = datetime.fromisoformat(value['day']).date()
    return str(uuid5(NAMESPACE_URL, f'mmt-quota:{child_id}:{day.isoformat()}')), day


def publish_policy(db, account, device, policy, ip):
    old = latest_policy(db, device.id)
    if (str(policy.parent_id), str(policy.child_id), str(policy.device_id)) != (device.parent_id, device.child_id, device.id):
        raise HTTPException(422, 'Policy binding mismatch')
    if policy.policy_version != (old.version + 1 if old else 1):
        raise HTTPException(409, 'Policy version must increase by one')
    if abs((policy.issued_at - stamp()).total_seconds()) > 60:
        raise HTTPException(422, 'Policy issue time must be current')
    try:
        private_key = signing_key(policy.key_id)
    except KeyError:
        raise HTTPException(422, 'Unconfigured signing key ID')
    if db.get(m.PolicyRecord, str(policy.policy_id)):
        raise HTTPException(409, 'Policy ID already exists')
    # Freeze this child's current reset boundary before a zone can change, and
    # keep the household's persisted timezone aligned with published policies.
    old_policy = SignedPolicyEnvelope.model_validate_json(old.envelope).policy if old else policy
    quota_period(device.child_id, old_policy.timezone, db)
    if account is not None and account.household_id:
        household = db.get(m.Household, account.household_id)
        if household is not None and household.timezone != policy.timezone:
            household.timezone = policy.timezone
    envelope = sign_policy(policy, private_key)
    db.add(m.PolicyRecord(id=str(policy.policy_id), device_id=device.id,
                          version=policy.policy_version, envelope=envelope.model_dump_json()))
    child = db.get(m.Child, device.child_id)
    audit(db, account, child, ip, 'policy_changed',
          before=AuditSnapshot(policy=SignedPolicyEnvelope.model_validate_json(old.envelope).policy) if old else None,
          after=AuditSnapshot(policy=policy))
    from . import commands
    commands.defer_notify(db, device.id)
    return envelope


def upload(db, device, batch):
    from datetime import timedelta
    from .extension_policy import _domain_table
    if (str(batch.device_id), str(batch.child_id)) != (device.id, device.child_id):
        raise HTTPException(403, 'Batch binding mismatch')
    now_dt = stamp()
    max_future = now_dt + timedelta(minutes=5)
    table = _domain_table()

    # Batch-fetch policies, existing activities, and attributions to avoid N+1 queries.
    policy_ids = {str(item.event.policy_id) for item in batch.events}
    known_policies = {
        row.id: row.envelope for row in db.query(m.PolicyRecord).filter(
            m.PolicyRecord.device_id == device.id,
            m.PolicyRecord.id.in_(policy_ids),
        )
    } if policy_ids else {}
    policy_rule_domains: dict[str, set[str]] = {}
    delivery_ids = [str(item.idempotency_key) for item in batch.events]
    existing_activities = {
        row.delivery_id: row
        for row in db.query(m.Activity).filter(m.Activity.delivery_id.in_(delivery_ids))
    } if delivery_ids else {}
    existing_attributions = {
        row.delivery_id: row.category
        for row in db.query(m.DomainAttribution).filter(m.DomainAttribution.delivery_id.in_(delivery_ids))
    } if delivery_ids else {}
    existing_metadata = {
        row.delivery_id: (row.source, row.app_sha256)
        for row in db.query(m.ActivityMetadata).filter(m.ActivityMetadata.delivery_id.in_(delivery_ids))
    } if delivery_ids else {}

    receipts = []
    for item in batch.events:
        event = item.event
        pid_str = str(event.policy_id)
        if pid_str not in known_policies:
            raise HTTPException(422, 'Unknown device policy')
        if event.ts > max_future:
            raise HTTPException(422, 'Event timestamp cannot be in the future')
        if event.duration_sec > 90000:
            raise HTTPException(422, 'Event duration exceeds maximum single-day interval')
        if event.type.value in {'domain_query', 'blocked_domain'}:
            try:
                minimized = table.registrable(event.subject)
            except ValueError as exc:
                raise HTTPException(422, 'Invalid domain subject') from exc
            if minimized is None:
                raise HTTPException(422, 'Invalid registrable domain subject')
            if minimized != event.subject:
                if pid_str not in policy_rule_domains:
                    pol = SignedPolicyEnvelope.model_validate_json(known_policies[pid_str]).policy
                    policy_rule_domains[pid_str] = {r.domain for r in pol.domain_rules}
                if event.subject not in policy_rule_domains[pid_str]:
                    raise HTTPException(422, 'Domain subject must be minimized to registrable domain')
        canonical = json.dumps(event.model_dump(mode='json'), sort_keys=True, separators=(',', ':'))
        key = str(item.idempotency_key)
        existing = existing_activities.get(key)
        category = item.attribution_category.value if item.attribution_category else None
        meta_pair = (item.block_source, item.app_sha256) if (item.block_source is not None or item.app_sha256 is not None) else None
        status = 'accepted'
        if existing:
            status = 'duplicate' if (
                existing.canonical == canonical
                and existing.device_id == device.id
                and existing_attributions.get(key) == category
                and existing_metadata.get(key) == meta_pair
            ) else 'conflict'
        else:
            row = m.Activity(delivery_id=key, device_id=device.id, child_id=device.child_id,
                             ts=event.ts.timestamp(), type=event.type.value, subject=event.subject,
                             duration_sec=event.duration_sec, policy_id=str(event.policy_id), canonical=canonical)
            db.add(row)
            existing_activities[key] = row
            if category is not None or meta_pair is not None:
                db.flush()  # Parent F3 row precedes its narrow envelope metadata.
            if category is not None:
                db.add(m.DomainAttribution(delivery_id=key, category=category))
                existing_attributions[key] = category
            if meta_pair is not None:
                db.add(m.ActivityMetadata(delivery_id=key, source=item.block_source, app_sha256=item.app_sha256))
                existing_metadata[key] = meta_pair
        receipts.append({'idempotency_key': item.idempotency_key, 'status': status})
    return {'batch_id': batch.batch_id, 'receipts': receipts}


def record_blocked_navigation(db, device, payload):
    """Record a confirmed browser main-frame navigation block (domain-only, deduplicated)."""
    from shared.contracts.events import ActivityEvent
    from .extension_policy import _domain_table
    pol_rec = latest_policy(db, device.id)
    if pol_rec is None:
        return False
    policy = SignedPolicyEnvelope.model_validate_json(pol_rec.envelope).policy
    table = _domain_table()
    raw = str(payload.domain).strip().lower().rstrip('.')
    rule_domains = {r.domain for r in policy.domain_rules}
    if raw in rule_domains:
        subject = raw
    else:
        try:
            subject = table.registrable(raw)
        except ValueError as exc:
            raise HTTPException(422, 'Invalid domain subject') from exc
        if subject is None:
            raise HTTPException(422, 'Invalid registrable domain subject')
    instant = stamp()
    ts_val = instant.timestamp()
    # Deduplicate rapid blocked.html refreshes for the same device + domain within 15s.
    recent = (
        db.query(m.Activity.delivery_id)
        .join(m.ActivityMetadata, m.ActivityMetadata.delivery_id == m.Activity.delivery_id)
        .filter(
            m.Activity.device_id == device.id,
            m.Activity.type == 'blocked_domain',
            m.Activity.subject == subject,
            m.ActivityMetadata.source == 'browser_navigation',
            m.Activity.ts >= ts_val - 15.0,
        )
        .first()
    )
    if recent is not None:
        return False
    event = ActivityEvent(
        ts=instant,
        device_id=device.id,
        child_id=device.child_id,
        type='blocked_domain',
        subject=subject,
        duration_sec=0,
        policy_id=policy.policy_id,
    )
    canonical = json.dumps(event.model_dump(mode='json'), sort_keys=True, separators=(',', ':'))
    delivery_id = str(uuid4())
    db.add(m.Activity(
        delivery_id=delivery_id,
        device_id=device.id,
        child_id=device.child_id,
        ts=ts_val,
        type=event.type.value,
        subject=subject,
        duration_sec=0,
        policy_id=str(policy.policy_id),
        canonical=canonical,
    ))
    db.flush()
    db.add(m.ActivityMetadata(delivery_id=delivery_id, source='browser_navigation', app_sha256=None))
    return True


def quota_period(child_id, timezone_name, db=None):
    from uuid import uuid5, NAMESPACE_URL
    from zoneinfo import ZoneInfo
    day = stamp().astimezone(ZoneInfo(timezone_name)).date()
    if db is not None:
        from shared.quota_period import advance
        row = db.get(m.QuotaPeriodState, str(child_id))
        value = advance(json.loads(row.document) if row else None, stamp(), timezone_name)
        day = datetime.fromisoformat(value['day']).date()
        if row:
            row.document = json.dumps(value)
        else:
            db.add(m.QuotaPeriodState(child_id=str(child_id), document=json.dumps(value)))
            db.flush()
    return str(uuid5(NAMESPACE_URL, f'mmt-quota:{child_id}:{day.isoformat()}')), day


def upload_security(db, device, batch):
    from datetime import timedelta
    # Security payloads and deduplication evidence have a bounded 30-day window.
    cutoff = stamp() - timedelta(days=30)
    db.query(m.SecurityRecord).filter(m.SecurityRecord.ts <= cutoff.timestamp()).delete()
    receipts = []
    for event in batch.events:
        if (str(event.device_id), str(event.child_id)) != (device.id, device.child_id):
            raise HTTPException(403, 'Security event binding mismatch')
        if event.ts > stamp() + timedelta(minutes=1) or event.ts <= cutoff:
            raise HTTPException(422, 'Security event outside retention window')
        if event.policy_id and not db.query(m.PolicyRecord).filter_by(
                id=str(event.policy_id), device_id=device.id).first():
            raise HTTPException(422, 'Unknown device policy')
        document = event.model_dump_json()
        row = db.get(m.SecurityRecord, str(event.security_event_id))
        if row and (row.document != document or row.device_id != device.id):
            raise HTTPException(409, 'Security event ID conflict')
        if not row:
            db.add(m.SecurityRecord(id=str(event.security_event_id), device_id=device.id,
                child_id=device.child_id, ts=event.ts.timestamp(), document=document))
        receipts.append(str(event.security_event_id))
    return {'accepted': receipts}


def shared_daily_quotas(db, child_id, fallback_policy):
    """Derive one consistent shared child daily quota across all active devices.

    Uses the most recently issued policy among active (non-revoked) devices for
    this child so sibling devices never compute divergent shared limits online.
    """
    active_devices = db.query(m.Device.id).filter_by(child_id=child_id, revoked=0).all()
    best_key = (fallback_policy.issued_at, fallback_policy.policy_version, str(fallback_policy.device_id))
    best_quotas = fallback_policy.daily_quotas
    for (dev_id,) in active_devices:
        rec = latest_policy(db, dev_id)
        if rec is None:
            continue
        pol = SignedPolicyEnvelope.model_validate_json(rec.envelope).policy
        key = (pol.issued_at, pol.policy_version, str(pol.device_id))
        if key > best_key:
            best_key = key
            best_quotas = pol.daily_quotas
    return best_quotas


def heartbeat(db, device, payload):
    from shared.contracts.commands import HeartbeatResponse, QuotaSnapshot
    from sqlalchemy import func, or_
    record = latest_policy(db, device.id)
    if record is None:
        raise HTTPException(409, 'Publish a policy before heartbeats')
    policy = SignedPolicyEnvelope.model_validate_json(record.envelope).policy
    period, day = quota_period(device.child_id, policy.timezone, db)
    if (str(payload.device_id), str(payload.child_id)) != (device.id, device.child_id):
        raise HTTPException(403, 'Heartbeat binding mismatch')
    if str(payload.period_id) != period:
        raise HTTPException(409, {'expected_period_id': period})
    from . import commands
    for acknowledgement in payload.acknowledgements:
        commands.acknowledge(db, device, acknowledgement)
    pending_commands = commands.pending(db, device)
    commands.expire_overdue_grants(db, device.child_id, period)
    # Cumulative per-device observation, separate from attributed F3 intervals.
    # Event upload never increments this counter a second time.
    usage = db.get(m.HeartbeatUsage, (device.id, period))
    if usage is None:
        db.add(m.HeartbeatUsage(device_id=device.id, period_id=period, used_seconds=payload.local_used_seconds))
    else:
        usage.used_seconds = max(usage.used_seconds, payload.local_used_seconds)
    device.last_seen = now()
    db.flush()
    used = db.query(func.coalesce(func.sum(m.HeartbeatUsage.used_seconds), 0)).join(
        m.Device, m.Device.id == m.HeartbeatUsage.device_id).filter(
        m.Device.child_id == device.child_id, m.HeartbeatUsage.period_id == period).scalar()
    quotas = shared_daily_quotas(db, device.child_id, policy)
    limit = quotas.weekend_seconds if day.weekday() >= 5 else quotas.weekday_seconds
    # Exclude grants whose command failed or expired (including historical rows
    # written before failed/expired grant cleanup was introduced).
    limit += (
        db.query(func.coalesce(func.sum(m.QuotaGrant.seconds), 0))
        .outerjoin(m.PendingCommand, m.PendingCommand.id == m.QuotaGrant.command_id)
        .filter(
            m.QuotaGrant.child_id == device.child_id,
            m.QuotaGrant.period_id == period,
            or_(m.PendingCommand.id.is_(None), m.PendingCommand.status.notin_(('failed', 'expired'))),
        )
        .scalar()
    )
    return HeartbeatResponse(device_id=device.id, child_id=device.child_id, server_time=stamp(),
        latest_policy_version=record.version, quota=QuotaSnapshot(period_id=period, day=day,
        limit_seconds=limit, used_seconds=used, remaining_seconds=max(0, limit-used)),
        commands=pending_commands)


def agent_status(db, device):
    record = latest_policy(db, device.id)
    reset = None
    if record:
        policy = SignedPolicyEnvelope.model_validate_json(record.envelope).policy
        quota_period(device.child_id, policy.timezone, db)
        reset = json.loads(db.get(m.QuotaPeriodState, device.child_id).document)
    return {'server_time': stamp(), 'device_id': device.id, 'child_id': device.child_id,
            'quota_reset': reset}
