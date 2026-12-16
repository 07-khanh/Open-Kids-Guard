"""Durable urgent delivery. Every connection is device authenticated/revocable.

WSS polls the durable queue at 250ms; heartbeat supplies the same commands.
There is no second in-memory device connection registry.
"""
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from pydantic import TypeAdapter
from sqlalchemy import func

from shared.contracts.commands import Command, CommandAcknowledgement
from shared.contracts.events import AuditSnapshot
from shared.contracts.policy import SignedPolicyEnvelope
from .. import core_models as m
from . import core, core_auth as auth


adapter = TypeAdapter(Command)


def authenticate(db, authorization):
    scheme, _, token = (authorization or '').partition(' ')
    record = db.query(m.DeviceToken).filter_by(digest=auth.digest(token), kind='access', revoked=0).filter(
        m.DeviceToken.expires > auth.now()).first() if scheme.lower() == 'bearer' else None
    device = db.query(m.Device).filter_by(id=record.device_id, revoked=0).first() if record else None
    if device is None:
        raise HTTPException(401, 'Valid device access token required')
    return device


def create(db, account, device, action, ip, expires_at=None):
    record = core.latest_policy(db, device.id)
    if record is None:
        raise HTTPException(409, 'Publish policy before commands')
    policy = SignedPolicyEnvelope.model_validate_json(record.envelope).policy
    sequence = db.query(func.coalesce(func.max(m.PendingCommand.sequence), 0)).filter_by(device_id=device.id).scalar() + 1
    instant = core.stamp()
    if action == 'schedule_exception' and (expires_at is None or not instant < expires_at <= instant + timedelta(days=7)):
        raise HTTPException(422, 'Schedule exception needs a future expiry within seven days')
    data = dict(command_id=uuid4(), device_id=device.id, child_id=device.child_id,
        sequence=sequence, issued_at=instant, expires_at=instant + timedelta(minutes=5), action=action)
    if action == 'schedule_exception':
        data['expires_at'] = expires_at
    if action == 'add_15m':
        data['period_id'], _ = core.quota_period(device.child_id, policy.timezone, db)
    if action == 'wipe_local_data':
        data['deletion_id'] = uuid4()
    command = adapter.validate_python(data)
    db.add(m.PendingCommand(id=str(command.command_id), device_id=device.id,
        sequence=sequence, document=command.model_dump_json()))
    db.flush()
    if action == 'add_15m':
        db.add(m.QuotaGrant(command_id=str(command.command_id), child_id=device.child_id,
                            period_id=str(command.period_id), seconds=900))
        core.audit(db, account, db.get(m.Child, device.child_id), ip, 'override_granted',
                   after=AuditSnapshot(child_id=device.child_id, grant_seconds=900))
    elif action == 'schedule_exception':
        core.audit(db, account, db.get(m.Child, device.child_id), ip, 'override_granted',
                   after=AuditSnapshot(device_id=device.id, schedule_expires_at=expires_at))
    else:
        core.audit(db, account, db.get(m.Child, device.child_id), ip, 'command_issued',
                   after=AuditSnapshot(device_id=device.id, command_action=action))
    return command


def _revoke_grant(db, command_id):
    db.query(m.QuotaGrant).filter_by(command_id=str(command_id)).delete(synchronize_session=False)


def expire_overdue_grants(db, child_id, period_id):
    """Expire any overdue pending add_15m commands for a child/period across devices."""
    now = core.stamp()
    rows = (
        db.query(m.PendingCommand)
        .join(m.QuotaGrant, m.QuotaGrant.command_id == m.PendingCommand.id)
        .filter(
            m.QuotaGrant.child_id == child_id,
            m.QuotaGrant.period_id == period_id,
            m.PendingCommand.status == 'pending',
        )
        .all()
    )
    for row in rows:
        command = adapter.validate_json(row.document)
        if command.expires_at <= now:
            row.status = 'expired'
            _revoke_grant(db, row.id)


def pending(db, device):
    result = []
    for row in db.query(m.PendingCommand).filter_by(device_id=device.id, status='pending').order_by(
            m.PendingCommand.sequence).limit(100):
        command = adapter.validate_json(row.document)
        if command.expires_at <= core.stamp():
            row.status = 'expired'
            _revoke_grant(db, row.id)
        else:
            result.append(command)
    return tuple(result)


def acknowledge(db, device, acknowledgement):
    ack = CommandAcknowledgement.model_validate(acknowledgement)
    row = db.query(m.PendingCommand).filter_by(id=str(ack.command_id), device_id=device.id,
                                             sequence=ack.sequence).first()
    if row is None or str(ack.device_id) != device.id:
        raise HTTPException(403, 'Command acknowledgement binding mismatch')
    if row.acknowledgement and row.acknowledgement != ack.model_dump_json():
        raise HTTPException(409, 'Conflicting command acknowledgement')
    row.status, row.acknowledgement = ack.status, ack.model_dump_json()
    if ack.status in {'failed', 'expired'}:
        _revoke_grant(db, row.id)
    elif ack.status == 'applied':
        command = adapter.validate_json(row.document)
        if command.action == 'add_15m' and db.get(m.QuotaGrant, row.id) is None:
            db.add(m.QuotaGrant(
                command_id=row.id,
                child_id=device.child_id,
                period_id=str(command.period_id),
                seconds=command.added_seconds,
            ))
