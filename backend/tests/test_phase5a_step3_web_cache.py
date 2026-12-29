"""Phase 5A Step 3 regression tests:
- P5-P2-08: Cache-Control: no-store on all sensitive /api/v1/* API responses
  (parent, child, device, agent, extension) while preserving static asset headers.
- P5-P1-08: Backend ProcessName contract parity for Windows executable basenames
  containing spaces, '+', and parentheses while rejecting paths and invalid names.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app as main_app
from test_server_core import server, login, enroll, publish, bearer, policy_data
from test_v1_dashboards import child_login


def _assert_no_store(response, label: str):
    cc = response.headers.get('cache-control', '')
    assert 'no-store' in cc.lower(), f'{label}: expected Cache-Control no-store, got {cc!r}'


def test_p5_p2_08_authenticated_v1_api_responses_carry_no_store(server):
    client, _sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent, version=1)

    # Set Child PIN and create Child + Extension sessions
    pin_res = client.put(
        f'/api/v1/devices/{tokens["device_id"]}/child-pin',
        json={'pin': '123456'},
        headers=parent,
    )
    assert pin_res.status_code == 204, pin_res.text
    _assert_no_store(pin_res, 'PUT child-pin')

    child_id = ids['child']
    parent_get_endpoints = [
        '/api/v1/children',
        f'/api/v1/children/{child_id}/devices',
        f'/api/v1/children/{child_id}/reports?days=7',
        f'/api/v1/children/{child_id}/audit',
        f'/api/v1/children/{child_id}/requests',
        f'/api/v1/devices/{tokens["device_id"]}/policy',
        f'/api/v1/devices/{tokens["device_id"]}/commands',
        f'/api/v1/devices/{tokens["device_id"]}/apps',
        '/api/v1/deletions',
        '/api/v1/server/binding-info',
    ]
    for path in parent_get_endpoints:
        res = client.get(path, headers=parent)
        assert res.status_code == 200, f'{path}: {res.status_code} {res.text}'
        _assert_no_store(res, f'parent GET {path}')

    # Agent authenticated API
    agent_headers = bearer(tokens)
    agent_policy = client.get('/api/v1/policy', headers=agent_headers)
    assert agent_policy.status_code == 200
    _assert_no_store(agent_policy, 'agent GET /api/v1/policy')

    # Child session + Extension credential endpoints
    child_client = TestClient(main_app, base_url='https://testserver')
    child_headers = child_login(child_client, tokens)
    for path in (
        '/api/v1/children',
        f'/api/v1/children/{child_id}/reports?days=7',
        f'/api/v1/children/{child_id}/requests',
        f'/api/v1/devices/{tokens["device_id"]}/policy',
    ):
        res = child_client.get(path, headers=child_headers)
        assert res.status_code == 200, f'child {path}: {res.status_code} {res.text}'
        _assert_no_store(res, f'child GET {path}')

    ext_issue = child_client.post('/api/v1/auth/extension-credential', headers=child_headers)
    assert ext_issue.status_code == 200, ext_issue.text
    _assert_no_store(ext_issue, 'POST /api/v1/auth/extension-credential')
    ext_token = ext_issue.json().get('extension_token') or ext_issue.json().get('token')
    assert ext_token
    ext_headers = {'Authorization': f'Bearer {ext_token}'}

    for path in (
        '/api/v1/extension/status',
        '/api/v1/extension/policy',
        '/api/v1/extension/notices?source=browser_navigation',
    ):
        res = child_client.get(path, headers=ext_headers)
        assert res.status_code == 200, f'ext {path}: {res.status_code} {res.text}'
        _assert_no_store(res, f'extension GET {path}')

    # Static assets still return 200 with existing middleware policy untouched
    for static_path in ('/parent/', '/child/', '/assets/v1.css'):
        res = client.get(static_path)
        assert res.status_code == 200
        assert 'no-store' in res.headers.get('cache-control', '').lower()


@pytest.mark.parametrize('valid_name', [
    'Notepad++.exe',
    'My App (x64).exe',
    'Sublime Text.exe',
    '7zFM.exe',
    'app_v1.2-beta.EXE',
])
def test_p5_p1_08_policy_accepts_valid_windows_exe_names(server, valid_name):
    client, _sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)

    now = datetime.now(timezone.utc)
    payload = {
        **policy_data(ids, tokens, version=1),
        'issued_at': now.isoformat(),
        'expires_at': (now + timedelta(days=7)).isoformat(),
        'app_rules': [{
            'process_name': valid_name,
            'sha256': 'a' * 64,
            'action': 'block',
            'daily_limit_seconds': None,
        }],
    }
    res = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=payload, headers=parent)
    assert res.status_code == 200, res.text
    assert res.json()['policy']['app_rules'][0]['process_name'] == valid_name


@pytest.mark.parametrize('invalid_name', [
    r'C:\Program Files\App\app.exe',
    '../evil.exe',
    'subdir/app.exe',
    '.hidden.exe',
    '-leading-dash.exe',
    'script.bat',
    'a' * 124 + '.exe',
])
def test_p5_p1_08_policy_rejects_invalid_exe_names(server, invalid_name):
    client, _sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)

    now = datetime.now(timezone.utc)
    payload = {
        **policy_data(ids, tokens, version=1),
        'issued_at': now.isoformat(),
        'expires_at': (now + timedelta(days=7)).isoformat(),
        'app_rules': [{
            'process_name': invalid_name,
            'sha256': 'a' * 64,
            'action': 'block',
            'daily_limit_seconds': None,
        }],
    }
    res = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=payload, headers=parent)
    assert res.status_code == 422, f'{invalid_name!r} should be rejected with 422, got {res.status_code}'
