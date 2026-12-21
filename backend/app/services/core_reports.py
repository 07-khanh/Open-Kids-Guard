"""Owned v1 aggregates over deduplicated completed F3 intervals.

Overall usage comes only from cumulative device counters. DNS query counts are
never duration; blocked events are counted independently. Report timezone is the
household timezone, not a caller-controlled query parameter.
"""
from bisect import bisect_right
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from uuid import uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, or_
from agent.domain_filter import DomainTable, suffixes
from shared.contracts.policy import SignedPolicyEnvelope
from .. import core_models as m
from . import core


def _today_quota_summary(db, child, zone, today, today_used_seconds):
    """Read-only summary of today's effective shared quota (base + active grants)."""
    active_devices = db.query(m.Device.id).filter_by(child_id=child.id, revoked=0).all()
    best_key = None
    best_policy = None
    for (dev_id,) in active_devices:
        rec = core.latest_policy(db, dev_id)
        if rec is None:
            continue
        pol = SignedPolicyEnvelope.model_validate_json(rec.envelope).policy
        key = (pol.issued_at, pol.policy_version, str(pol.device_id))
        if best_key is None or key > best_key:
            best_key = key
            best_policy = pol
    if best_policy is None:
        return None
    base_limit = (
        best_policy.daily_quotas.weekend_seconds
        if today.weekday() >= 5
        else best_policy.daily_quotas.weekday_seconds
    )
    period = str(uuid5(NAMESPACE_URL, f'mmt-quota:{child.id}:{today.isoformat()}'))
    grants = (
        db.query(func.coalesce(func.sum(m.QuotaGrant.seconds), 0))
        .outerjoin(m.PendingCommand, m.PendingCommand.id == m.QuotaGrant.command_id)
        .filter(
            m.QuotaGrant.child_id == child.id,
            m.QuotaGrant.period_id == period,
            or_(m.PendingCommand.id.is_(None), m.PendingCommand.status.notin_(('failed', 'expired'))),
        )
        .scalar()
    )
    effective = base_limit + int(grants or 0)
    used = int(today_used_seconds or 0)
    return dict(
        day=today.isoformat(),
        base_limit_seconds=base_limit,
        grant_seconds=int(grants or 0),
        effective_limit_seconds=effective,
        used_seconds=used,
        remaining_seconds=max(0, effective - used),
        policy_version=best_policy.policy_version,
        weekly_schedule=best_policy.weekly_schedule,
    )


def report(db, child, start, days):
    if not 1 <= days <= 90:
        raise HTTPException(422, 'Report range must be 1–90 days')
    owner = db.get(m.Account, child.parent_id)
    zone = ZoneInfo(db.get(m.Household, owner.household_id).timezone)
    today = core.stamp().astimezone(zone).date()
    start = start or today - timedelta(days=days-1)
    if start > today or start < today - timedelta(days=89) or start + timedelta(days=days-1) > today:
        raise HTTPException(422, 'Report range must be within the last ninety household days')
    dates = [start + timedelta(days=i) for i in range(days)]
    boundaries = [datetime.combine(day, time.min, zone).astimezone(timezone.utc).timestamp()
                  for day in dates + [dates[-1] + timedelta(days=1)]]
    daily = {day: dict(day=day.isoformat(), overall_seconds=0, attributed_seconds=0,
                      app_seconds=0, domain_seconds=0, blocked_apps=0, blocked_domains=0) for day in dates}
    # Recover date from deterministic period IDs without mutating quota/reset state.
    periods = {str(uuid5(NAMESPACE_URL, f'mmt-quota:{child.id}:{day.isoformat()}')): day for day in dates}
    for row in db.query(m.HeartbeatUsage).join(m.Device, m.Device.id == m.HeartbeatUsage.device_id).filter(
            m.Device.child_id == child.id, m.HeartbeatUsage.period_id.in_(periods)):
        daily[periods[row.period_id]]['overall_seconds'] += row.used_seconds
    apps, domains, categories = Counter(), Counter(), Counter()
    table, policy_cache = DomainTable(), {}
    attributions = dict(db.query(m.DomainAttribution.delivery_id, m.DomainAttribution.category).join(
        m.Activity, m.Activity.delivery_id == m.DomainAttribution.delivery_id).filter(
            m.Activity.child_id == child.id, m.Activity.ts >= boundaries[0],
            m.Activity.ts-m.Activity.duration_sec < boundaries[-1]).all())
    # End-stamped intervals may overlap the requested range even if they finish
    # after it; only their overlap is charged. Zero-duration points are half-open.
    for row in db.query(m.Activity).filter(m.Activity.child_id == child.id,
            m.Activity.ts >= boundaries[0], m.Activity.ts-m.Activity.duration_sec < boundaries[-1]):
        if row.type in {'blocked_app', 'blocked_domain'}:
            i = bisect_right(boundaries, row.ts)-1
            if 0 <= i < len(dates):
                daily[dates[i]]['blocked_apps' if row.type == 'blocked_app' else 'blocked_domains'] += 1
        if row.type not in {'app_stop', 'domain_query'} or not row.duration_sec:
            continue
        first = max(0, bisect_right(boundaries, row.ts-row.duration_sec)-1)
        stop = min(len(dates), bisect_right(boundaries, row.ts))
        for i in range(first, stop):
            day = dates[i]
            seconds = max(0, min(row.ts, boundaries[i+1]) - max(row.ts-row.duration_sec, boundaries[i]))
            if not seconds:
                continue
            seconds = round(seconds, 6)
            daily[day]['attributed_seconds'] += seconds
            daily[day]['app_seconds' if row.type == 'app_stop' else 'domain_seconds'] += seconds
            if row.type == 'app_stop':
                apps[row.subject] += seconds
            else:
                domains[row.subject] += seconds
                if row.policy_id not in policy_cache:
                    record = db.get(m.PolicyRecord, row.policy_id)
                    policy_cache[row.policy_id] = SignedPolicyEnvelope.model_validate_json(record.envelope).policy
                rules = {r.domain: r for r in policy_cache[row.policy_id].domain_rules}
                rule = next((rules[s] for s in suffixes(row.subject) if s in rules), None)
                categories[attributions.get(row.delivery_id) or (rule.category if rule else table.category(row.subject)).value] += seconds
    weekly = {}
    for day, value in daily.items():
        week = (day - timedelta(days=day.weekday())).isoformat()
        aggregate = weekly.setdefault(week, dict(week_start=week, **{key: 0 for key in value if key != 'day'}))
        for key, count in value.items():
            if key != 'day':
                aggregate[key] += count
    def ranked(values):
        return [{'subject': subject, 'duration_sec': seconds}
                for subject, seconds in sorted(values.items(), key=lambda item: (-item[1], item[0]))[:10]]
    today_period = str(uuid5(NAMESPACE_URL, f'mmt-quota:{child.id}:{today.isoformat()}'))
    today_used = db.query(func.coalesce(func.sum(m.HeartbeatUsage.used_seconds), 0)).join(
        m.Device, m.Device.id == m.HeartbeatUsage.device_id).filter(
        m.Device.child_id == child.id, m.HeartbeatUsage.period_id == today_period).scalar()
    today_quota = _today_quota_summary(db, child, zone, today, today_used)
    return dict(child_id=child.id, timezone=zone.key, start=start.isoformat(), days=days,
                daily=list(daily.values()), weekly=list(weekly.values()), top_apps=ranked(apps),
                top_domains=ranked(domains), category_seconds=dict(sorted(categories.items())),
                blocked_attempts=sum(v['blocked_apps']+v['blocked_domains'] for v in daily.values()),
                today_quota=today_quota)
