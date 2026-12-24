"""Durable credentials, transactional lockout and query-scoped authorization."""
import hashlib
import secrets
import time
from fastapi import Depends, HTTPException, Request
from passlib.hash import argon2
from sqlalchemy import text
from .. import database, core_models as m

COOKIE = 'mmt_session'
PASSWORD = argon2.using(type='ID', memory_cost=65536, time_cost=3, parallelism=2)
# A fixed hash is only a timing equalizer; it never authenticates an account.
DUMMY_HASH = PASSWORD.hash(secrets.token_urlsafe(32))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(value):
    if not 10 <= len(value) <= 1024:
        raise ValueError('Passwords require 10–1024 characters')
    return PASSWORD.hash(value)


def now():
    return time.time()


def transaction(db=Depends(database.get_db)):
    # SQLite serializes read-modify-write transitions: lockout, single-use
    # pairing/refresh, policy versions and deduplication cannot race.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise


def login(db, username, password, ip):
    # Phase 1: short BEGIN IMMEDIATE to enforce IP rate limit and lockout check.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        instant = now()
        limit_login_ip(db, ip)
        account = db.query(m.Account).filter_by(username=username).first()
        is_child_view = bool(account and account.role == 'child-view')
        if account and not is_child_view and account.locked_until > instant:
            db.commit()
            raise HTTPException(429, 'Account temporarily locked')
        account_id = None if is_child_view else (account.id if account else None)
        target_hash = DUMMY_HASH if (account is None or is_child_view) else account.password_hash
        db.commit()
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise

    # Phase 2: CPU/memory-intensive Argon2id verification OUTSIDE SQLite write lock.
    valid = PASSWORD.verify(password, target_hash)

    # Phase 3: short BEGIN IMMEDIATE to record failure/lockout or create session.
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('PRAGMA secure_delete=ON'))
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        instant = now()
        account = db.get(m.Account, account_id) if account_id is not None else None
        if account and account.locked_until > instant:
            db.commit()
            raise HTTPException(429, 'Account temporarily locked')
        if not valid or account is None:
            if account:
                if account.locked_until:
                    account.failures, account.locked_until = 0, 0
                account.failures += 1
                if account.failures >= 5:
                    account.locked_until = instant + 900
            db.commit()  # Failure evidence must survive the HTTP exception.
            raise HTTPException(401, 'Invalid credentials')
        account.failures, account.locked_until = 0, 0
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        db.add(m.Session(digest=digest(token), account_id=account.id,
                         csrf_digest=digest(csrf), expires=instant + 43200))
        db.commit()
        return token, csrf
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise


def read_transaction(db=Depends(database.get_db)):
    """WAL snapshot reads must not reserve the urgent-command writer lock."""
    db.execute(text('PRAGMA foreign_keys=ON'))
    db.execute(text('BEGIN'))
    try:
        yield db
    finally:
        db.rollback()


def session_principal(request, db):
    session = db.query(m.Session).filter(m.Session.digest == digest(request.cookies.get(COOKIE, '')),
                                        m.Session.expires > now()).first()
    if session is None:
        raise HTTPException(401, 'Session required')
    account = db.get(m.Account, session.account_id)
    if account is None:
        raise HTTPException(401, 'Account unavailable')
    if account.role == 'child-view' and (not session.device_id or not db.query(m.Device).filter_by(
            id=session.device_id, child_id=account.child_id, parent_id=account.parent_id, revoked=0).first()):
        raise HTTPException(401, 'Child device session revoked')
    if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        supplied = request.headers.get('x-csrf-token', '')
        origin = request.headers.get('origin')
        if (not supplied or not secrets.compare_digest(digest(supplied), session.csrf_digest)
                or (origin and origin != f'{request.url.scheme}://{request.url.netloc}')):
            raise HTTPException(403, 'CSRF verification failed')
    request.state.core_session = session
    return account


def principal(request: Request, db=Depends(transaction)):
    return session_principal(request, db)


def read_principal(request: Request, db=Depends(read_transaction)):
    return session_principal(request, db)


def parent(account=Depends(principal)):
    if account.role != 'parent':
        raise HTTPException(403, 'Parent required')
    return account


def read_parent(account=Depends(read_principal)):
    if account.role != 'parent':
        raise HTTPException(403, 'Parent required')
    return account


def children_query(db, account, write=False):
    query = db.query(m.Child).filter(m.Child.parent_id == (account.id if account.role == 'parent' else account.parent_id))
    if account.role == 'child-view' and not write:
        return query.filter(m.Child.id == account.child_id)
    if account.role != 'parent':
        raise HTTPException(403, 'No activity access')
    return query


