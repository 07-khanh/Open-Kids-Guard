"""Regression tests for redesigned Tkinter companion UI, theme, and safe /child/ shortcut."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from agent import bundle_check, child_tray, ui_theme
from agent.loopback import CompanionBridge, create_ipc
from agent.service_platform import issue_session
from agent.service_runtime import build_child_dashboard_url


ROOT = Path(__file__).resolve().parents[2]


def test_child_dashboard_url_builder_and_validator_enforce_https_and_zero_credentials():
    dev_id = str(uuid4())
    url = build_child_dashboard_url('https://192.168.1.10:8008/api/v1/', dev_id)
    assert url == f'https://192.168.1.10:8008/child/?device_id={dev_id}'
    assert child_tray.is_safe_child_dashboard_url(url) is True
    assert child_tray.is_safe_child_dashboard_url('https://192.168.1.10:8008/child/') is True

    # Reject non-HTTPS, credentials, unexpected paths, fragments, and token params.
    assert build_child_dashboard_url('http://192.168.1.10:8008/api/v1', dev_id) is None
    assert build_child_dashboard_url('https://user:pass@192.168.1.10:8008/api/v1', dev_id) is None
    for bad in (
        None,
        '',
        'http://192.168.1.10:8008/child/',
        'javascript:alert(1)',
        'file:///etc/passwd',
        'https://192.168.1.10:8008/parent/',
        f'https://192.168.1.10:8008/child/?device_id={dev_id}&token=secret',
        'https://192.168.1.10:8008/child/?device_id=not-a-uuid',
        'https://192.168.1.10:8008/child/#frag',
    ):
        assert child_tray.is_safe_child_dashboard_url(bad) is False, bad


def test_ipc_tray_context_exposes_safe_shortcut_and_daily_limit_only_when_authenticated():
    session = issue_session(1, 'S-1-5-21-99')
    bridge = CompanionBridge(session)
    bridge.timezone = 'Asia/Ho_Chi_Minh'
    dev_id = str(uuid4())
    bridge.child_dashboard_url = build_child_dashboard_url('https://192.168.1.20:8008/api/v1', dev_id)
    bridge.daily_limit_seconds = 5400

    client = TestClient(create_ipc(bridge), base_url='http://127.0.0.1:8765', client=('127.0.0.1', 50000))
    # Unauthenticated request rejected.
    assert client.get('/v1/tray/context').status_code == 403

    headers = {
        'Host': '127.0.0.1:8765',
        'Authorization': 'Bearer ' + session.token.get_secret_value(),
        'X-MMT-Session-ID': str(session.session_id),
        'X-MMT-Windows-Session-ID': str(session.windows_session_id),
    }
    resp = client.get('/v1/tray/context', headers=headers)
    assert resp.status_code == 200
    assert 'no-store' in resp.headers.get('cache-control', '')
    data = resp.json()
    assert data == {
        'timezone': 'Asia/Ho_Chi_Minh',
        'child_dashboard_url': f'https://192.168.1.20:8008/child/?device_id={dev_id}',
        'daily_limit_seconds': 5400,
    }


def test_child_tray_web_shortcut_disables_offline_and_enables_online_with_valid_url(monkeypatch):
    tray = child_tray.ChildTray.__new__(child_tray.ChildTray)
    tray.child_dashboard_url = f'https://192.168.1.10:8008/child/?device_id={uuid4()}'
    tray.daily_limit_seconds = 3600
    tray.online = False
    tray.service_connected = False

    class FakeVar:
        def __init__(self):
            self.value = ''
        def set(self, v):
            self.value = v

    class FakeWidget:
        def __init__(self):
            self.props = {}
            self._ogk_variant = {'bg': '#FFF', 'fg': '#000', 'border': '#EEE'}
        def configure(self, **kw):
            self.props.update(kw)

    class FakePill:
        def __init__(self):
            self.last = None
        def set(self, text, tone='neutral'):
            self.last = (text, tone)

    class FakeProgress:
        def __init__(self):
            self.last = None
        def set(self, fraction, level='ok'):
            self.last = (fraction, level)

    tray.hero_value = FakeVar()
    tray.hero_label = FakeWidget()
    tray.status = FakeVar()
    tray.conn_pill = FakePill()
    tray.progress = FakeProgress()
    tray.web_btn = FakeWidget()
    tray.web_hint = FakeVar()

    opened = []
    monkeypatch.setattr(child_tray.webbrowser, 'open', lambda url, new=2: opened.append(url))

    # Offline local mode: quota + progress render cleanly, web shortcut stays disabled.
    tray._update_quota_display({'remaining_seconds': 1800, 'source': 'offline_local', 'locked': False})
    assert tray.hero_value.value == '30 phút'
    assert tray.conn_pill.last == ('Ngoại tuyến', 'offline')
    assert tray.progress.last == (0.5, 'ok')
    assert tray.web_btn.props['state'] == 'disabled'
    tray.open_web_dashboard()
    assert opened == []

    # Online shared mode: web shortcut enables and opens verified HTTPS URL.
    tray._update_quota_display({'remaining_seconds': 600, 'source': 'online_shared', 'locked': False})
    assert tray.hero_value.value == '10 phút'
    assert tray.conn_pill.last == ('Đang kết nối', 'online')
    assert tray.progress.last[1] == 'warn'
    assert tray.web_btn.props['state'] == 'normal'
    tray.open_web_dashboard()
    assert opened == [tray.child_dashboard_url]

    # Expired fail-open mode: shows amber pill and disables shortcut.
    tray._update_quota_display({'remaining_seconds': 0, 'source': 'expired_fail_open', 'locked': False})
    assert tray.conn_pill.last == ('Hết hạn', 'offline')
    assert tray.web_btn.props['state'] == 'disabled'


def test_ui_theme_tokens_bundle_registration_and_clean_vietnamese_formatters():
    assert ui_theme.COLORS['primary'] == '#2E54DB'
    assert ui_theme.COLORS['amber'] == '#F6B91E'
    assert ui_theme.COLORS['success'] == '#2EC46C'
    assert ui_theme.COLORS['canvas'] == '#F5F7FA'
    assert ui_theme.COLORS['surface'] == '#FFFFFF'

    assert 'agent.ui_theme' in bundle_check.CORE_MODULES
    assert 'agent.monitor' in bundle_check.CORE_MODULES
    spec_src = (ROOT / 'packaging' / 'windows-agent.spec').read_text(encoding='utf-8')
    assert "'agent.ui_theme'" in spec_src
    assert "'agent.monitor'" in spec_src
    assert "'pywintypes'" in spec_src

    audit_text = child_tray.format_audit_entry({
        'ts': '2026-12-24T00:00:00Z',
        'action': 'policy_changed',
        'actor': {'role': 'parent'},
        'before': {'policy': {'policy_version': 1}},
        'after': {'policy': {'policy_version': 2, 'daily_quotas': {'weekday_seconds': 5400, 'weekend_seconds': 7200}}},
    })
    assert 'Chính sách v1 → v2' in audit_text
    assert '{' not in audit_text and '"' not in audit_text
