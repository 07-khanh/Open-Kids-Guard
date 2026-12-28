"""Hourly, retryable retention; no database reset and no arbitrary file deletion."""
import asyncio
import logging
from datetime import datetime, timezone
from sqlalchemy import text
from .. import database, core_models as m, models as legacy
from . import core_auth as auth

DAY = 86400
INTERVAL_SECONDS = 3600


def cleanup(db, instant=None):
    instant = auth.now() if instant is None else instant
    cutoff = instant - 90 * DAY
    old_events = db.query(m.Activity.delivery_id).filter(m.Activity.ts < cutoff)
    db.query(m.DomainAttribution).filter(m.DomainAttribution.delivery_id.in_(old_events)).delete(synchronize_session=False)
    db.query(m.ActivityMetadata).filter(m.ActivityMetadata.delivery_id.in_(old_events)).delete(synchronize_session=False)
    counts = {}
    for model in (m.Activity, m.SecurityRecord, m.AuditRecord):
        boundary = instant - 30 * DAY if model is m.SecurityRecord else cutoff
        counts[model.__tablename__] = db.query(model).filter(model.ts < boundary).delete(synchronize_session=False)
    # Requests, including still-pending requests, expire after 90 days. Undated
    # pre-contract rows have no defensible retention basis and expire now.
    old_requests = db.query(m.ChildRequest.id).outerjoin(m.RequestState).filter(
        (m.RequestState.created_at < cutoff) | (m.RequestState.created_at.is_(None)))
    ids = [row[0] for row in old_requests]
    db.query(m.RequestContext).filter(m.RequestContext.request_id.in_(ids)).delete(synchronize_session=False)
    db.query(m.RequestState).filter(m.RequestState.request_id.in_(ids)).delete(synchronize_session=False)
    counts['requests'] = db.query(m.ChildRequest).filter(m.ChildRequest.id.in_(ids)).delete(synchronize_session=False)
    for model, field in ((legacy.MinimalTelemetryLog, legacy.MinimalTelemetryLog.timestamp),
                         (legacy.AlertLog, legacy.AlertLog.timestamp),
                         (legacy.ChildRequest, legacy.ChildRequest.created_at)):
        counts[model.__tablename__] = db.query(model).filter(
            field < datetime.fromtimestamp(cutoff, timezone.utc).replace(tzinfo=None)).delete(synchronize_session=False)
    # Pending wipe delivery never expires. Completed minimal receipts last 90d.
    counts['wipe_receipts'] = db.query(m.DeletionWipe).filter(
        m.DeletionWipe.completed_at < cutoff).delete(synchronize_session=False)
    db.query(m.Session).filter(m.Session.expires < instant).delete(synchronize_session=False)
    db.query(m.ExtensionCredential).filter(m.ExtensionCredential.expires < instant).delete(synchronize_session=False)
    db.query(m.LoginRate).filter(m.LoginRate.window < instant - DAY).delete(synchronize_session=False)
    # Prune expired short-lived access tokens immediately and long-expired refresh
    # tokens (>90d past expiry), keeping active tokens and unexpired used refresh
    # tokens intact for refresh-reuse detection and offline deletion wipe delivery.
    pruned_access = db.query(m.DeviceToken).filter(
        m.DeviceToken.kind == 'access',
        m.DeviceToken.expires < instant,
    ).delete(synchronize_session=False)
    pruned_refresh = db.query(m.DeviceToken).filter(
        m.DeviceToken.kind == 'refresh',
        m.DeviceToken.expires < cutoff,
    ).delete(synchronize_session=False)
    counts['v1_device_tokens'] = pruned_access + pruned_refresh
    return counts


def run_once():
    with database.SessionLocal() as db:
        # Preserve connection foreign-key configuration. Legacy installations
        # can contain historical dangling rows; explicit dependency ordering
        # also works on the foreign-key-enforcing v1 connections.
        db.execute(text('PRAGMA secure_delete=ON'))
        db.execute(text('BEGIN IMMEDIATE'))
        try:
            counts = cleanup(db)
            db.commit()
            return counts
        except Exception:
            db.rollback()
            raise


async def worker():
    while True:
        task = asyncio.ensure_future(asyncio.to_thread(run_once))
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            try:
                await task
            except Exception:
                logging.exception('Retention cleanup failed during shutdown')
            raise
        except Exception:
            logging.exception('Retention cleanup failed; retry in one hour')
        await asyncio.sleep(INTERVAL_SECONDS)
