"""Dashboard policy templates and durable, atomic request decisions."""
import json
import os
import re
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5
from fastapi import HTTPException
from agent.domain_filter import defaults_6_11, DomainTable
from shared.contracts.policy import Policy, SignedPolicyEnvelope
from shared.contracts.events import ActivityEvent, AuditSnapshot
from .. import core_models as m
from . import core, commands


def policy_view(db, device):
    record = core.latest_policy(db, device.id)
    if record:
        return {'published': True, 'policy': json.loads(record.envelope)['policy']}
    instant = core.stamp()
    household = db.get(m.Household, db.get(m.Account, device.parent_id).household_id)
    policy = Policy(policy_id=uuid4(), parent_id=device.parent_id, child_id=device.child_id,
        device_id=device.id, policy_version=1, key_id=os.getenv('MMT_SIGNING_KEY_ID', 'sign-v1'),
        issued_at=instant, expires_at=instant+timedelta(days=7), timezone=household.timezone,
        daily_quotas={'weekday_seconds': 5400, 'weekend_seconds': 7200}, weekly_schedule='1'*336,
        category_rules=defaults_6_11(), nt6_allowlist={'school_portals': ['moet.gov.vn']},
        safesearch=[{'provider': 'google', 'query_domains': ['google.com', 'www.google.com', 'google.com.vn', 'www.google.com.vn'],
                    'cname': 'forcesafesearch.google.com'},
                   {'provider': 'bing', 'query_domains': ['bing.com', 'www.bing.com'], 'cname': 'strict.bing.com'}])
    return {'published': False, 'policy': policy.model_dump(mode='json')}


def track_request(db, record, device_id=None, *, target_type=None, appeal_subject=None, block_kind=None):
    db.flush()
    instant = core.stamp()
    db.add(m.RequestState(request_id=record.id, device_id=device_id, created_at=instant.timestamp(), status='pending'))
    norm_subject = None
    if appeal_subject:
        cleaned = str(appeal_subject).strip()
        if target_type == 'domain':
            cleaned = cleaned.lower().rstrip('.')
        if cleaned:
            norm_subject = cleaned
    if target_type or norm_subject or block_kind:
        db.add(m.RequestContext(
            request_id=record.id,
            target_type=target_type or ('domain' if norm_subject else None),
            subject=norm_subject,
            block_kind=block_kind,
        ))
    if device_id is not None:
        policy_record = core.latest_policy(db, str(device_id))
        if policy_record is not None:
            delivery_id = str(uuid5(NAMESPACE_URL, f'mmt-event:unlock_request:{record.id}'))
            if db.get(m.Activity, delivery_id) is None:
                event = ActivityEvent(
                    ts=instant,
                    device_id=device_id,
                    child_id=record.child_id,
                    type='unlock_request',
                    subject='mmt-agent.exe',
                    duration_sec=0,
                    policy_id=policy_record.id,
                )
                canonical = json.dumps(event.model_dump(mode='json'), sort_keys=True, separators=(',', ':'))
                db.add(m.Activity(
                    delivery_id=delivery_id,
                    device_id=str(device_id),
                    child_id=str(record.child_id),
                    ts=event.ts.timestamp(),
                    type=event.type.value,
                    subject=event.subject,
                    duration_sec=0,
                    policy_id=str(event.policy_id),
                    canonical=canonical,
                ))
    db.flush()


_UNSET = object()

_TIME_REASON_RE = re.compile(
    r'thêm giờ|thêm thời gian|15 phút|hết giờ|gia hạn|xin thêm|more time|homework time|add time|extra time',
    re.IGNORECASE,
)
_UNLOCK_REASON_RE = re.compile(
    r'mở khóa|mở máy|ngoài lịch|giờ nghỉ|unlock|curfew',
    re.IGNORECASE,
)
_APP_REASON_RE = re.compile(
    r'ứng dụng|\.exe\b|\bmy app\b|mở phần mềm|chặn phần mềm',
    re.IGNORECASE,
)
_WEB_REASON_RE = re.compile(
    r'chặn nhầm|bị chặn|mở trang|mở web|tên miền|trang web|website|unblock|appeal|review\s+[a-z0-9.-]+\.[a-z]{2,}',
    re.IGNORECASE,
)


