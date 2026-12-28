"""Versioned server APIs; workflows and security live in services."""
import json
import asyncio
from datetime import date
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import text
from shared.contracts.commands import HeartbeatRequest, HeartbeatResponse, CommandAcknowledgement
from shared.contracts.ipc import ChildAppeal
from shared.contracts.events import ActivityBatch, BatchReceipt, AuditSnapshot, SecurityBatch
from shared.contracts.policy import Policy, SignedPolicyEnvelope
from .. import core_models as m, core_schemas as s, database
from ..services import core as service, core_auth as auth

router = APIRouter()


def source_ip(request):
    # Proxy headers are deliberately ignored; configure trusted proxy handling
    # at the ASGI server rather than trusting client-supplied X-Forwarded-For.
    ip = request.client.host if request.client else '127.0.0.1'
    return '127.0.0.1' if ip == 'testclient' else ip


@router.post('/auth/login')
def login(payload: s.Login, request: Request, response: Response, db=Depends(database.get_db)):
    if request.headers.get('origin') not in {None, f'{request.url.scheme}://{request.url.netloc}'}:
        raise HTTPException(403, 'Invalid login origin')
    token, csrf = auth.login(db, payload.username, payload.password, source_ip(request))
    response.set_cookie(auth.COOKIE, token, max_age=43200, secure=True, httponly=True, samesite='lax', path='/api/v1')
    response.headers['Cache-Control'] = 'no-store'
    return {'csrf_token': csrf, 'expires_in': 43200}


@router.post('/auth/child-login')
def child_login(payload: s.ChildLogin, request: Request, response: Response,
                db=Depends(database.get_db)):
    from ..services.children import login_device_pin
    if request.headers.get('origin') not in {None, f'{request.url.scheme}://{request.url.netloc}'}:
        raise HTTPException(403, 'Invalid login origin')
    token, csrf = login_device_pin(db, payload.device_id, payload.pin, source_ip(request))
    response.set_cookie(auth.COOKIE, token, max_age=43200, secure=True, httponly=True, samesite='lax', path='/api/v1')
    response.headers['Cache-Control'] = 'no-store'
    return {'csrf_token': csrf, 'expires_in': 43200}


@router.put('/devices/{device_id}/child-pin', status_code=204)
def set_child_pin(device_id: UUID, payload: s.SetChildPIN, request: Request,
                  db=Depends(database.get_db)):
    import secrets
    from ..services.children import set_device_pin

    # Phase 1: authorize and inspect device under a read-only WAL snapshot.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('BEGIN'))
    try:
        account = auth.session_principal(request, db)
        if account.role != 'parent':
            raise HTTPException(403, 'Parent required')
        device = service.device_query(db, account, device_id, write=True)
        need_child_account = db.query(m.Account).filter_by(
            role='child-view', child_id=device.child_id, parent_id=device.parent_id
        ).first() is None
    finally:
        db.rollback()

    # Phase 2: compute Argon2id hashes OUTSIDE SQLite write lock.
    pin_hash = auth.PASSWORD.hash(payload.pin)
    account_pw_hash = auth.hash_password(secrets.token_urlsafe(32)) if need_child_account else None

    # Phase 3: short BEGIN IMMEDIATE to persist PIN, revoke child sessions, and audit.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        account = auth.session_principal(request, db)
        if account.role != 'parent':
            raise HTTPException(403, 'Parent required')
        device = service.device_query(db, account, device_id, write=True)
        set_device_pin(db, device, payload.pin, pin_hash=pin_hash, account_password_hash=account_pw_hash)
        service.audit(db, account, db.get(m.Child, device.child_id), source_ip(request), 'credentials_reset',
                      after=AuditSnapshot(device_id=device.id, enabled=True))
        db.commit()
    except Exception:
        db.rollback()
        raise


@router.post('/auth/extension-credential')
def issue_extension(request: Request, account=Depends(auth.principal), db=Depends(auth.transaction)):
    return auth.issue_extension(db, account, request.state.core_session)


@router.post('/extension/pulse', status_code=204)
def extension_pulse(payload: s.TimingPulse, request: Request, response: Response,
                    db=Depends(database.get_db)):
    from ..services import browser_timing, extension_policy

    # Phase 1: short BEGIN IMMEDIATE to authenticate credential and stamp last_pulse.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        device = auth._resolve_extension(request, db)
        instant = auth.now()
        cred = request.state.extension_credential
        cred.last_pulse = instant
        device_id = device.id
        db.commit()
    except Exception:
        db.rollback()
        raise

    browser_timing.record(
        cred, payload.domain, payload.browser, instant,
        navigation_enforcing=payload.navigation_enforcing, policy_version=payload.policy_version,
    )

    # Phase 2: build extension policy snapshot under a read-only WAL snapshot (zero write lock).
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('BEGIN'))
    try:
        fresh_device = db.get(m.Device, device_id)
        if fresh_device is not None:
            snapshot = extension_policy.build_extension_policy(db, fresh_device, server_host=request.url.hostname)
            if snapshot['policy_version'] is not None:
                response.headers['X-MMT-Policy-Version'] = str(snapshot['policy_version'])
            response.headers['X-MMT-Policy-Hash'] = snapshot['policy_hash']
    finally:
        db.rollback()
    response.headers['Cache-Control'] = 'no-store'


