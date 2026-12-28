"""Dashboard policy templates and durable, atomic request decisions."""
import json
import os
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


def request_view(db, record, *, state=_UNSET, context=_UNSET):
    if state is _UNSET:
        state = db.get(m.RequestState, record.id)
    if context is _UNSET:
        context = db.get(m.RequestContext, record.id)
    target_type = context.target_type if context else None
    subject = context.subject if context else None
    return dict(request_id=record.id, reason=record.reason, feedback=record.feedback,
                status=state.status if state else ('answered' if record.feedback else 'pending'),
                device_id=state.device_id if state else None,
                created_at=state.created_at if state else None, decided_at=state.decided_at if state else None,
                command_id=state.command_id if state else None,
                target_type=target_type,
                domain=subject if target_type == 'domain' else None,
                subject=subject,
                block_kind=context.block_kind if context else None)


def review(db, child, record, account, payload, ip):
    state = db.get(m.RequestState, record.id)
    if state and state.status != 'pending':
        raise HTTPException(409, 'Request already decided; no second grant issued')
    if not state:
        state = m.RequestState(request_id=record.id, status='pending')
        db.add(state)
    command = None
    if payload.action in {'unlock', 'add_15m'}:
        device_id = payload.device_id or state.device_id
        if not device_id:
            raise HTTPException(422, 'Choose an owned request device')
        device = core.device_query(db, account, device_id, write=True)
        if device.child_id != child.id:
            raise HTTPException(404, 'Request device not found')
        command = commands.create(db, account, device, payload.action, ip)
    elif payload.action in {'allow_domain', 'allow_app'}:
        if not (payload.device_id or state.device_id):
            raise HTTPException(422, 'Choose an owned request device')
        device = core.device_query(db, account, payload.device_id or state.device_id, write=True)
        if device.child_id != child.id:
            raise HTTPException(404, 'Request device not found')
        current = core.latest_policy(db, device.id)
        if not current:
            raise HTTPException(409, 'Publish policy before approving a rule')
        policy = SignedPolicyEnvelope.model_validate_json(current.envelope).policy
        instant = core.stamp()
        import os
        data = policy.model_dump(mode='json')
        data.update(policy_id=str(uuid4()), policy_version=policy.policy_version+1,
                    key_id=os.getenv('MMT_SIGNING_KEY_ID', 'sign-v1'),
                    issued_at=instant, expires_at=instant+timedelta(days=7))
        data['nt6_allowlist'] = {**data['nt6_allowlist'], 'hotline_domain': 'tongdai111.vn'}
        if payload.action == 'allow_domain':
            from .extension_policy import _domain_table
            rule = {'domain': payload.domain, 'category': _domain_table().category(payload.domain).value, 'action': 'allow'}
            data['domain_rules'] = [r for r in data['domain_rules'] if r['domain'] != payload.domain] + [rule]
        else:
            # Explicit approval replaces conflicts on either enrolled identity;
            # retaining another block with that name/hash would still deny it.
            data['app_rules'] = [r for r in data['app_rules'] if
                r['process_name'].lower() != payload.process_name.lower() and r['sha256'] != payload.sha256]
            data['app_rules'].append({'process_name': payload.process_name, 'sha256': payload.sha256, 'action': 'allow'})
        core.publish_policy(db, account, device, Policy.model_validate(data), ip)
    before = AuditSnapshot(request_id=record.id, request_status='pending')
    state.status = 'denied' if payload.action == 'deny' else 'approved' if payload.action != 'reply' else 'answered'
    state.decided_at = core.stamp().timestamp()
    state.command_id = str(command.command_id) if command else None
    record.feedback = payload.feedback
    core.audit(db, account, child, ip, 'request_reviewed', before=before,
               after=AuditSnapshot(request_id=record.id, request_status=state.status,
                                   command_action=payload.action))
    db.flush()
    return request_view(db, record)