def classify_request_context(record, context):
    """Return (request_kind, allowed_actions, structured_target) from trusted context or legacy text.

    Only actions whose real system effect matches the child's request are permitted:
    - Per-site/category daily limit (`expired`): `add_15m` only extends overall device quota
      and `allow_domain` would permanently override rules; restrict honestly to `reply`/`deny`.
    - Weekly schedule restriction (`curfew`): `unlock` only clears manual locks (not curfew);
      restrict honestly to `reply`/`deny` while guiding parent to device schedule exceptions.
    """
    target_type = context.target_type if context else None
    subject = (context.subject or '').strip() if context else ''
    block_kind = context.block_kind if context else None

    if block_kind == 'expired':
        return 'site_limit', {'reply', 'deny'}, bool(subject or target_type == 'domain')
    if block_kind == 'curfew':
        return 'schedule', {'reply', 'deny'}, True
    if block_kind == 'daily' or target_type == 'time':
        return 'time', {'add_15m', 'deny', 'reply'}, True
    if target_type == 'unlock':
        return 'unlock', {'unlock', 'deny', 'reply'}, True
    if target_type == 'domain' and subject:
        return 'website', {'allow_domain', 'deny', 'reply'}, True
    if target_type == 'app' and subject:
        return 'app', {'allow_app', 'deny', 'reply'}, True

    reason = str(record.reason or '')
    if _APP_REASON_RE.search(reason):
        return 'legacy_app', {'allow_app', 'deny', 'reply'}, False
    if _WEB_REASON_RE.search(reason):
        return 'legacy_website', {'allow_domain', 'deny', 'reply'}, False
    if _TIME_REASON_RE.search(reason):
        return 'time', {'add_15m', 'deny', 'reply'}, False
    if _UNLOCK_REASON_RE.search(reason):
        return 'unlock', {'unlock', 'deny', 'reply'}, False
    return 'general', {'reply', 'deny', 'add_15m', 'unlock', 'allow_domain', 'allow_app'}, False


def _resolve_app_candidates(db, device_id, process_name):
    """Resolve verified SHA-256 candidates for an app process name from device inventory and active policy."""
    if not device_id or not process_name:
        return []
    target_lower = str(process_name).strip().lower()
    by_sha = {}
    inv = db.get(m.DeviceAppInventory, str(device_id))
    if inv and inv.document:
        try:
            for item in json.loads(inv.document):
                proc = str(item.get('process_name') or '').strip()
                sha = str(item.get('sha256') or '').strip().lower()
                if proc.lower() == target_lower and len(sha) == 64:
                    by_sha[sha] = {
                        'process_name': proc,
                        'sha256': sha,
                        'display_name': str(item.get('display_name') or '').strip() or proc,
                    }
        except (TypeError, ValueError):
            pass
    pol_rec = core.latest_policy(db, str(device_id))
    if pol_rec is not None:
        try:
            pol = SignedPolicyEnvelope.model_validate_json(pol_rec.envelope).policy
            for rule in pol.app_rules:
                if rule.process_name.lower() == target_lower and rule.sha256 not in by_sha:
                    by_sha[rule.sha256] = {
                        'process_name': rule.process_name,
                        'sha256': rule.sha256,
                        'display_name': rule.process_name,
                    }
        except Exception:
            pass
    return list(by_sha.values())


def request_view(db, record, *, state=_UNSET, context=_UNSET):
    if state is _UNSET:
        state = db.get(m.RequestState, record.id)
    if context is _UNSET:
        context = db.get(m.RequestContext, record.id)
    target_type = context.target_type if context else None
    subject = context.subject if context else None
    request_kind, allowed_actions, structured_target = classify_request_context(record, context)
    device_id = state.device_id if state else None
    app_candidates = _resolve_app_candidates(db, device_id, subject) if request_kind == 'app' else []
    app_sha256 = app_candidates[0]['sha256'] if len(app_candidates) == 1 else None
    app_display_name = app_candidates[0]['display_name'] if app_candidates else None
    return dict(request_id=record.id, reason=record.reason, feedback=record.feedback,
                status=state.status if state else ('answered' if record.feedback else 'pending'),
                device_id=device_id,
                created_at=state.created_at if state else None, decided_at=state.decided_at if state else None,
                command_id=state.command_id if state else None,
                target_type=target_type,
                domain=subject if target_type == 'domain' else None,
                subject=subject,
                block_kind=context.block_kind if context else None,
                request_kind=request_kind,
                allowed_actions=sorted(allowed_actions),
                structured_target=structured_target,
                app_process_name=subject if target_type == 'app' else None,
                app_sha256=app_sha256,
                app_display_name=app_display_name,
                app_candidates=app_candidates)


