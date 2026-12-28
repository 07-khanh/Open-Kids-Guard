"""Atomic erasure and payload-free quarantine. Called inside BEGIN IMMEDIATE."""
import json
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func
from shared.contracts.commands import WipeLocalData
from shared.contracts.events import AuditSnapshot
from .. import core_models as m
from . import core, core_auth as auth


def delete_child(db, child, *, account=None, ip='127.0.0.1'):
    deletion_id = str(uuid4())
    parent_id = child.parent_id
    actor_account = account if account is not None else db.get(m.Account, parent_id)
    devices = db.query(m.Device).filter_by(child_id=child.id).all()
    device_ids = [d.id for d in devices]
    request_ids = [r.id for r in db.query(m.ChildRequest).filter_by(child_id=child.id)]
    account_ids = [a.id for a in db.query(m.Account).filter_by(child_id=child.id)]
    pending_count = 0
    for device in devices:
        sequence = db.query(func.coalesce(func.max(m.PendingCommand.sequence), 0)).filter_by(
            device_id=device.id).scalar() + 1
        instant = core.stamp()
        command = WipeLocalData(command_id=uuid4(), device_id=device.id, child_id=child.id,
            sequence=sequence, issued_at=instant, expires_at=instant + timedelta(days=36500),
            action='wipe_local_data', deletion_id=deletion_id)
        # Existing bearer secrets become wipe-only capabilities. Even expired
        # secrets can retrieve this one wipe; they can never refresh or upload.
        # Bound delivery_digests to the most recent access + refresh tokens so
        # long-lived devices with thousands of historical rotations stay compact
        # while active, revoked, and ambiguous-rotation clients remain authorized.
        recent_refresh = [
            t.digest for t in db.query(m.DeviceToken)
            .filter_by(device_id=device.id, kind='refresh')
            .order_by(m.DeviceToken.expires.desc())
            .limit(4)
        ]
        recent_access = [
            t.digest for t in db.query(m.DeviceToken)
            .filter_by(device_id=device.id, kind='access')
            .order_by(m.DeviceToken.expires.desc())
            .limit(2)
        ]
        digests = list(dict.fromkeys(recent_refresh + recent_access))
        prior_receipts = []
        for previous in db.query(m.PendingCommand).filter_by(device_id=device.id).filter(
                m.PendingCommand.wipe_digest.is_not(None)):
            document = json.loads(previous.document)
            # Carry forward ONLY in-flight (pending) wipe tickets so an agent mid-wipe
            # can still deliver its receipt; never pre-complete a new profile-deletion
            # wipe from an earlier historical applied manual wipe command.
            if document['action'] == 'wipe_local_data' and previous.status == 'pending':
                prior_receipts.append({'digest': previous.wipe_digest, 'command_id': previous.id,
                                       'sequence': previous.sequence})
        db.add(m.DeletionWipe(device_id=device.id, parent_id=child.parent_id,
            deletion_id=deletion_id, created_at=auth.now(), command=command.model_dump_json(),
            delivery_digests=json.dumps(digests), prior_receipts=json.dumps(prior_receipts),
            acknowledgement=None, completed_at=None))
        pending_count += 1
    db.flush()
    # Explicit dependency order keeps foreign keys enabled throughout erasure.
    event_ids = db.query(m.Activity.delivery_id).filter_by(child_id=child.id)
    db.query(m.DomainAttribution).filter(m.DomainAttribution.delivery_id.in_(event_ids)).delete(synchronize_session=False)
    db.query(m.ActivityMetadata).filter(m.ActivityMetadata.delivery_id.in_(event_ids)).delete(synchronize_session=False)
    for model in (m.Activity, m.SecurityRecord, m.AuditRecord, m.QuotaGrant, m.QuotaPeriodState):
        db.query(model).filter_by(child_id=child.id).delete(synchronize_session=False)
    db.query(m.RequestContext).filter(m.RequestContext.request_id.in_(request_ids)).delete(synchronize_session=False)
    db.query(m.RequestState).filter(m.RequestState.request_id.in_(request_ids)).delete(synchronize_session=False)
    db.query(m.ChildRequest).filter_by(child_id=child.id).delete(synchronize_session=False)
    db.query(m.Pairing).filter_by(child_id=child.id).delete(synchronize_session=False)
    db.query(m.Session).filter((m.Session.account_id.in_(account_ids)) |
        (m.Session.device_id.in_(device_ids))).delete(synchronize_session=False)
    db.query(m.Account).filter_by(child_id=child.id).delete(synchronize_session=False)
    for model in (m.ExtensionCredential, m.ChildPIN, m.DeviceToken, m.CollectionHealth,
                  m.DeviceAppInventory, m.HeartbeatUsage, m.PendingCommand, m.PolicyRecord):
        db.query(model).filter(model.device_id.in_(device_ids)).delete(synchronize_session=False)
    db.query(m.Device).filter_by(child_id=child.id).delete(synchronize_session=False)
    db.delete(child)
    db.flush()
    # Record a minimal parent-scoped deletion audit entry (child_id=None, zero
    # child name, activity, or device PII retained; auto-expires in 90 days).
    if actor_account is not None:
        core.audit(
            db, actor_account, None, ip or '127.0.0.1', 'data_deleted',
            before=AuditSnapshot(enabled=True),
            after=AuditSnapshot(enabled=False),
            parent_id=parent_id,
        )
        db.flush()
    from . import browser_timing, commands
    browser_timing.forget(device_ids)
    for device_id in device_ids:
        commands.defer_notify(db, device_id)
    return {'deletion_id': deletion_id, 'pending_wipes': pending_count}


def authorize_wipe(db, device_id, authorization, *, receipt=None):
    scheme, _, token = (authorization or '').partition(' ')
    row = db.get(m.DeletionWipe, str(device_id))
    import secrets
    permitted = row is not None and scheme.lower() == 'bearer' and bool(token)
    ordinary = permitted and any(secrets.compare_digest(auth.digest(token), value)
                                 for value in json.loads(row.delivery_digests))
    # A wipe may already be in flight when deletion removes its ordinary queue
    # row. Preserve only its exact receipt binding, not the previous child data.
    prior = permitted and receipt is not None and any(
        secrets.compare_digest(auth.digest(token), item['digest']) and
        item['command_id'] == str(receipt.command_id) and item['sequence'] == receipt.sequence
        for item in json.loads(row.prior_receipts))
    if not (ordinary or prior):
        raise HTTPException(401, 'Wipe-only delivery capability required')
    return row


def acknowledge(db, row, ack):
    command = json.loads(row.command)
    binding = (str(ack.command_id), ack.sequence)
    bindings = [(command['command_id'], command['sequence'])] + [
        (item['command_id'], item['sequence']) for item in json.loads(row.prior_receipts)]
    if str(ack.device_id) != row.device_id or binding not in bindings:
        raise HTTPException(403, 'Wipe receipt binding mismatch')
    if row.acknowledgement and row.acknowledgement != ack.model_dump_json():
        raise HTTPException(409, 'Conflicting wipe receipt')
    # Non-applied receipts leave delivery pending and retryable.
    if ack.status == 'applied':
        row.acknowledgement = ack.model_dump_json()
        row.completed_at = auth.now()
