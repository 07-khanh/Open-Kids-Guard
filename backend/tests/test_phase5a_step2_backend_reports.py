"""Phase 5A Step 2 regression tests:
- P5-P1-03: DNS filtering vs Browser Extension policy parity (allowlist UNCLASSIFIED != allow,
  domain rule precedence over category rules, apex/subdomain overrides, NT6 exemptions).
- P5-P1-04: Context-accurate child request workflow (POST /api/v1/requests context preservation,
  expired site-limit & curfew schedule restrictions, legacy double-review guard, audit parity).
- P5-P1-07: Deterministic household timezone midnight split, DST 23h/25h transitions,
  and prospective westward timezone rollover behavior.
- P5-P2-07: Activity reporting accuracy (Top-10 user apps preserved alongside system apps,
  honest per-day & range-level has_browser_telemetry, Parent/Child parity, DNS isolation).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4, uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

import pytest

from agent.domain_filter import DomainFilter, DomainTable
from app import core_models as m
from app.services import core, core_auth as auth
from app.services.extension_policy import build_extension_policy
from shared.contracts.policy import DomainCategory, SignedPolicyEnvelope
from test_server_core import server, login, enroll, publish, bearer, policy_data
from test_v1_dashboards import batch, child_login


def _publish_at(client, ids, tokens, headers, fixed_now: datetime, *, version: int = 1,
                timezone_name: str = 'Asia/Ho_Chi_Minh', extra: dict | None = None) -> dict:
    payload = {
        **policy_data(ids, tokens, version=version),
        'timezone': timezone_name,
        'issued_at': fixed_now.isoformat(),
        'expires_at': (fixed_now + timedelta(days=7)).isoformat(),
    }
    if extra:
        payload.update(extra)
    res = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=payload, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------------------
# P5-P1-03: DNS filtering vs Browser Extension parity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('unclassified_action', ['block', 'ask'])
def test_p5_p1_03_extension_policy_matches_dns_filter_in_unclassified_allowlist_mode(server, unclassified_action):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)

    pol_payload = policy_data(ids, tokens, version=1)
    pol_payload['category_rules'] = [
        {'category': DomainCategory.EDUCATION.value, 'action': 'allow'},
        {'category': DomainCategory.ENTERTAINMENT.value, 'action': 'allow'},
        {'category': DomainCategory.SOCIAL.value, 'action': 'block'},
        {'category': DomainCategory.GAMES.value, 'action': 'block'},
        {'category': DomainCategory.AGE_INAPPROPRIATE.value, 'action': 'block'},
        {'category': DomainCategory.UNCLASSIFIED.value, 'action': unclassified_action},
    ]
    pol_payload['domain_rules'] = [
        # Explicit allow overrides blocked category.
        {'domain': 'facebook.com', 'category': 'social', 'action': 'allow'},
        # More-specific subdomain block overrides apex allow.
        {'domain': 'gaming.facebook.com', 'category': 'games', 'action': 'block'},
        # More-specific subdomain allow overrides apex block.
        {'domain': 'blocked-apex.example', 'category': 'unclassified', 'action': 'block'},
        {'domain': 'allowed.blocked-apex.example', 'category': 'education', 'action': 'allow'},
        # Attempting to block NT6 permanent safe or school portal must never block.
        {'domain': 'tongdai111.vn', 'category': 'unclassified', 'action': 'block'},
        {'domain': 'school.example', 'category': 'education', 'action': 'block'},
    ]
    res = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=pol_payload, headers=parent)
    assert res.status_code == 200, res.text
    envelope = SignedPolicyEnvelope.model_validate(res.json())

    with sessions() as db:
        device = db.get(m.Device, tokens['device_id'])
        snapshot = build_extension_policy(db, device, server_host='192.168.1.10')

    table = DomainTable()
    dns_filter = DomainFilter(
        envelope.policy,
        school_portals=envelope.policy.nt6_allowlist.school_portals,
        used_seconds=lambda _cat, _dom: 0.0,
        table=table,
    )

    # Pick real classified education domains from categories.csv.
    edu_domains = [d for d, cat in sorted(table.categories.items()) if cat == DomainCategory.EDUCATION][:5]
    assert edu_domains, 'Expected EDUCATION entries in categories.csv'
    cat_entry_map = {entry['domain']: entry['action'] for entry in snapshot['category_entries']}
    for edu_dom in edu_domains:
        assert cat_entry_map.get(edu_dom) == 'allow', (
            f'EDUCATION domain {edu_dom} must be emitted as allow when UNCLASSIFIED={unclassified_action}'
        )

    # Mirror policy_eval.js evaluation order against the emitted snapshot.
    def eval_snapshot(host: str) -> bool:
        from agent.domain_filter import matches, suffixes
        if any(matches(host, safe) for safe in snapshot['exempt_domains']):
            return False
        if any(matches(host, doh) for doh in snapshot['doh_domains']):
            return True
        dom_map = {r['domain']: r['action'] for r in snapshot['domain_rules']}
        for s in suffixes(host):
            if s in dom_map:
                return dom_map[s] != 'allow'
        for s in suffixes(host):
            if s in cat_entry_map:
                return cat_entry_map[s] != 'allow'
        return snapshot['unclassified_action'] != 'allow'

    test_hosts = [
        *edu_domains,
        f'sub.{edu_domains[0]}',
        'facebook.com',
        'www.facebook.com',
        'gaming.facebook.com',
        'blocked-apex.example',
        'allowed.blocked-apex.example',
        'tongdai111.vn',
        'moet.gov.vn',
        'bocongan.gov.vn',
        'school.example',
        'portal.school.example',
        'unlisted-random-site.example',
        'dns.google',
    ]
    for host in test_hosts:
        dns_blocked = dns_filter.decision(host).blocked
        ext_blocked = eval_snapshot(host)
        assert ext_blocked == dns_blocked, (
            f'Parity mismatch for {host} (UNCLASSIFIED={unclassified_action}): '
            f'DNS={dns_blocked}, Extension={ext_blocked}'
        )
    # Sanity checks on expected outcomes.
    assert eval_snapshot(edu_domains[0]) is False
    assert eval_snapshot(f'sub.{edu_domains[0]}') is False
    assert eval_snapshot('unlisted-random-site.example') is True
    assert eval_snapshot('tongdai111.vn') is False
    assert eval_snapshot('portal.school.example') is False
    assert eval_snapshot('facebook.com') is False
    assert eval_snapshot('gaming.facebook.com') is True
    assert eval_snapshot('blocked-apex.example') is True
    assert eval_snapshot('allowed.blocked-apex.example') is False


# ---------------------------------------------------------------------------
# P5-P1-04: Context-accurate child request workflow
# ---------------------------------------------------------------------------


def test_p5_p1_04_post_requests_preserves_structured_context_and_prevents_cross_type_actions(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)

    # POST /api/v1/requests must preserve structured target_type, domain, block_kind.
    created = client.post(
        '/api/v1/requests',
        headers=bearer(tokens),
        json={
            'reason': 'Con nghĩ trang này bị chặn nhầm',
            'target_type': 'domain',
            'domain': 'example.org',
            'block_kind': 'blocked',
        },
    )
    assert created.status_code == 201, created.text
    req_id = created.json()['id']

    base = f'/api/v1/children/{ids["child"]}'
    rows = {r['request_id']: r for r in client.get(f'{base}/requests').json()}
    row = rows[req_id]
    assert row['target_type'] == 'domain'
    assert row['domain'] == 'example.org'
    assert row['block_kind'] == 'blocked'
    assert row['request_kind'] == 'website'
    assert row['structured_target'] is True
    assert row['allowed_actions'] == ['allow_domain', 'deny', 'reply']

    # Cross-type app action on website request rejected (422).
    assert client.post(
        f'{base}/requests/{req_id}/review',
        headers=parent,
        json={'action': 'allow_app', 'process_name': 'putty.exe', 'sha256': 'a' * 64},
    ).status_code == 422

    # Valid approval applies domain allow rule and records consistent audit log.
    ok = client.post(f'{base}/requests/{req_id}/review', headers=parent, json={'action': 'allow_domain'})
    assert ok.status_code == 200, ok.text
    assert ok.json()['status'] == 'approved'
    audit_actions = [a['action'] for a in client.get(f'{base}/audit').json()]
    assert 'policy_changed' in audit_actions
    assert 'request_reviewed' in audit_actions


def test_p5_p1_04_expired_site_limit_and_curfew_schedule_requests_use_honest_actions(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    base = f'/api/v1/children/{ids["child"]}'

    child_hdr = child_login(client, tokens)
    # 1. Per-site/category daily limit (`expired`) must NOT map to add_15m or permanent allow_domain.
    expired_req = client.post(
        f'{base}/requests',
        headers=child_hdr,
        json={
            'reason': 'Bố mẹ cho con thêm thời gian dùng youtube.com',
            'target_type': 'domain',
            'domain': 'youtube.com',
            'block_kind': 'expired',
        },
    ).json()
    assert expired_req['request_kind'] == 'site_limit'
    assert expired_req['domain'] == 'youtube.com'
    assert expired_req['allowed_actions'] == ['deny', 'reply']

    # 2. Weekly schedule (`curfew`) must NOT map to manual-lock `unlock`.
    curfew_req = client.post(
        f'{base}/requests',
        headers=child_hdr,
        json={
            'reason': 'Con xin dùng thêm ngoài khung giờ để nộp bài',
            'target_type': 'domain',
            'domain': 'classroom.example',
            'block_kind': 'curfew',
        },
    ).json()
    assert curfew_req['request_kind'] == 'schedule'
    assert curfew_req['domain'] == 'classroom.example'
    assert curfew_req['allowed_actions'] == ['deny', 'reply']

    # 3. Overall daily quota (`daily`) maps to `time` (`add_15m`).
    daily_req = client.post(
        f'{base}/requests',
        headers=child_hdr,
        json={
            'reason': 'Con hết giờ hôm nay rồi ạ',
            'target_type': 'domain',
            'domain': 'school.example',
            'block_kind': 'daily',
        },
    ).json()
    assert daily_req['request_kind'] == 'time'
    assert daily_req['allowed_actions'] == ['add_15m', 'deny', 'reply']

    parent = login(client)
    pol_ver_before = client.get(f'/api/v1/devices/{tokens["device_id"]}/policy').json()['policy']['policy_version']

    # Site-limit request rejects add_15m, allow_domain, unlock, allow_app.
    for bad in (
        {'action': 'add_15m'},
        {'action': 'allow_domain', 'domain': 'youtube.com'},
        {'action': 'unlock'},
        {'action': 'allow_app', 'process_name': 'putty.exe', 'sha256': 'a' * 64},
    ):
        assert client.post(f'{base}/requests/{expired_req["request_id"]}/review', headers=parent, json=bad).status_code == 422

    # Curfew request rejects unlock, add_15m, allow_domain.
    for bad in (
        {'action': 'unlock'},
        {'action': 'add_15m'},
        {'action': 'allow_domain', 'domain': 'classroom.example'},
    ):
        assert client.post(f'{base}/requests/{curfew_req["request_id"]}/review', headers=parent, json=bad).status_code == 422

    # Honest reply on site_limit marks answered without mutating policy or issuing fake grants.
    replied = client.post(
        f'{base}/requests/{expired_req["request_id"]}/review',
        headers=parent,
        json={'action': 'reply', 'feedback': 'Bố mẹ sẽ tăng giới hạn YouTube thêm 10 phút trong mục Ứng dụng & Trang web.'},
    )
    assert replied.status_code == 200, replied.text
    assert replied.json()['status'] == 'answered'
    assert client.get(f'/api/v1/devices/{tokens["device_id"]}/policy').json()['policy']['policy_version'] == pol_ver_before

    # Honest deny on curfew marks denied cleanly.
    denied = client.post(
        f'{base}/requests/{curfew_req["request_id"]}/review',
        headers=parent,
        json={'action': 'deny', 'feedback': 'Đã đến giờ đi ngủ rồi con nhé.'},
    )
    assert denied.status_code == 200 and denied.json()['status'] == 'denied'

    # Overall daily quota request still approves add_15m cleanly.
    granted = client.post(f'{base}/requests/{daily_req["request_id"]}/review', headers=parent, json={'action': 'add_15m'})
    assert granted.status_code == 200 and granted.json()['status'] == 'approved'

    # 4. Legacy pre-RequestState row that already has feedback cannot be reviewed a second time (409).
    legacy_id = str(uuid4())
    with sessions.begin() as db:
        db.add(m.ChildRequest(id=legacy_id, child_id=ids['child'], reason='Xin thêm 15 phút', feedback='Đã trả lời trước đó'))
    assert client.post(f'{base}/requests/{legacy_id}/review', headers=parent, json={'action': 'add_15m'}).status_code == 409


# ---------------------------------------------------------------------------
# P5-P1-07: Deterministic timezone midnight & DST interval split
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    'utc_now',
    [
        datetime(2026, 6, 15, 1, 0, tzinfo=timezone.utc),   # UTC+7 = Jun 15, NY = Jun 14 (cross-date!)
        datetime(2026, 6, 15, 4, 30, tzinfo=timezone.utc),  # UTC+7 = Jun 15, NY = Jun 15 00:30 (just after NY midnight)
        datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc),  # Same date in both zones
        datetime(2026, 6, 15, 23, 30, tzinfo=timezone.utc), # UTC+7 = Jun 16, NY = Jun 15 (cross-date!)
    ],
)
def test_p5_p1_07_household_timezone_midnight_split_is_deterministic_at_any_hour(server, monkeypatch, utc_now):
    client, _sessions, ids = server
    zone = ZoneInfo('America/New_York')
    monkeypatch.setattr(core, 'stamp', lambda: utc_now)
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = _publish_at(client, ids, tokens, parent, utc_now, timezone_name=zone.key)['policy']

    ny_today = utc_now.astimezone(zone).date()
    ny_midnight = datetime.combine(ny_today, datetime.min.time(), zone)
    batch(client, tokens, policy, [(ny_midnight + timedelta(seconds=10), 'app_stop', 'study.exe', 20)])

    report = client.get(f'/api/v1/children/{ids["child"]}/reports').json()
    assert report['timezone'] == zone.key
    assert [row['app_seconds'] for row in report['daily'][-2:]] == [10, 10]


@pytest.mark.parametrize(
    'dst_day,expected_day_hours,transition_end_local',
    [
        # Spring forward (2026-03-08: 02:00 -> 03:00 skipped, 23 real hours in day).
        ('2026-03-08', 23, datetime(2026, 3, 8, 3, 30, tzinfo=ZoneInfo('America/New_York'))),
        # Fall back (2026-11-01: 01:00-02:00 repeated, 25 real hours in day).
        ('2026-11-01', 25, datetime(2026, 11, 1, 2, 30, tzinfo=ZoneInfo('America/New_York'))),
    ],
)
def test_p5_p1_07_dst_transition_and_midnight_split_preserve_exact_real_seconds(
    server, monkeypatch, dst_day, expected_day_hours, transition_end_local
):
    client, _sessions, ids = server
    zone = ZoneInfo('America/New_York')
    day = datetime.fromisoformat(dst_day).date()
    next_midnight = datetime.combine(day + timedelta(days=1), datetime.min.time(), zone)
    fixed_now = (next_midnight + timedelta(hours=2)).astimezone(timezone.utc)
    monkeypatch.setattr(core, 'stamp', lambda: fixed_now)

    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = _publish_at(client, ids, tokens, parent, fixed_now, timezone_name=zone.key)['policy']

    # 1. Interval spanning the full DST day plus 30 minutes past next midnight.
    # 2. Interval spanning across the 01:00-03:00 DST transition itself (1800s real elapsed).
    batch(client, tokens, policy, [
        (next_midnight + timedelta(minutes=30), 'app_stop', 'study.exe', expected_day_hours * 3600),
        (transition_end_local, 'domain_query', 'khanacademy.org', 1800),
    ])
    report = client.get(f'/api/v1/children/{ids["child"]}/reports?start={day.isoformat()}&days=2').json()
    assert [row['app_seconds'] for row in report['daily']] == [expected_day_hours * 3600 - 1800, 1800]
    assert [row['domain_seconds'] for row in report['daily']] == [1800, 0]


def test_p5_p1_07_westward_timezone_switch_preserves_high_water_quota_day(server, monkeypatch):
    client, _sessions, ids = server
    # 2026-06-15 01:00 UTC -> Asia/Ho_Chi_Minh = 2026-06-15 08:00; America/New_York = 2026-06-14 21:00.
    fixed_now = datetime(2026, 6, 15, 1, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(core, 'stamp', lambda: fixed_now)
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    _publish_at(client, ids, tokens, parent, fixed_now, version=1, timezone_name='Asia/Ho_Chi_Minh')
    # Publish v2 switching westward to America/New_York: prospective day must NOT roll back to Jun 14.
    _publish_at(client, ids, tokens, parent, fixed_now, version=2, timezone_name='America/New_York')
    report = client.get(f'/api/v1/children/{ids["child"]}/reports?days=2').json()
    assert report['timezone'] == 'America/New_York'
    assert report['daily'][-1]['day'] == '2026-06-15'
    assert report['today_quota']['day'] == '2026-06-15'


# ---------------------------------------------------------------------------
# P5-P2-07: Activity reporting accuracy
# ---------------------------------------------------------------------------


def test_p5_p2_07_top_apps_keeps_top_10_user_apps_despite_system_background_processes(server, monkeypatch):
    client, _sessions, ids = server
    zone = ZoneInfo('Asia/Ho_Chi_Minh')
    fixed_now = datetime(2026, 6, 15, 14, 0, tzinfo=zone).astimezone(timezone.utc)
    monkeypatch.setattr(core, 'stamp', lambda: fixed_now)
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = _publish_at(client, ids, tokens, parent, fixed_now)['policy']

    sys_apps = [
        'explorer.exe', 'searchhost.exe', 'shellexperiencehost.exe',
        'startmenuexperiencehost.exe', 'applicationframehost.exe', 'lockapp.exe',
        'ogk-agent.exe', 'runtimebroker.exe', 'dwm.exe', 'sihost.exe',
    ]
    rows = []
    # Give all 10 system/background processes LARGER durations (500..590s) than user apps (10..120s).
    for idx, proc in enumerate(sys_apps):
        rows.append((fixed_now - timedelta(minutes=30, seconds=idx), 'app_stop', proc, 500 + idx * 10))
    for idx in range(12):
        rows.append((fixed_now - timedelta(minutes=10, seconds=idx), 'app_stop', f'userapp{idx:02}.exe', (idx + 1) * 10))
    batch(client, tokens, policy, rows)

    parent_rep = client.get(f'/api/v1/children/{ids["child"]}/reports?days=1').json()
    user_returned = [r for r in parent_rep['top_apps'] if r['subject'].startswith('userapp')]
    sys_returned = [r for r in parent_rep['top_apps'] if r['subject'] in set(sys_apps)]
    # All Top 10 real user apps (userapp02..userapp11) survive despite 10 higher-duration system apps!
    assert len(user_returned) == 10
    assert [r['subject'] for r in user_returned] == [f'userapp{i:02}.exe' for i in range(11, 1, -1)]
    assert len(sys_returned) == 10

    # Child report must match Parent report identically.
    child_login(client, tokens)
    child_rep = client.get(f'/api/v1/children/{ids["child"]}/reports?days=1').json()
    assert child_rep == parent_rep


def test_p5_p2_07_has_browser_telemetry_distinguishes_historical_expired_unpulsed_and_active(server, monkeypatch):
    client, sessions, ids = server
    zone = ZoneInfo('Asia/Ho_Chi_Minh')
    fixed_now = datetime(2026, 6, 20, 14, 0, tzinfo=zone).astimezone(timezone.utc)
    monkeypatch.setattr(core, 'stamp', lambda: fixed_now)
    monkeypatch.setattr(auth, 'now', lambda: fixed_now.timestamp())

    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = _publish_at(client, ids, tokens, parent, fixed_now)['policy']

    # Upload a DNS-only blocked_domain event today (must NEVER set has_browser_telemetry=True).
    dns_batch = {
        'batch_id': str(uuid4()),
        'device_id': tokens['device_id'],
        'child_id': ids['child'],
        'events': [{
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': (fixed_now - timedelta(minutes=5)).isoformat(),
                'device_id': tokens['device_id'],
                'child_id': ids['child'],
                'type': 'blocked_domain',
                'subject': 'ads.example',
                'duration_sec': 0,
                'policy_id': policy['policy_id'],
            },
            'block_source': 'dns_filter',
        }],
    }
    assert client.post('/api/v1/events/batch', headers=bearer(tokens), json=dns_batch).status_code == 200

    # 1. Minted extension credential that has NEVER pulsed -> has_browser_telemetry MUST be False.
    ext_res = client.post('/api/v1/auth/extension-credential', json={}, headers=child_login(client, tokens))
    assert ext_res.status_code == 200
    ext_token = ext_res.json()['extension_token']
    login(client)
    rep_unpulsed = client.get(f'/api/v1/children/{ids["child"]}/reports?days=7').json()
    assert rep_unpulsed['has_browser_telemetry'] is False
    assert all(d['has_browser_telemetry'] is False for d in rep_unpulsed['daily'])
    assert rep_unpulsed['blocked_attempts'] == 0
    assert rep_unpulsed['blocked_dns_requests_total'] == 1

    # 2. Extension sends an active pulse TODAY -> today has_browser_telemetry=True,
    #    earlier days without browser events remain False, AND historical range 2 weeks ago is False!
    pulse_res = client.post(
        '/api/v1/extension/pulse',
        headers={'Authorization': 'Bearer ' + ext_token},
        json={'domain': None, 'browser': 'msedge.exe', 'navigation_enforcing': True, 'policy_version': 1},
    )
    assert pulse_res.status_code == 204
    rep_today_7d = client.get(f'/api/v1/children/{ids["child"]}/reports?days=7').json()
    assert rep_today_7d['has_browser_telemetry'] is True
    assert rep_today_7d['daily'][-1]['has_browser_telemetry'] is True
    assert all(d['has_browser_telemetry'] is False for d in rep_today_7d['daily'][:-1])

    rep_historical = client.get(f'/api/v1/children/{ids["child"]}/reports?start=2026-06-01&days=7').json()
    assert rep_historical['has_browser_telemetry'] is False
    assert all(d['has_browser_telemetry'] is False for d in rep_historical['daily'])

    # 3. Expired extension credential (even with last_pulse today) -> has_browser_telemetry=False
    #    when no browser events were recorded.
    with sessions.begin() as db:
        cred = db.query(m.ExtensionCredential).filter_by(device_id=tokens['device_id']).one()
        cred.expires = fixed_now.timestamp() - 60.0
    rep_expired = client.get(f'/api/v1/children/{ids["child"]}/reports?days=7').json()
    assert rep_expired['has_browser_telemetry'] is False

    # 4. Historical window that DOES have recorded domain_seconds > 0 still reports
    #    has_browser_telemetry=True even though the extension credential is expired today!
    hist_ts = datetime(2026, 6, 3, 10, 0, tzinfo=zone).astimezone(timezone.utc)
    batch(client, tokens, policy, [(hist_ts, 'domain_query', 'khanacademy.org', 120)])
    rep_hist_with_data = client.get(f'/api/v1/children/{ids["child"]}/reports?start=2026-06-01&days=7').json()
    assert rep_hist_with_data['has_browser_telemetry'] is True
    by_day = {d['day']: d for d in rep_hist_with_data['daily']}
    assert by_day['2026-06-03']['has_browser_telemetry'] is True
    assert by_day['2026-06-02']['has_browser_telemetry'] is False
