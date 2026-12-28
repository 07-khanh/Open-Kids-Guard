"""Owned v1 aggregates over deduplicated completed F3 intervals.

Overall usage comes only from cumulative device counters. DNS query counts are
never duration; blocked events are counted independently. Report timezone is the
household timezone, not a caller-controlled query parameter.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
import json
from uuid import uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, or_
from agent.domain_filter import DomainTable, suffixes
from shared.contracts.policy import SignedPolicyEnvelope
from .. import core_models as m
from . import core, core_auth as auth

DNS_BLOCK_DEDUP_WINDOW_SECONDS = 30.0

# Mirror backend/app/assets/v1-reports.js SYSTEM_OR_INTERNAL_APPS so Top-10 user
# apps are never evicted by Windows shell/background executables prior to UI display.
_SYSTEM_OR_INTERNAL_APPS = frozenset({
    'ogk-agent.exe',
    'ogk-server.exe',
    'mmt-agent.exe',
    'explorer.exe',
    'searchhost.exe',
    'shellexperiencehost.exe',
    'startmenuexperiencehost.exe',
    'applicationframehost.exe',
    'lockapp.exe',
    'logonui.exe',
    'systemsettings.exe',
    'textinputhost.exe',
    'taskmgr.exe',
    'dwm.exe',
    'sihost.exe',
    'runtimebroker.exe',
    'backgroundtaskhost.exe',
    'tabtip.exe',
    'tabtip32.exe',
    'iediagcmd.exe',
    'qemu-ga.exe',
    'vdagent.exe',
    'vdservice.exe',
    'spice-webdavd.exe',
    'blnsvr.exe',
})


def _is_system_or_internal_app(subject: str | None) -> bool:
    raw = str(subject or '').strip().lower()
    if not raw:
        return False
    return raw in _SYSTEM_OR_INTERNAL_APPS or raw.endswith('desktopextension.exe')


def _today_quota_summary(db, child, zone, today, today_period, today_used_seconds,
                         today_has_telemetry=False, best_policy=None):
    """Read-only summary of today's effective shared quota (base + active grants)."""
    if best_policy is None:
        best_policy = core.active_child_policy(db, child.id)
    if best_policy is None:
        return None
    base_limit = (
        best_policy.daily_quotas.weekend_seconds
        if today.weekday() >= 5
        else best_policy.daily_quotas.weekday_seconds
    )
    grants = (
        db.query(func.coalesce(func.sum(m.QuotaGrant.seconds), 0))
        .outerjoin(m.PendingCommand, m.PendingCommand.id == m.QuotaGrant.command_id)
        .filter(
            m.QuotaGrant.child_id == child.id,
            m.QuotaGrant.period_id == today_period,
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
        has_telemetry=bool(today_has_telemetry),
    )


def report(db, child, start, days, device_id=None):
    if not 1 <= days <= 90:
        raise HTTPException(422, 'Report range must be 1–90 days')
    device_filter = str(device_id) if device_id is not None else None
    if device_filter is not None:
        owned_device = db.query(m.Device).filter_by(id=device_filter, child_id=child.id).first()
        if owned_device is None:
            raise HTTPException(404, 'Device not found')
    owner = db.get(m.Account, child.parent_id)
    active_policy = core.active_child_policy(db, child.id)
    household = db.get(m.Household, owner.household_id)
    zone = ZoneInfo(household.timezone)
    wall_today = core.stamp().astimezone(zone).date()
    today_period, state_today = core.peek_quota_period(child.id, zone.key, db)
    # Honor frozen QuotaPeriodState across prospective +/-1d timezone transitions,
    # while still respecting wall_today if clock/state diverge beyond a single day.
    if abs((wall_today - state_today).days) <= 1:
        today = state_today
    else:
        today = wall_today
        today_period = str(uuid5(NAMESPACE_URL, f'mmt-quota:{child.id}:{today.isoformat()}'))
    start = start or today - timedelta(days=days-1)
    if start > today or start < today - timedelta(days=89) or start + timedelta(days=days-1) > today:
        raise HTTPException(422, 'Report range must be within the last ninety household days')
    dates = [start + timedelta(days=i) for i in range(days)]
    boundaries = [datetime.combine(day, time.min, zone).astimezone(timezone.utc).timestamp()
                  for day in dates + [dates[-1] + timedelta(days=1)]]
    daily = {day: dict(day=day.isoformat(), overall_seconds=0, attributed_seconds=0,
                      app_seconds=0, domain_seconds=0, blocked_apps=0, blocked_domains=0,
                      blocked_web_navigations=0, blocked_dns_requests=0, raw_blocked_dns_requests=0,
                      has_telemetry=False, has_browser_telemetry=False) for day in dates}
    # Recover date from deterministic period IDs without mutating quota/reset state.
    periods = {str(uuid5(NAMESPACE_URL, f'mmt-quota:{child.id}:{day.isoformat()}')): day for day in dates}
    usage_query = db.query(m.HeartbeatUsage).join(m.Device, m.Device.id == m.HeartbeatUsage.device_id).filter(
            m.Device.child_id == child.id, m.HeartbeatUsage.period_id.in_(periods))
    if device_filter is not None:
        usage_query = usage_query.filter(m.HeartbeatUsage.device_id == device_filter)
    for row in usage_query:
        daily[periods[row.period_id]]['overall_seconds'] += row.used_seconds
        daily[periods[row.period_id]]['has_telemetry'] = True
    apps, domains, categories = Counter(), Counter(), Counter()
    app_usage_observed = defaultdict(Counter)
    blocked_apps_counts, blocked_domains_counts, domain_queries_counts = Counter(), Counter(), Counter()
    blocked_apps_observed = defaultdict(Counter)
    blocked_navigations_counts, blocked_dns_counts = Counter(), Counter()
    from .extension_policy import _domain_table
    table, policy_cache = _domain_table(), {}
    enrolled_sha_names = {}  # sha256 -> (policy_version, process_name)
    inventory_sha_display = {}  # sha256 -> display_name (UX-07/UX-08 coordination)
    inv_q = db.query(m.DeviceAppInventory.document).join(
        m.Device, m.Device.id == m.DeviceAppInventory.device_id
    ).filter(m.Device.child_id == child.id, m.Device.revoked == 0)
    if device_filter is not None:
        inv_q = inv_q.filter(m.DeviceAppInventory.device_id == device_filter)
    for (doc,) in inv_q.all():
        try:
            for item in json.loads(doc):
                sha_val = str(item.get('sha256') or '').lower()
                disp = str(item.get('display_name') or '').strip()
                if len(sha_val) == 64 and disp and sha_val not in inventory_sha_display:
                    inventory_sha_display[sha_val] = disp
        except (TypeError, ValueError):
            continue
    if active_policy is not None:
        for rule in active_policy.app_rules:
            enrolled_sha_names[rule.sha256] = (active_policy.policy_version, rule.process_name)

    def _ensure_policy(policy_id):
        if policy_id not in policy_cache:
            record = db.get(m.PolicyRecord, policy_id)
            pol = SignedPolicyEnvelope.model_validate_json(record.envelope).policy
            policy_cache[policy_id] = pol
            for rule in pol.app_rules:
                prev = enrolled_sha_names.get(rule.sha256)
                if prev is None or pol.policy_version >= prev[0]:
                    enrolled_sha_names[rule.sha256] = (pol.policy_version, rule.process_name)
        return policy_cache[policy_id]

    attr_query = db.query(m.DomainAttribution.delivery_id, m.DomainAttribution.category).join(
        m.Activity, m.Activity.delivery_id == m.DomainAttribution.delivery_id).filter(
            m.Activity.child_id == child.id, m.Activity.ts >= boundaries[0],
            m.Activity.ts-m.Activity.duration_sec < boundaries[-1])
    if device_filter is not None:
        attr_query = attr_query.filter(m.Activity.device_id == device_filter)
    attributions = dict(attr_query.all())
    meta_query = db.query(
        m.ActivityMetadata.delivery_id, m.ActivityMetadata.source, m.ActivityMetadata.app_sha256
    ).join(
        m.Activity, m.Activity.delivery_id == m.ActivityMetadata.delivery_id
    ).filter(
        m.Activity.child_id == child.id, m.Activity.ts >= boundaries[0],
        m.Activity.ts-m.Activity.duration_sec < boundaries[-1]
    )
    if device_filter is not None:
        meta_query = meta_query.filter(m.Activity.device_id == device_filter)
    activity_metadata = {delivery_id: (source, app_sha256) for delivery_id, source, app_sha256 in meta_query.all()}
    # End-stamped intervals may overlap the requested range even if they finish
    # after it; only their overlap is charged. Zero-duration points are half-open.
    act_query = db.query(m.Activity).filter(m.Activity.child_id == child.id,
            m.Activity.ts >= boundaries[0], m.Activity.ts-m.Activity.duration_sec < boundaries[-1])
    if device_filter is not None:
        act_query = act_query.filter(m.Activity.device_id == device_filter)
    act_query = act_query.order_by(m.Activity.ts, m.Activity.delivery_id)
    blocked_nav_events = []
    blocked_dns_events = []
    latest_activity_ts = None
    for row in act_query:
        if latest_activity_ts is None or row.ts > latest_activity_ts:
            latest_activity_ts = row.ts
        end_idx = bisect_right(boundaries, row.ts) - 1
        if 0 <= end_idx < len(dates):
            daily[dates[end_idx]]['has_telemetry'] = True
        if row.type == 'blocked_app':
            i = end_idx
            if 0 <= i < len(dates):
                daily[dates[i]]['blocked_apps'] += 1
                meta = activity_metadata.get(row.delivery_id)
                app_sha = meta[1] if meta else None
                if app_sha:
                    _ensure_policy(row.policy_id)
                    app_key = ('sha256', app_sha)
                else:
                    app_key = ('name', row.subject)
                blocked_apps_counts[app_key] += 1
                blocked_apps_observed[app_key][row.subject] += 1
        elif row.type == 'blocked_domain':
            i = end_idx
            if 0 <= i < len(dates):
                meta = activity_metadata.get(row.delivery_id)
                source = meta[0] if meta else None
                if source == 'browser_navigation':
                    blocked_nav_events.append((i, row.device_id, row.subject, row.ts))
                else:
                    blocked_dns_events.append((i, row.device_id, row.subject, row.ts))
        if row.type == 'domain_query':
            i = end_idx
            if 0 <= i < len(dates):
                domain_queries_counts[row.subject] += 1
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
            daily[day]['has_telemetry'] = True
            daily[day]['attributed_seconds'] += seconds
            daily[day]['app_seconds' if row.type == 'app_stop' else 'domain_seconds'] += seconds
            if row.type == 'app_stop':
                meta = activity_metadata.get(row.delivery_id)
                app_sha = meta[1] if meta else None
                if app_sha:
                    _ensure_policy(row.policy_id)
                    app_key = ('sha256', app_sha)
                else:
                    app_key = ('name', row.subject)
                apps[app_key] += seconds
                app_usage_observed[app_key][row.subject] += seconds
            else:
                daily[day]['has_browser_telemetry'] = True
                domains[row.subject] += seconds
                pol = _ensure_policy(row.policy_id)
                rules = {r.domain: r for r in pol.domain_rules}
                rule = next((rules[s] for s in suffixes(row.subject) if s in rules), None)
                categories[attributions.get(row.delivery_id) or (rule.category if rule else table.category(row.subject)).value] += seconds

    # Aggregate website blocks with strict separation between browser & DNS layers:
    # 1. Primary parent-facing website block metrics (blocked_domains, blocked_domains_top,
    #    blocked_attempts) count ONLY confirmed browser-observed blocked navigations
    #    reported by the browser integration (source == 'browser_navigation').
    # 2. DNS-level blocks (source == 'dns_filter' or legacy unattributed blocked_domain)
    #    are preserved strictly in technical DNS fields (raw_blocked_dns_requests,
    #    30s-coalesced blocked_dns_requests, blocked_dns_top) and are NEVER inferred as
    #    confirmed browser navigations or added into primary website block totals.
    for i, _dev_id, subject, _ts_val in blocked_nav_events:
        day = dates[i]
        daily[day]['has_browser_telemetry'] = True
        daily[day]['blocked_web_navigations'] += 1
        daily[day]['blocked_domains'] += 1
        blocked_navigations_counts[subject] += 1
        blocked_domains_counts[subject] += 1

    last_dns_episode = {}
    for i, dev_id, subject, ts_val in blocked_dns_events:
        day = dates[i]
        daily[day]['raw_blocked_dns_requests'] += 1
        key = (dev_id, subject)
        prev_ts = last_dns_episode.get(key)
        if prev_ts is not None and (ts_val - prev_ts) < DNS_BLOCK_DEDUP_WINDOW_SECONDS:
            continue
        last_dns_episode[key] = ts_val
        daily[day]['blocked_dns_requests'] += 1
        blocked_dns_counts[subject] += 1

    now_ts = auth.now()
    ext_q = db.query(m.ExtensionCredential.last_pulse).join(
        m.Device, m.Device.id == m.ExtensionCredential.device_id
    ).filter(
        m.Device.child_id == child.id,
        m.Device.revoked == 0,
        m.ExtensionCredential.expires > now_ts,
        m.ExtensionCredential.last_pulse.is_not(None),
        m.ExtensionCredential.last_pulse >= boundaries[0],
        m.ExtensionCredential.last_pulse < boundaries[-1],
    )
    if device_filter is not None:
        ext_q = ext_q.filter(m.ExtensionCredential.device_id == device_filter)
    for (pulse_ts,) in ext_q.all():
        p_idx = bisect_right(boundaries, pulse_ts) - 1
        if 0 <= p_idx < len(dates):
            daily[dates[p_idx]]['has_browser_telemetry'] = True

    weekly = {}
    for day, value in daily.items():
        week = (day - timedelta(days=day.weekday())).isoformat()
        aggregate = weekly.setdefault(
            week,
            dict(
                week_start=week,
                overall_seconds=0, attributed_seconds=0, app_seconds=0,
                domain_seconds=0, blocked_apps=0, blocked_domains=0,
                blocked_web_navigations=0, blocked_dns_requests=0, raw_blocked_dns_requests=0,
                has_telemetry=False, has_browser_telemetry=False,
            ),
        )
        for key, count in value.items():
            if key == 'day':
                continue
            if key in {'has_telemetry', 'has_browser_telemetry'}:
                aggregate[key] = aggregate[key] or bool(count)
            else:
                aggregate[key] += count
    def ranked(values):
        return [{'subject': subject, 'duration_sec': seconds}
                for subject, seconds in sorted(values.items(), key=lambda item: (-item[1], item[0]))[:10]]
    def ranked_counts(values):
        return [{'subject': subject, 'count': count}
                for subject, count in sorted(values.items(), key=lambda item: (-item[1], item[0]))[:10]]

    def _app_entry(app_key, metric_name, metric_val, observed_map):
        kind, ident = app_key
        if kind != 'sha256':
            return {'subject': ident, metric_name: metric_val}
        obs = observed_map.get(app_key) or {}
        observed_sorted = sorted(obs.keys(), key=lambda s: (s.lower(), s))
        enrolled = enrolled_sha_names.get(ident)
        if enrolled is not None:
            canonical_subject = enrolled[1]
        elif obs:
            canonical_subject = sorted(obs.items(), key=lambda kv: (-kv[1], kv[0].lower(), kv[0]))[0][0]
        else:
            canonical_subject = ident[:12]
        entry = {
            'subject': canonical_subject,
            metric_name: metric_val,
            'sha256': ident,
            'observed_subjects': observed_sorted,
        }
        if ident in inventory_sha_display:
            entry['display_name'] = inventory_sha_display[ident]
        return entry

    def ranked_apps(values, metric_name, observed_map):
        entries = [_app_entry(app_key, metric_name, val, observed_map) for app_key, val in values.items()]
        entries.sort(key=lambda item: (-item[metric_name], item['subject'].lower(), item.get('sha256', '')))
        user_entries = [e for e in entries if not _is_system_or_internal_app(e['subject'])][:10]
        system_entries = [e for e in entries if _is_system_or_internal_app(e['subject'])][:10]
        combined = user_entries + system_entries
        combined.sort(key=lambda item: (-item[metric_name], item['subject'].lower(), item.get('sha256', '')))
        return combined
    today_usage_rows = db.query(m.HeartbeatUsage.used_seconds).join(
        m.Device, m.Device.id == m.HeartbeatUsage.device_id).filter(
        m.Device.child_id == child.id, m.HeartbeatUsage.period_id == today_period).all()
    today_used = sum(int(r[0] or 0) for r in today_usage_rows)
    today_has_telemetry = len(today_usage_rows) > 0
    today_quota = _today_quota_summary(
        db, child, zone, today, today_period, today_used, today_has_telemetry, best_policy=active_policy,
    )
    has_telemetry = any(v['has_telemetry'] for v in daily.values())
    blocked_web_navigations_total = sum(v['blocked_web_navigations'] for v in daily.values())
    has_browser_telemetry = any(v['has_browser_telemetry'] for v in daily.values())
    dev_seen_q = db.query(func.max(m.Device.last_seen)).filter(
        m.Device.child_id == child.id, m.Device.revoked == 0
    )
    if device_filter is not None:
        dev_seen_q = dev_seen_q.filter(m.Device.id == device_filter)
    max_last_seen = dev_seen_q.scalar()
    sync_candidates = [ts for ts in (max_last_seen, latest_activity_ts) if ts is not None]
    last_synced_at = max(sync_candidates) if sync_candidates else None
    return dict(child_id=child.id, device_id=device_filter, timezone=zone.key, start=start.isoformat(), days=days,
                has_telemetry=has_telemetry,
                has_browser_telemetry=has_browser_telemetry,
                last_synced_at=last_synced_at,
                daily=list(daily.values()), weekly=list(weekly.values()),
                top_apps=ranked_apps(apps, 'duration_sec', app_usage_observed),
                top_domains=ranked(domains), category_seconds=dict(sorted(categories.items())),
                blocked_attempts=sum(v['blocked_apps']+v['blocked_web_navigations'] for v in daily.values()),
                blocked_web_navigations_total=blocked_web_navigations_total,
                blocked_dns_requests_total=sum(v['blocked_dns_requests'] for v in daily.values()),
                raw_blocked_dns_requests_total=sum(v['raw_blocked_dns_requests'] for v in daily.values()),
                blocked_apps_top=ranked_apps(blocked_apps_counts, 'count', blocked_apps_observed),
                blocked_domains_top=ranked_counts(blocked_domains_counts),
                blocked_navigations_top=ranked_counts(blocked_navigations_counts),
                blocked_dns_top=ranked_counts(blocked_dns_counts),
                domain_queries_top=ranked_counts(domain_queries_counts),
                today_quota=today_quota)