@router.get('/agent/browser-domain')
def browser_domain(response: Response, browser: Literal['chrome.exe', 'msedge.exe'] = 'chrome.exe',
                   device=Depends(auth.read_agent), db=Depends(auth.read_transaction)):
    from ..services import browser_timing
    state = browser_timing.current_state(db, device.id, browser, auth.now())
    if state['navigation_enforcing']:
        response.headers['X-MMT-Extension-Enforcing'] = '1'
        if state['policy_version'] is not None:
            response.headers['X-MMT-Extension-Policy-Version'] = str(state['policy_version'])
    response.headers['Cache-Control'] = 'no-store'
    return {'domain': state['domain']}


@router.get('/extension/status')
def extension_status(request: Request, response: Response,
                     device=Depends(auth.read_extension), db=Depends(auth.read_transaction)):
    from ..services import extension_policy
    snapshot = extension_policy.build_extension_policy(db, device, server_host=request.url.hostname)
    if snapshot['policy_version'] is not None:
        response.headers['X-MMT-Policy-Version'] = str(snapshot['policy_version'])
    response.headers['X-MMT-Policy-Hash'] = snapshot['policy_hash']
    response.headers['Cache-Control'] = 'no-store'
    return {'device_id': device.id, 'policy_version': snapshot['policy_version']}


@router.get('/extension/policy')
def extension_policy_view(request: Request, response: Response,
                          device=Depends(auth.read_extension), db=Depends(auth.read_transaction)):
    from ..services import extension_policy
    snapshot = extension_policy.build_extension_policy(db, device, server_host=request.url.hostname)
    if snapshot['policy_version'] is not None:
        response.headers['X-MMT-Policy-Version'] = str(snapshot['policy_version'])
    response.headers['X-MMT-Policy-Hash'] = snapshot['policy_hash']
    response.headers['Cache-Control'] = 'no-store'
    return snapshot


@router.get('/extension/notices')
def extension_notices(source: Literal['browser_navigation', 'dns_filter'] | None = None,
                      device=Depends(auth.read_extension), db=Depends(auth.read_transaction)):
    # Only block notices for this device, never sibling reports or policy controls.
    query = (
        db.query(m.Activity, m.ActivityMetadata.source)
        .outerjoin(m.ActivityMetadata, m.ActivityMetadata.delivery_id == m.Activity.delivery_id)
        .filter(m.Activity.device_id == device.id)
    )
    if source is not None:
        query = query.filter(m.Activity.type == 'blocked_domain', m.ActivityMetadata.source == source)
    else:
        query = query.filter(m.Activity.type.in_(['blocked_app', 'blocked_domain']))
    results = []
    for row, meta_source in query.order_by(m.Activity.ts.desc()).limit(30):
        item = json.loads(row.canonical)
        item['delivery_id'] = row.delivery_id
        if meta_source is not None:
            item['source'] = meta_source
        results.append(item)
    return results


@router.post('/extension/blocked-navigation', status_code=204)
def extension_blocked_navigation(payload: s.BlockedNavigationReport, response: Response,
                                 device=Depends(auth.extension), db=Depends(auth.transaction)):
    service.record_blocked_navigation(db, device, payload)
    response.headers['Cache-Control'] = 'no-store'


@router.post('/auth/logout', status_code=204)
def logout(request: Request, response: Response, account=Depends(auth.principal), db=Depends(auth.transaction)):
    db.delete(request.state.core_session)
    response.delete_cookie(auth.COOKIE, path='/api/v1', secure=True, httponly=True, samesite='lax')


