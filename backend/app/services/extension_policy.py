"""Device-scoped effective navigation policy snapshots for the browser extension.

Reuses agent.domain_filter (PERMANENT_SAFE, DomainTable, doh.txt, DomainFilter
precedence) so browser-extension navigation blocking matches DNS enforcement
with zero rule drift or third-party classification.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
from zoneinfo import ZoneInfo

from agent.domain_filter import DATA, DomainFilter, DomainTable, PERMANENT_SAFE, hostname, suffixes
from shared.contracts.policy import DomainCategory, RuleAction, SignedPolicyEnvelope
from .. import core_models as m
from . import core as service

_TABLE = None
_DOH = None

ACTION_REASONS = {
    'block': 'Bị chặn theo nhóm tuổi/quy tắc',
    'ask': 'Cần phụ huynh cho phép',
    'expired': 'Đã hết thời gian cho nhóm/trang này hôm nay',
    'allow': 'Được phép',
}


def _domain_table() -> DomainTable:
    global _TABLE
    if _TABLE is None:
        _TABLE = DomainTable()
    return _TABLE


def _doh_domains() -> frozenset[str]:
    global _DOH
    if _DOH is None:
        with (DATA / 'doh.txt').open(encoding='utf-8') as source:
            _DOH = frozenset(line.strip() for line in source if line.strip() and not line.startswith('#'))
    return _DOH


def _normalize_server_host(server_host: str | None) -> str | None:
    if not server_host:
        return None
    raw = server_host.strip().rstrip('.').lower()
    if not raw:
        return None
    try:
        return hostname(raw)
    except ValueError:
        # IP literals (e.g. 192.168.1.10) are preserved so the extension can
        # exclude the trusted LAN dashboard origin without treating IPs as DNS names.
        return raw


def _daily_usage_lookup(db, child_id: str, policy, table: DomainTable):
    """Compute current household-day domain and category usage from deduplicated F3 rows."""
    zone = ZoneInfo(policy.timezone)
    today = service.stamp().astimezone(zone).date()
    day_start = datetime.combine(today, time.min, zone).astimezone(timezone.utc).timestamp()
    day_end = datetime.combine(today + timedelta(days=1), time.min, zone).astimezone(timezone.utc).timestamp()

    rows = db.query(m.Activity).filter(
        m.Activity.child_id == child_id,
        m.Activity.type == 'domain_query',
        m.Activity.duration_sec > 0,
        m.Activity.ts >= day_start,
        m.Activity.ts - m.Activity.duration_sec < day_end,
    ).all()
    if not rows:
        return lambda category, domain: 0.0

    delivery_ids = [row.delivery_id for row in rows]
    attributions = dict(db.query(m.DomainAttribution.delivery_id, m.DomainAttribution.category).filter(
        m.DomainAttribution.delivery_id.in_(delivery_ids)
    ).all())
    rules = {rule.domain: rule for rule in policy.domain_rules}
    domain_seconds: dict[str, float] = defaultdict(float)
    category_seconds: dict[str, float] = defaultdict(float)

    for row in rows:
        overlap = max(0.0, min(row.ts, day_end) - max(row.ts - row.duration_sec, day_start))
        if not overlap:
            continue
        domain_seconds[row.subject] += overlap
        rule = next((rules[s] for s in suffixes(row.subject) if s in rules), None)
        category_name = attributions.get(row.delivery_id) or (
            rule.category.value if rule else table.category(row.subject).value
        )
        category_seconds[category_name] += overlap

    def used_seconds(category: DomainCategory, domain: str | None) -> float:
        if domain is not None:
            return domain_seconds.get(domain, 0.0)
        return category_seconds.get(category.value, 0.0)

    return used_seconds


def _effective_action(rule, used: float) -> str:
    if rule.action == RuleAction.BLOCK:
        return 'block'
    if rule.action == RuleAction.ASK:
        return 'ask'
    if rule.daily_limit_seconds is not None and used >= rule.daily_limit_seconds:
        return 'expired'
    return 'allow'


def build_extension_policy(db, device, *, server_host: str | None = None, used_seconds_fn=None) -> dict:
    """Return a canonical, device-scoped navigation policy snapshot for the extension."""
    table = _domain_table()
    normalized_server = _normalize_server_host(server_host)
    record = service.latest_policy(db, device.id)
    if record is None:
        payload = {
            'device_id': str(device.id),
            'policy_id': None,
            'policy_version': None,
            'expires_at': None,
            'server_host': normalized_server,
            'exempt_domains': sorted(PERMANENT_SAFE),
            'doh_domains': sorted(_doh_domains()),
            'domain_rules': [],
            'category_entries': [],
            'unclassified_action': 'allow',
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        payload['policy_hash'] = hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:16]
        return payload

    policy = SignedPolicyEnvelope.model_validate_json(record.envelope).policy
    used_seconds = used_seconds_fn or _daily_usage_lookup(db, device.child_id, policy, table)
    domain_filter = DomainFilter(
        policy,
        school_portals=policy.nt6_allowlist.school_portals,
        used_seconds=used_seconds,
        table=table,
    )

    domain_rules = []
    for rule in sorted(policy.domain_rules, key=lambda item: item.domain):
        used = used_seconds(rule.category, rule.domain) if rule.daily_limit_seconds is not None else 0.0
        action = _effective_action(rule, used)
        domain_rules.append({
            'domain': rule.domain,
            'action': action,
            'category': rule.category.value,
            'include_subdomains': bool(rule.include_subdomains),
            'reason': ACTION_REASONS[action],
            'author': 'Phụ huynh',
        })

    category_actions: dict[DomainCategory, str] = {}
    for category, cat_rule in domain_filter.categories.items():
        used = used_seconds(category, None) if cat_rule.daily_limit_seconds is not None else 0.0
        category_actions[category] = _effective_action(cat_rule, used)

    # Emit every category entry whose effective action differs from unclassified_action,
    # plus any more-specific entry whose ancestor in the directory has a different action
    # so JS evaluation and MV3 DNR priority tiers match DomainFilter.decision() exactly
    # (including allowlist mode where UNCLASSIFIED is block/ask and EDUCATION is allow).
    unclassified_action = category_actions[DomainCategory.UNCLASSIFIED]
    category_entries = []
    for domain_name in sorted(table.categories):
        category = table.categories[domain_name]
        action = category_actions[category]
        include = action != unclassified_action
        if not include:
            ancestors = list(suffixes(domain_name))[1:]
            include = any(
                ancestor in table.categories and category_actions[table.categories[ancestor]] != action
                for ancestor in ancestors
            )
        if include:
            category_entries.append({
                'domain': domain_name,
                'action': action,
                'category': category.value,
                'reason': ACTION_REASONS[action],
                'author': 'Phụ huynh',
            })

    payload = {
        'device_id': str(device.id),
        'policy_id': str(policy.policy_id),
        'policy_version': policy.policy_version,
        'expires_at': policy.expires_at.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'server_host': normalized_server,
        'exempt_domains': sorted(domain_filter.safe),
        'doh_domains': sorted(domain_filter.doh),
        'domain_rules': domain_rules,
        'category_entries': category_entries,
        'unclassified_action': category_actions[DomainCategory.UNCLASSIFIED],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    payload['policy_hash'] = hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:16]
    return payload