def owned_child(db, account, child_id, write=False):
    child = children_query(db, account, write).filter(m.Child.id == str(child_id)).first()
    if child is None:
        raise HTTPException(404, 'Child not found')
    return child


def _resolve_agent(request: Request, db):
    scheme, _, token = request.headers.get('authorization', '').partition(' ')
    record = db.query(m.DeviceToken).filter_by(digest=digest(token), kind='access', revoked=0).filter(
        m.DeviceToken.expires > now()).first() if scheme.lower() == 'bearer' else None
    device = db.query(m.Device).filter_by(id=record.device_id, revoked=0).first() if record else None
    if device is None:
        raise HTTPException(401, 'Valid device access token required')
    return device


def agent(request: Request, db=Depends(transaction)):
    return _resolve_agent(request, db)


def read_agent(request: Request, db=Depends(read_transaction)):
    return _resolve_agent(request, db)


def issue_tokens(db, device, family=None):
    family = family or secrets.token_hex(16)
    result = {'device_id': device.id, 'child_id': device.child_id, 'access_expires_in': 900,
              'refresh_expires_in': 2592000, 'token_type': 'Bearer'}
    for kind, ttl in [('access', 900), ('refresh', 2592000)]:
        token = secrets.token_urlsafe(32)
        db.add(m.DeviceToken(digest=digest(token), device_id=device.id, family=family,
                             kind=kind, expires=now() + ttl))
        result[kind + '_token'] = token
    return result


def rotate(db, token):
    record = db.get(m.DeviceToken, digest(token))
    if record is None or record.kind != 'refresh':
        raise HTTPException(401, 'Invalid refresh token')
    if record.used:
        from uuid import uuid4
        from shared.contracts.events import SecurityEvent
        from . import commands, core
        db.query(m.DeviceToken).filter_by(family=record.family).update({'revoked': 1})
        device = db.get(m.Device, record.device_id)
        if device is not None:
            event = SecurityEvent(
                security_event_id=uuid4(),
                ts=core.stamp(),
                device_id=device.id,
                child_id=device.child_id,
                type='enforcement_fault',
                reason_code='refresh_token_reuse',
            )
            db.add(m.SecurityRecord(
                id=str(event.security_event_id),
                device_id=device.id,
                child_id=device.child_id,
                ts=event.ts.timestamp(),
                document=event.model_dump_json(),
            ))
            commands.defer_notify(db, device.id)
        db.commit()
        raise HTTPException(401, 'Refresh reuse; token family revoked')
    device = db.query(m.Device).filter_by(id=record.device_id, revoked=0).first()
    if record.revoked or record.expires <= now() or device is None:
        raise HTTPException(401, 'Expired or revoked refresh token')
    record.used = 1
    db.query(m.DeviceToken).filter_by(family=record.family, kind='access', revoked=0).update({'revoked': 1})
    return issue_tokens(db, device, record.family)


def limit_login_ip(db, ip):
    instant = now()
    rate = db.get(m.LoginRate, ip)
    if rate is None:
        rate = m.LoginRate(ip=ip, window=instant, attempts=0)
        db.add(rate)
    if instant - rate.window >= 900:
        rate.window, rate.attempts = instant, 0
    rate.attempts += 1
    if rate.attempts > 20:
        db.commit()
        raise HTTPException(429, 'IP login limit; retry after fifteen minutes')


def _resolve_extension(request: Request, db):
    scheme, _, token = request.headers.get('authorization', '').partition(' ')
    record = db.get(m.ExtensionCredential, digest(token)) if scheme.lower() == 'bearer' else None
    device = db.query(m.Device).filter_by(id=record.device_id, revoked=0).first() if record else None
    if record is None or record.expires <= now() or device is None:
        raise HTTPException(401, 'Valid extension credential required')
    request.state.extension_credential = record
    return device


def extension(request: Request, db=Depends(transaction)):
    return _resolve_extension(request, db)


def read_extension(request: Request, db=Depends(read_transaction)):
    return _resolve_extension(request, db)


def issue_extension(db, account, session):
    if account.role != 'child-view':
        raise HTTPException(403, 'Device-bound child session required')
    db.query(m.ExtensionCredential).filter_by(device_id=session.device_id).delete()
    token = secrets.token_urlsafe(32)
    db.add(m.ExtensionCredential(digest=digest(token), device_id=session.device_id, expires=now()+43200))
    return {'extension_token': token, 'expires_in': 43200, 'device_id': session.device_id,
            'scopes': ['timing-pulse', 'status', 'notice-display']}