def review(db, child, record, account, payload, ip):
    state = db.get(m.RequestState, record.id)
    if (state and state.status != 'pending') or (state is None and record.feedback):
        raise HTTPException(409, 'Request already decided; no second grant issued')
    if not state:
        state = m.RequestState(request_id=record.id, status='pending')
        db.add(state)
    context = db.get(m.RequestContext, record.id)
    request_kind, allowed_actions, _structured = classify_request_context(record, context)
    if payload.action not in allowed_actions:
        raise HTTPException(422, f'Action "{payload.action}" is not allowed for request type "{request_kind}"')

    cleaned_feedback = (payload.feedback or '').strip() or None
    if payload.action == 'reply' and not cleaned_feedback:
        raise HTTPException(422, 'Reply feedback is required')

    command = None
    device = None
    if payload.action in {'unlock', 'add_15m', 'allow_domain', 'allow_app'}:
        target_device_id = payload.device_id or state.device_id
        if not target_device_id:
            raise HTTPException(422, 'Choose an owned request device')
        # Check ownership/child membership first (cross-child or foreign device -> 404).
        device = core.device_query(db, account, target_device_id, write=True)
        if device.child_id != child.id:
            raise HTTPException(404, 'Request device not found')
        if state.device_id and payload.device_id and str(payload.device_id) != str(state.device_id):
            raise HTTPException(422, 'Action device does not match request device')

    if payload.action in {'unlock', 'add_15m'}:
        command = commands.create(db, account, device, payload.action, ip)
    elif payload.action in {'allow_domain', 'allow_app'}:
        current = core.latest_policy(db, device.id)
        if not current:
            raise HTTPException(409, 'Publish policy before approving a rule')
        policy = SignedPolicyEnvelope.model_validate_json(current.envelope).policy
        instant = core.stamp()
        data = policy.model_dump(mode='json')
        data.update(policy_id=str(uuid4()), policy_version=policy.policy_version+1,
                    key_id=os.getenv('MMT_SIGNING_KEY_ID', 'sign-v1'),
                    issued_at=instant, expires_at=instant+timedelta(days=7))
        data['nt6_allowlist'] = {**data['nt6_allowlist'], 'hotline_domain': 'tongdai111.vn'}
        if payload.action == 'allow_domain':
            if context and context.target_type == 'domain' and context.subject:
                expected_domain = context.subject.strip().lower().rstrip('.')
                if payload.domain is not None and payload.domain.strip().lower().rstrip('.') != expected_domain:
                    raise HTTPException(422, 'Approval domain does not match requested domain')
                target_domain = expected_domain
            else:
                if payload.domain is None:
                    raise HTTPException(422, 'domain is required for domain approval')
                target_domain = payload.domain.strip().lower().rstrip('.')
            from .extension_policy import _domain_table
            existing_rule = next((r for r in data['domain_rules'] if r['domain'].lower() == target_domain), None)
            category = existing_rule['category'] if existing_rule and existing_rule.get('category') else _domain_table().category(target_domain).value
            rule = {'domain': target_domain, 'category': category, 'action': 'allow'}
            data['domain_rules'] = [r for r in data['domain_rules'] if r['domain'].lower() != target_domain] + [rule]
        else:
            if context and context.target_type == 'app' and context.subject:
                expected_proc = context.subject.strip()
                target_proc = payload.process_name or expected_proc
                if target_proc.lower() != expected_proc.lower():
                    raise HTTPException(422, 'Approval application does not match requested application')
                candidates = _resolve_app_candidates(db, device.id, expected_proc)
                if payload.sha256 is not None:
                    target_sha = payload.sha256.lower()
                    if candidates and target_sha not in {c['sha256'] for c in candidates}:
                        raise HTTPException(422, 'Application SHA-256 does not match verified device identity')
                elif len(candidates) == 1:
                    target_sha = candidates[0]['sha256']
                else:
                    raise HTTPException(422, 'app approval requires an explicitly enrolled name and SHA-256')
            else:
                if payload.process_name is None or payload.sha256 is None:
                    raise HTTPException(422, 'app approval requires an explicitly enrolled name and SHA-256')
                target_proc = payload.process_name
                target_sha = payload.sha256.lower()
            # Explicit approval replaces conflicts on either enrolled identity;
            # retaining another block with that name/hash would still deny it.
            data['app_rules'] = [r for r in data['app_rules'] if
                r['process_name'].lower() != target_proc.lower() and r['sha256'].lower() != target_sha]
            data['app_rules'].append({'process_name': target_proc, 'sha256': target_sha, 'action': 'allow'})
        core.publish_policy(db, account, device, Policy.model_validate(data), ip)
    before = AuditSnapshot(request_id=record.id, request_status='pending')
    state.status = 'denied' if payload.action == 'deny' else 'approved' if payload.action != 'reply' else 'answered'
    state.decided_at = core.stamp().timestamp()
    state.command_id = str(command.command_id) if command else None
    record.feedback = cleaned_feedback
    core.audit(db, account, child, ip, 'request_reviewed', before=before,
               after=AuditSnapshot(request_id=record.id, request_status=state.status,
                                   command_action=payload.action))
    db.flush()
    return request_view(db, record)