@router.get('/children')
def children(account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    return [{'id': c.id, 'name': c.name} for c in auth.children_query(db, account).order_by(m.Child.id)]


@router.get('/children/{child_id}/devices')
def child_devices(child_id: UUID, account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    from datetime import datetime
    child = auth.owned_child(db, account, child_id)
    now_dt = service.stamp()
    devices = db.query(m.Device).filter_by(child_id=child.id, revoked=0).order_by(m.Device.id).all()
    results = []
    for row in devices:
        pol = service.latest_policy(db, row.id)
        pol_issued = None
        if pol is not None:
            try:
                pol_issued = json.loads(pol.envelope).get('policy', {}).get('issued_at')
            except ValueError:
                pol_issued = None
        cmds = db.query(m.PendingCommand).filter_by(device_id=row.id).order_by(m.PendingCommand.sequence).all()
        pending_count = 0
        manual_lock = 'normal'
        for cmd in cmds:
            try:
                doc = json.loads(cmd.document)
            except ValueError:
                continue
            if cmd.status == 'pending':
                exp_raw = doc.get('expires_at')
                try:
                    exp_dt = datetime.fromisoformat(str(exp_raw).replace('Z', '+00:00'))
                except (TypeError, ValueError):
                    exp_dt = None
                if exp_dt is not None and exp_dt > now_dt:
                    pending_count += 1
            elif cmd.status == 'applied' and doc.get('action') in {'lock_now', 'unlock'}:
                manual_lock = 'locked' if doc['action'] == 'lock_now' else 'unlocked'
        has_active_token = db.query(m.DeviceToken.digest).filter_by(
            device_id=row.id, revoked=0,
        ).first() is not None
        results.append({
            'id': row.id,
            'child_id': row.child_id,
            'last_seen': row.last_seen,
            'enrolled': bool(has_active_token or row.last_seen is not None),
            'latest_policy_version': pol.version if pol is not None else None,
            'latest_policy_issued_at': pol_issued,
            'pending_commands_count': pending_count,
            'manual_lock_state': manual_lock,
            'has_pin': db.get(m.ChildPIN, row.id) is not None,
        })
    return results


@router.get('/devices/{device_id}/policy')
def dashboard_policy(device_id: UUID, account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    from ..services.dashboard import policy_view
    return policy_view(db, service.device_query(db, account, device_id))


@router.get('/children/{child_id}/reports')
def aggregate_reports(child_id: UUID, start: date | None = None, days: int = 7,
                      device_id: UUID | None = None,
                      account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    from ..services.core_reports import report
    child = auth.owned_child(db, account, child_id)
    if device_id is None:
        return report(db, child, start, days)
    return report(db, child, start, days, device_id=device_id)


@router.post('/children/{child_id}/requests', status_code=201)
def dashboard_request(child_id: UUID, payload: s.RequestReason, request: Request,
                      account=Depends(auth.principal), db=Depends(auth.transaction)):
    from ..services.dashboard import track_request, request_view
    child = auth.owned_child(db, account, child_id)
    if account.role != 'child-view':
        raise HTTPException(403, 'Child session required')
    record = m.ChildRequest(child_id=child.id, reason=payload.reason)
    db.add(record)
    track_request(
        db,
        record,
        request.state.core_session.device_id,
        target_type=payload.target_type or ('domain' if payload.domain else ('app' if payload.process_name else None)),
        appeal_subject=payload.domain or payload.process_name,
        block_kind=payload.block_kind,
    )
    return request_view(db, record)


@router.post('/children/{child_id}/requests/{request_id}/review')
def review_request(child_id: UUID, request_id: UUID, payload: s.RequestReview, request: Request,
                   account=Depends(auth.parent), db=Depends(auth.transaction)):
    from ..services.dashboard import review
    child = auth.owned_child(db, account, child_id, write=True)
    record = db.query(m.ChildRequest).filter_by(id=str(request_id), child_id=child.id).first()
    if record is None:
        raise HTTPException(404, 'Request not found')
    return review(db, child, record, account, payload, source_ip(request))


@router.post('/children', status_code=201)
def create_child(payload: s.NewChild, request: Request,
                 account=Depends(auth.parent), db=Depends(auth.transaction)):
    child = m.Child(parent_id=account.id, name=payload.name)
    db.add(child)
    db.flush()
    # Audit only opaque child_id (never plaintext child name).
    service.audit(db, account, child, source_ip(request), 'child_created',
                  after=AuditSnapshot(child_id=child.id, enabled=True))
    return {'id': child.id, 'name': child.name}


@router.delete('/children/{child_id}')
def delete_profile(child_id: UUID, request: Request,
                   account=Depends(auth.parent), db=Depends(auth.transaction)):
    from ..services.lifecycle import delete_child
    return delete_child(
        db,
        auth.owned_child(db, account, child_id, write=True),
        account=account,
        ip=source_ip(request),
    )


@router.get('/deletions')
def deletion_status(account=Depends(auth.read_parent), db=Depends(auth.read_transaction)):
    return [{'deletion_id': row.deletion_id, 'device_id': row.device_id,
             'status': 'applied' if row.completed_at is not None else 'pending wipe'}
            for row in db.query(m.DeletionWipe).filter_by(parent_id=account.id).order_by(
                m.DeletionWipe.created_at, m.DeletionWipe.device_id)]


@router.get('/agent/deletion/{device_id}')
def deletion_delivery(device_id: UUID, request: Request, response: Response, db=Depends(auth.read_transaction)):
    from ..services.lifecycle import authorize_wipe
    row = authorize_wipe(db, device_id, request.headers.get('authorization'))
    response.headers['Cache-Control'] = 'no-store'
    return {'command': json.loads(row.command), 'server_time': service.stamp(),
            'wipe_token': request.headers['authorization'].partition(' ')[2]}


@router.get('/server/binding-info')
def server_binding_info(request: Request, response: Response, account=Depends(auth.read_parent)):
    from ..services import binding
    response.headers['Cache-Control'] = 'no-store'
    return binding.build_binding_info(request.url)


@router.post('/children/{child_id}/pairing')
def pairing(child_id: UUID, request: Request, account=Depends(auth.parent), db=Depends(auth.transaction)):
    child = auth.owned_child(db, account, child_id, write=True)
    result = service.create_pairing(db, child)
    # Audit metadata only; never persist the plaintext pairing code or digest.
    service.audit(db, account, child, source_ip(request), 'pairing_created',
                  after=AuditSnapshot(child_id=child.id, enabled=True))
    return result


@router.post('/enroll', status_code=201)
def enroll(payload: s.Pair, request: Request, db=Depends(auth.transaction)):
    auth.limit_login_ip(db, source_ip(request))
    try:
        return service.pair(db, payload, source_ip(request))
    except HTTPException:
        # Persist the IP rate-limit attempt even when pairing fails with 401.
        db.commit()
        raise


@router.post('/auth/refresh')
def refresh(payload: s.Refresh, db=Depends(auth.transaction)):
    return auth.rotate(db, payload.refresh_token)


@router.delete('/devices/{device_id}', status_code=204)
def revoke(device_id: UUID, request: Request, account=Depends(auth.parent), db=Depends(auth.transaction)):
    device = service.device_query(db, account, device_id, write=True)
    device.revoked = 1
    db.query(m.DeviceToken).filter_by(device_id=device.id).update({'revoked': 1})
    from ..services.children import revoke_child_access
    revoke_child_access(db, device.id)
    db.query(m.ChildPIN).filter_by(device_id=device.id).delete()
    db.query(m.Pairing).filter_by(device_id=device.id).delete()
    service.audit(db, account, db.get(m.Child, device.child_id), source_ip(request), 'device_revoked',
                  before=AuditSnapshot(device_id=device.id, enabled=True),
                  after=AuditSnapshot(device_id=device.id, enabled=False))
    from ..services import commands
    commands.defer_notify(db, device.id)


@router.post('/devices/{device_id}/pairing')
def repair(device_id: UUID, request: Request, account=Depends(auth.parent), db=Depends(auth.transaction)):
    device = service.device_query(db, account, device_id, write=True)
    db.query(m.DeviceToken).filter_by(device_id=device.id).update({'revoked': 1})
    from ..services.children import revoke_child_access
    revoke_child_access(db, device.id)
    db.query(m.ChildPIN).filter_by(device_id=device.id).delete()
    db.query(m.Pairing).filter_by(device_id=device.id).delete()
    child = db.get(m.Child, device.child_id)
    service.audit(db, account, child, source_ip(request), 'device_revoked',
                  before=AuditSnapshot(device_id=device.id, enabled=True),
                  after=AuditSnapshot(device_id=device.id, enabled=False))
    from ..services import commands
    commands.defer_notify(db, device.id)
    result = service.create_pairing(db, child, device)
    service.audit(db, account, child, source_ip(request), 'pairing_created',
                  after=AuditSnapshot(child_id=child.id, device_id=device.id, enabled=True))
    return result


@router.put('/devices/{device_id}/policy', response_model=SignedPolicyEnvelope)
def policy_update(device_id: UUID, payload: Policy, request: Request,
                  account=Depends(auth.parent), db=Depends(auth.transaction)):
    return service.publish_policy(db, account, service.device_query(db, account, device_id, write=True),
                                  payload, source_ip(request))


@router.get('/policy', response_model=SignedPolicyEnvelope)
def policy_get(device=Depends(auth.read_agent), db=Depends(auth.read_transaction)):
    policy = service.latest_policy(db, device.id)
    if policy is None:
        raise HTTPException(404, 'Policy not yet published')
    return SignedPolicyEnvelope.model_validate_json(policy.envelope)


@router.post('/heartbeat', response_model=HeartbeatResponse)
def heartbeat(payload: HeartbeatRequest, device=Depends(auth.agent), db=Depends(auth.transaction)):
    return service.heartbeat(db, device, payload)


@router.post('/events/batch', response_model=BatchReceipt)
def events(payload: ActivityBatch, device=Depends(auth.agent), db=Depends(auth.transaction)):
    return service.upload(db, device, payload)


@router.post('/security/batch')
def security_events(payload: SecurityBatch, device=Depends(auth.agent), db=Depends(auth.transaction)):
    return service.upload_security(db, device, payload)


@router.post('/agent/app-inventory', status_code=204)
def upload_app_inventory(payload: s.AppInventoryReport, device=Depends(auth.agent), db=Depends(auth.transaction)):
    instant = auth.now()
    serialized = json.dumps([item.model_dump(mode='json') for item in payload.apps])
    row = db.get(m.DeviceAppInventory, device.id)
    if row:
        row.updated_at = instant
        row.document = serialized
    else:
        db.add(m.DeviceAppInventory(device_id=device.id, updated_at=instant, document=serialized))


@router.get('/devices/{device_id}/apps')
def list_device_apps(device_id: UUID, account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    device = service.device_query(db, account, device_id)
    inv_row = db.get(m.DeviceAppInventory, device.id)
    raw_items = json.loads(inv_row.document) if inv_row else []
    pol_rec = service.latest_policy(db, device.id)
    app_rules = SignedPolicyEnvelope.model_validate_json(pol_rec.envelope).policy.app_rules if pol_rec else ()
    rules_by_sha = {r.sha256: r for r in app_rules}
    rules_by_name = {}
    for r in app_rules:
        rules_by_name.setdefault(r.process_name.lower(), []).append(r)

    name_counts: dict[str, int] = {}
    for item in raw_items:
        k = str(item.get('process_name', '')).lower()
        name_counts[k] = name_counts.get(k, 0) + 1

    seen_shas = set()
    annotated = []
    for item in raw_items:
        sha = str(item['sha256']).lower()
        proc = str(item['process_name'])
        seen_shas.add(sha)
        matched_rule = rules_by_sha.get(sha)
        same_name_rules = rules_by_name.get(proc.lower(), [])
        changed_rule = None
        if matched_rule is None and same_name_rules:
            changed_rule = same_name_rules[0]
        if matched_rule is not None:
            rule_status = 'configured'
            status = 'available'
        elif changed_rule is not None:
            rule_status = 'changed_hash'
            status = 'changed'
        else:
            rule_status = 'unconfigured'
            status = 'newly_detected'
        annotated.append({
            **item,
            'sha256': sha,
            'available': True,
            'status': status,
            'rule_status': rule_status,
            'duplicate_name': name_counts.get(proc.lower(), 0) > 1,
            'existing_rule_action': matched_rule.action.value if matched_rule else (changed_rule.action.value if changed_rule else None),
            'existing_rule_group': (matched_rule.group.value if matched_rule and matched_rule.group else None),
            'existing_rule_limit_seconds': matched_rule.daily_limit_seconds if matched_rule else None,
            'existing_rule_sha256': changed_rule.sha256 if changed_rule else None,
        })

    # Include enrolled policy rules whose binary is not currently present in inventory.
    for r in app_rules:
        if r.sha256 in seen_shas:
            continue
        annotated.append({
            'process_name': r.process_name,
            'sha256': r.sha256,
            'display_name': r.process_name[:-4].capitalize() if r.process_name.lower().endswith('.exe') else r.process_name,
            'source': 'installed',
            'available': False,
            'observed_names': [r.process_name],
            'last_seen': None,
            'status': 'unavailable',
            'rule_status': 'configured',
            'duplicate_name': False,
            'existing_rule_action': r.action.value,
            'existing_rule_group': r.group.value if r.group else None,
            'existing_rule_limit_seconds': r.daily_limit_seconds,
            'existing_rule_sha256': None,
        })

    online = bool(device.last_seen and (auth.now() - device.last_seen) <= 120)
    return {
        'device_id': device.id,
        'updated_at': inv_row.updated_at if inv_row else None,
        'online': online,
        'apps': annotated,
    }


@router.post('/devices/{device_id}/apps/refresh', status_code=202)
def refresh_device_apps(device_id: UUID, account=Depends(auth.parent), db=Depends(auth.transaction)):
    from ..services import commands
    device = service.device_query(db, account, device_id)
    ws_connected = commands.request_inventory_refresh(device.id)
    online = bool(ws_connected or (device.last_seen and (auth.now() - device.last_seen) <= 120))
    return {'device_id': device.id, 'requested': True, 'online': online}


@router.post('/agent/collection-health', status_code=204)
def collection_health(payload: s.CollectionHealth, device=Depends(auth.agent), db=Depends(auth.transaction)):
    row = db.get(m.CollectionHealth, device.id)
    value = json.loads(row.document) if row else {}
    for key, count in payload.gaps.items():
        value[key] = max(value.get(key, 0), count)
    if row:
        row.document = json.dumps(value)
    else:
        db.add(m.CollectionHealth(device_id=device.id, document=json.dumps(value)))


@router.get('/children/{child_id}/collection-health')
def read_collection_health(child_id: UUID, account=Depends(auth.read_parent), db=Depends(auth.read_transaction)):
    child = auth.owned_child(db, account, child_id)
    return [{'device_id': row.device_id, 'gaps': json.loads(row.document)}
        for row in db.query(m.CollectionHealth).join(m.Device, m.Device.id == m.CollectionHealth.device_id).filter(
            m.Device.child_id == child.id).order_by(m.CollectionHealth.device_id)]


@router.get('/audit')
def parent_audit(offset: int = 0, limit: int = 100,
                 account=Depends(auth.read_parent), db=Depends(auth.read_transaction)):
    if not 0 <= offset or not 1 <= limit <= 100:
        raise HTTPException(422, 'Invalid pagination')
    records = db.query(m.AuditRecord).filter_by(parent_id=account.id).order_by(
        m.AuditRecord.ts, m.AuditRecord.id).offset(offset).limit(limit).all()
    return [json.loads(r.document) for r in records]


@router.get('/children/{child_id}/audit')
def audit(child_id: UUID, offset: int = 0, limit: int = 100,
          account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    child = auth.owned_child(db, account, child_id)
    if not 0 <= offset or not 1 <= limit <= 100:
        raise HTTPException(422, 'Invalid pagination')
    records = db.query(m.AuditRecord).filter_by(parent_id=child.parent_id, child_id=child.id).order_by(
        m.AuditRecord.ts, m.AuditRecord.id).offset(offset).limit(limit).all()
    return [json.loads(r.document) for r in records]


@router.get('/children/{child_id}/events')
def reports(child_id: UUID, offset: int = 0, limit: int = 100,
            account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    child = auth.owned_child(db, account, child_id)
    if not 0 <= offset or not 1 <= limit <= 100:
        raise HTTPException(422, 'Invalid pagination')
    return [json.loads(r.canonical) for r in db.query(m.Activity).filter_by(child_id=child.id).order_by(
        m.Activity.ts, m.Activity.delivery_id).offset(offset).limit(limit)]


@router.post('/requests', status_code=201)
def request_time(payload: s.RequestReason, device=Depends(auth.agent), db=Depends(auth.transaction)):
    record = m.ChildRequest(child_id=device.child_id, reason=payload.reason)
    db.add(record)
    db.flush()
    from ..services.dashboard import track_request
    track_request(
        db,
        record,
        device.id,
        target_type=payload.target_type or ('domain' if payload.domain else ('app' if payload.process_name else None)),
        appeal_subject=payload.domain or payload.process_name,
        block_kind=payload.block_kind,
    )
    return {'id': record.id}


@router.get('/admin/accounts')
def accounts(account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    if account.role != 'admin':
        raise HTTPException(403, 'Administrator required')
    return [{'id': a.id, 'username': a.username, 'role': a.role} for a in db.query(m.Account).order_by(m.Account.id)]


@router.post('/devices/{device_id}/commands')
def issue_command(device_id: UUID, payload: s.NewCommand, request: Request,
                  account=Depends(auth.parent), db=Depends(auth.transaction)):
    from ..services import commands
    return commands.create(db, account, service.device_query(db, account, device_id, write=True),
                           payload.action, source_ip(request), payload.expires_at)


@router.get('/devices/{device_id}/commands')
def command_states(device_id: UUID, request: Request, db=Depends(database.get_db)):
    from ..services import commands

    def _row_view(row):
        error_code = None
        if row.acknowledgement:
            try:
                error_code = json.loads(row.acknowledgement).get('error_code')
            except ValueError:
                error_code = None
        return {'command': json.loads(row.document), 'status': row.status, 'error_code': error_code}

    # Read under a WAL snapshot first; upgrade to BEGIN IMMEDIATE ONLY when an
    # overdue pending command actually needs a durable expiry transition.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('BEGIN'))
    try:
        account = auth.session_principal(request, db)
        if account.role != 'parent':
            raise HTTPException(403, 'Parent required')
        device = service.device_query(db, account, device_id)
        rows = db.query(m.PendingCommand).filter_by(device_id=device.id).order_by(
            m.PendingCommand.sequence
        ).all()
        now = service.stamp()
        has_overdue = any(
            row.status == 'pending' and commands.adapter.validate_json(row.document).expires_at <= now
            for row in rows
        )
        if not has_overdue:
            return [_row_view(row) for row in rows]
    finally:
        db.rollback()

    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        account = auth.session_principal(request, db)
        if account.role != 'parent':
            raise HTTPException(403, 'Parent required')
        device = service.device_query(db, account, device_id)
        commands.pending(db, device)
        rows = db.query(m.PendingCommand).filter_by(device_id=device.id).order_by(
            m.PendingCommand.sequence
        ).all()
        result = [_row_view(row) for row in rows]
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


@router.post('/commands/ack', status_code=204)
def command_ack(payload: CommandAcknowledgement,
                device=Depends(auth.agent), db=Depends(auth.transaction)):
    from ..services import commands
    commands.acknowledge(db, device, payload)


@router.websocket('/commands')
async def command_socket(socket: WebSocket):
    from ..services import commands
    from .. import database

    def read_state():
        with database.SessionLocal() as db:
            return commands.read_socket_state(db, socket.headers.get('authorization'))

    recv_task = None
    registered = False
    device_id = None
    loop = asyncio.get_running_loop()
    wake = asyncio.Event()
    try:
        if socket.headers.get('origin') is not None:
            await socket.close(code=1008)
            return
        device_id, _, last_sent_policy_version = await asyncio.to_thread(read_state)
        await socket.accept()
        commands.register_waiter(device_id, loop, wake)
        registered = True
        recv_task = asyncio.create_task(socket.receive())
        while True:
            wake.clear()
            _, pending_rows, latest_version = await asyncio.to_thread(read_state)
            for command in pending_rows:
                await socket.send_json(command)
            if latest_version is not None and (
                last_sent_policy_version is None or latest_version > last_sent_policy_version
            ):
                await socket.send_json({
                    'type': 'policy_updated',
                    'device_id': device_id,
                    'policy_version': latest_version,
                })
                last_sent_policy_version = latest_version
            if commands.consume_inventory_refresh(device_id):
                await socket.send_json({
                    'type': 'inventory_refresh',
                    'device_id': device_id,
                })
            if wake.is_set():
                continue
            timeout = (
                commands.COMMAND_SOCKET_RETRY_SECONDS
                if pending_rows
                else commands.COMMAND_SOCKET_FALLBACK_SECONDS
            )
            wake_task = asyncio.create_task(wake.wait())
            try:
                done, _ = await asyncio.wait(
                    {wake_task, recv_task},
                    timeout=timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                if not wake_task.done():
                    wake_task.cancel()
                    try:
                        await wake_task
                    except asyncio.CancelledError:
                        pass
            if recv_task in done:
                message = recv_task.result()
                if message.get('type') == 'websocket.disconnect':
                    return
                recv_task = asyncio.create_task(socket.receive())
    except HTTPException:
        await socket.close(code=1008)
    except (WebSocketDisconnect, RuntimeError):
        return
    finally:
        if registered and device_id is not None:
            commands.unregister_waiter(device_id, loop, wake)
        if recv_task is not None and not recv_task.done():
            recv_task.cancel()
            try:
                await recv_task
            except (asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                pass


@router.get('/agent/transparency/{kind}')
def agent_transparency(kind: str, offset: int = 0, limit: int = 100, since_ts: float | None = None,
                       device=Depends(auth.read_agent), db=Depends(auth.read_transaction)):
    if kind not in {'events', 'audit', 'requests'} or offset < 0 or not 1 <= limit <= 500:
        raise HTTPException(422, 'Invalid transparency page')
    if kind == 'events':
        query = db.query(m.Activity).filter_by(child_id=device.child_id)
        if since_ts is not None:
            query = query.filter(m.Activity.ts >= since_ts)
        return [json.loads(row.canonical) for row in query.order_by(
            m.Activity.ts, m.Activity.delivery_id).offset(offset).limit(limit)]
    if kind == 'audit':
        query = db.query(m.AuditRecord).filter_by(parent_id=device.parent_id, child_id=device.child_id)
        if since_ts is not None:
            query = query.filter(m.AuditRecord.ts >= since_ts)
        return [json.loads(row.document) for row in query.order_by(
            m.AuditRecord.ts, m.AuditRecord.id).offset(offset).limit(limit)]
    from ..services.dashboard import request_view
    req_query = (
        db.query(m.ChildRequest, m.RequestState, m.RequestContext)
        .outerjoin(m.RequestState, m.RequestState.request_id == m.ChildRequest.id)
        .outerjoin(m.RequestContext, m.RequestContext.request_id == m.ChildRequest.id)
        .filter(m.ChildRequest.child_id == device.child_id)
    )
    if since_ts is not None:
        req_query = req_query.filter(m.RequestState.created_at >= since_ts)
    rows = req_query.order_by(m.RequestState.created_at.desc(), m.ChildRequest.id).offset(offset).limit(limit).all()
    return [request_view(db, req, state=st, context=ctx) for req, st, ctx in rows]


@router.post('/agent/appeals')
def agent_appeal(payload: ChildAppeal,
                 device=Depends(auth.agent), db=Depends(auth.transaction)):
    reason = payload.label + (': ' + payload.subject if payload.subject else '')
    existing = db.get(m.ChildRequest, str(payload.request_id))
    if existing and (existing.child_id != device.child_id or existing.reason != reason):
        raise HTTPException(409, 'Request ID conflict')
    if not existing:
        from ..services.dashboard import track_request
        record = m.ChildRequest(id=str(payload.request_id), child_id=device.child_id, reason=reason)
        db.add(record)
        target_type = payload.target_type or ('time' if payload.kind == 'request_more_time' else None)
        track_request(db, record, device.id, target_type=target_type, appeal_subject=payload.subject)
    return {'request_id': payload.request_id, 'status': 'queued'}


@router.get('/children/{child_id}/requests')
def child_requests(child_id: UUID, offset: int = 0, account=Depends(auth.read_principal), db=Depends(auth.read_transaction)):
    from ..services.dashboard import request_view
    child = auth.owned_child(db, account, child_id)
    if offset < 0:
        raise HTTPException(422, 'Invalid pagination')
    rows = (
        db.query(m.ChildRequest, m.RequestState, m.RequestContext)
        .outerjoin(m.RequestState, m.RequestState.request_id == m.ChildRequest.id)
        .outerjoin(m.RequestContext, m.RequestContext.request_id == m.ChildRequest.id)
        .filter(m.ChildRequest.child_id == child.id)
        .order_by(m.RequestState.created_at.desc(), m.ChildRequest.id)
        .offset(offset)
        .limit(100)
        .all()
    )
    return [request_view(db, req, state=st, context=ctx) for req, st, ctx in rows]


@router.patch('/children/{child_id}/requests/{request_id}')
def reply_to_child(child_id: UUID, request_id: UUID, payload: s.RequestFeedback,
                   request: Request, account=Depends(auth.parent), db=Depends(auth.transaction)):
    child = auth.owned_child(db, account, child_id, write=True)
    record = db.query(m.ChildRequest).filter_by(id=str(request_id), child_id=child.id).first()
    if record is None:
        raise HTTPException(404, 'Request not found')
    from ..services.dashboard import review
    return review(db, child, record, account, s.RequestReview(action='reply', feedback=payload.feedback), source_ip(request))


@router.get('/agent/status')
def agent_status(device=Depends(auth.agent), db=Depends(auth.transaction)):
    return service.agent_status(db, device)


@router.post('/agent/usage', status_code=204)
def cumulative_usage(payload: list[s.UsageObservation], device=Depends(auth.agent), db=Depends(auth.transaction)):
    from uuid import uuid5, NAMESPACE_URL
    from zoneinfo import ZoneInfo
    record = service.latest_policy(db, device.id)
    if record is None or len(payload) > 31:
        raise HTTPException(422, 'Invalid usage reconciliation')
    policy = SignedPolicyEnvelope.model_validate_json(record.envelope).policy
    _, today = service.quota_period(device.child_id, policy.timezone, db)
    for item in payload:
        if item.day > today:
            raise HTTPException(422, 'Future usage day')
        period = str(uuid5(NAMESPACE_URL, f'mmt-quota:{device.child_id}:{item.day.isoformat()}'))
        usage = db.get(m.HeartbeatUsage, (device.id, period))
        if usage is None:
            db.add(m.HeartbeatUsage(device_id=device.id, period_id=period, used_seconds=item.used_seconds))
            db.flush()
        else:
            usage.used_seconds = max(usage.used_seconds, item.used_seconds)


@router.post('/commands/{command_id}/wipe-ticket')
def wipe_ticket(command_id: UUID, device=Depends(auth.agent), db=Depends(auth.transaction)):
    import secrets
    row = db.query(m.PendingCommand).filter_by(id=str(command_id), device_id=device.id).first()
    if row is None or json.loads(row.document)['action'] != 'wipe_local_data':
        raise HTTPException(404, 'Wipe not found')
    ticket = secrets.token_urlsafe(32)
    row.wipe_digest = auth.digest(ticket)
    return {'wipe_token': ticket}


@router.post('/commands/wipe-ack', status_code=204)
def wipe_ack(payload: CommandAcknowledgement, request: Request, db=Depends(auth.transaction)):
    from ..services import lifecycle
    if db.get(m.DeletionWipe, str(payload.device_id)) is not None:
        row = lifecycle.authorize_wipe(db, payload.device_id, request.headers.get('authorization'), receipt=payload)
        lifecycle.acknowledge(db, row, payload)
        return
    from ..services import commands
    import secrets
    row = db.get(m.PendingCommand, str(payload.command_id))
    scheme, _, token = request.headers.get('authorization', '').partition(' ')
    if (row is None or scheme != 'Bearer' or not row.wipe_digest or
            not secrets.compare_digest(row.wipe_digest, auth.digest(token)) or
            row.device_id != str(payload.device_id) or json.loads(row.document)['action'] != 'wipe_local_data'):
        raise HTTPException(401, 'Wipe acknowledgement capability required')
    # Narrow authority works after normal device credentials are revoked. It
    # permits only this receipt, never event upload/reporting/refresh/enrollment.
    device = db.get(m.Device, row.device_id)
    commands.acknowledge(db, device, payload)
