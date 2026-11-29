"""Versioned server APIs; workflows and security live in services."""
import json
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from shared.contracts.commands import HeartbeatRequest, HeartbeatResponse
from shared.contracts.events import ActivityBatch, BatchReceipt, AuditSnapshot
from shared.contracts.policy import Policy, SignedPolicyEnvelope
from .. import core_models as m, core_schemas as s
from ..services import core as service, core_auth as auth

router = APIRouter()


def source_ip(request):
    # Proxy headers are deliberately ignored; configure trusted proxy handling
    # at the ASGI server rather than trusting client-supplied X-Forwarded-For.
    ip = request.client.host if request.client else '127.0.0.1'
    return '127.0.0.1' if ip == 'testclient' else ip


@router.post('/auth/login')
def login(payload: s.Login, request: Request, response: Response, db=Depends(auth.transaction)):
    if request.headers.get('origin') not in {None, f'{request.url.scheme}://{request.url.netloc}'}:
        raise HTTPException(403, 'Invalid login origin')
    account = db.query(m.Account).filter_by(username=payload.username).first()
    if account and account.role == 'child-view':
        raise HTTPException(401, 'Use device-bound child login')
    token, csrf = auth.login(db, payload.username, payload.password, source_ip(request))
    response.set_cookie(auth.COOKIE, token, max_age=43200, secure=True, httponly=True, samesite='lax', path='/api/v1')
    response.headers['Cache-Control'] = 'no-store'
    return {'csrf_token': csrf, 'expires_in': 43200}


@router.post('/auth/child-login')
def child_login(payload: s.Login, request: Request, response: Response,
                device=Depends(auth.agent), db=Depends(auth.transaction)):
    account = db.query(m.Account).filter_by(username=payload.username, role='child-view',
        child_id=device.child_id, parent_id=device.parent_id).first()
    if account is None:
        raise HTTPException(401, 'Child account does not match device')
    token, csrf = auth.login(db, payload.username, payload.password, source_ip(request))
    db.flush()
    db.get(m.Session, auth.digest(token)).device_id = device.id
    response.set_cookie(auth.COOKIE, token, max_age=43200, secure=True, httponly=True, samesite='lax', path='/api/v1')
    return {'csrf_token': csrf, 'expires_in': 43200}


@router.post('/auth/logout', status_code=204)
def logout(request: Request, response: Response, account=Depends(auth.principal), db=Depends(auth.transaction)):
    db.delete(request.state.core_session)
    response.delete_cookie(auth.COOKIE, path='/api/v1', secure=True, httponly=True, samesite='lax')


@router.get('/children')
def children(account=Depends(auth.principal), db=Depends(auth.transaction)):
    return [{'id': c.id, 'name': c.name} for c in auth.children_query(db, account).order_by(m.Child.id)]


@router.post('/children', status_code=201)
def create_child(payload: s.NewChild, account=Depends(auth.parent), db=Depends(auth.transaction)):
    child = m.Child(parent_id=account.id, name=payload.name)
    db.add(child)
    db.flush()
    return {'id': child.id, 'name': child.name}


@router.post('/children/{child_id}/pairing')
def pairing(child_id: UUID, account=Depends(auth.parent), db=Depends(auth.transaction)):
    return service.create_pairing(db, auth.owned_child(db, account, child_id, write=True))


@router.post('/enroll', status_code=201)
def enroll(payload: s.Pair, request: Request, db=Depends(auth.transaction)):
    return service.pair(db, payload, source_ip(request))


@router.post('/auth/refresh')
def refresh(payload: s.Refresh, db=Depends(auth.transaction)):
    return auth.rotate(db, payload.refresh_token)


@router.delete('/devices/{device_id}', status_code=204)
def revoke(device_id: UUID, request: Request, account=Depends(auth.parent), db=Depends(auth.transaction)):
    device = service.device_query(db, account, device_id, write=True)
    device.revoked = 1
    db.query(m.DeviceToken).filter_by(device_id=device.id).update({'revoked': 1})
    db.query(m.Session).filter_by(device_id=device.id).delete()
    service.audit(db, account, db.get(m.Child, device.child_id), source_ip(request), 'device_revoked',
                  before=AuditSnapshot(device_id=device.id, enabled=True),
                  after=AuditSnapshot(device_id=device.id, enabled=False))


@router.post('/devices/{device_id}/pairing')
def repair(device_id: UUID, request: Request, account=Depends(auth.parent), db=Depends(auth.transaction)):
    device = service.device_query(db, account, device_id, write=True)
    db.query(m.DeviceToken).filter_by(device_id=device.id).update({'revoked': 1})
    db.query(m.Session).filter_by(device_id=device.id).delete()
    db.query(m.Pairing).filter_by(device_id=device.id).delete()
    child = db.get(m.Child, device.child_id)
    service.audit(db, account, child, source_ip(request), 'device_revoked',
                  before=AuditSnapshot(device_id=device.id, enabled=True),
                  after=AuditSnapshot(device_id=device.id, enabled=False))
    return service.create_pairing(db, child, device)


@router.put('/devices/{device_id}/policy', response_model=SignedPolicyEnvelope)
def policy_update(device_id: UUID, payload: Policy, request: Request,
                  account=Depends(auth.parent), db=Depends(auth.transaction)):
    return service.publish_policy(db, account, service.device_query(db, account, device_id, write=True),
                                  payload, source_ip(request))


@router.get('/policy', response_model=SignedPolicyEnvelope)
def policy_get(device=Depends(auth.agent), db=Depends(auth.transaction)):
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


@router.get('/children/{child_id}/audit')
def audit(child_id: UUID, offset: int = 0, limit: int = 100,
          account=Depends(auth.principal), db=Depends(auth.transaction)):
    child = auth.owned_child(db, account, child_id)
    if not 0 <= offset or not 1 <= limit <= 100:
        raise HTTPException(422, 'Invalid pagination')
    records = db.query(m.AuditRecord).filter_by(parent_id=child.parent_id, child_id=child.id).order_by(
        m.AuditRecord.ts, m.AuditRecord.id).offset(offset).limit(limit).all()
    return [json.loads(r.document) for r in records]


@router.get('/children/{child_id}/events')
def reports(child_id: UUID, offset: int = 0, limit: int = 100,
            account=Depends(auth.principal), db=Depends(auth.transaction)):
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
    return {'id': record.id}


@router.get('/admin/accounts')
def accounts(account=Depends(auth.principal), db=Depends(auth.transaction)):
    if account.role != 'admin':
        raise HTTPException(403, 'Administrator required')
    return [{'id': a.id, 'username': a.username, 'role': a.role} for a in db.query(m.Account).order_by(m.Account.id)]
