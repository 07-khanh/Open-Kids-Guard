"""Phase 1 tests: parent binding-info API, LAN /kids download page, trust & installer authenticity."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent.setup_wizard import inspect_trust_material
from backend.scripts.lab_tls import generate as generate_lab_tls
from test_server_core import server, login, enroll


def _stage_public_trust(tmp_path: Path, signing_seed_b64: str, hosts: list[str]) -> Path:
    tls_dir = tmp_path / 'tls'
    trust = generate_lab_tls(tls_dir, hosts)
    raw_seed = base64.b64decode(signing_seed_b64, validate=True)
    pub_raw = Ed25519PrivateKey.from_private_bytes(raw_seed).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    trust['signing_keys'] = {'sign-v1': base64.b64encode(pub_raw).decode()}
    pub_dir = tmp_path / 'public-trust'
    pub_dir.mkdir()
    (pub_dir / 'cert.pem').write_bytes((tls_dir / 'cert.pem').read_bytes())
    (pub_dir / 'trust.json').write_text(json.dumps(trust, indent=2), encoding='utf-8')
    # Place a decoy private file in the same directory to verify strict allowlisting.
    (pub_dir / 'key.pem').write_text('PRIVATE-KEY-MUST-NEVER-BE-SERVED', encoding='utf-8')
    (pub_dir / 'secrets.json').write_text('{"secret":"never"}', encoding='utf-8')
    return pub_dir


def _stage_installer_zip(tmp_path: Path, payload: bytes = b'OGK-DEMO-WINDOWS-BUNDLE') -> tuple[Path, str]:
    zip_path = tmp_path / 'OGK-Agent-Windows.zip'
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('OGK-Agent/OGK-Agent.exe', payload)
    sha256 = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    return zip_path, sha256


def test_binding_info_requires_parent_and_never_leaks_secrets_or_paths(server, tmp_path, monkeypatch):
    client, _sessions, ids = server
    pub_dir = _stage_public_trust(tmp_path, 'B' * 43 + '=', ['localhost', '127.0.0.1', '192.168.50.20'])
    zip_path, expected_sha = _stage_installer_zip(tmp_path)
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))
    monkeypatch.setenv('MMT_AGENT_PACKAGE_PATH', str(zip_path))

    # Unauthenticated request rejected.
    assert client.get('/api/v1/server/binding-info').status_code == 401

    # Child session rejected (403).
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    assert client.put(
        f'/api/v1/devices/{tokens["device_id"]}/child-pin',
        headers=parent,
        json={'pin': '123456'},
    ).status_code == 204
    assert client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'}).status_code == 200
    assert client.get('/api/v1/server/binding-info').status_code == 403

    # Admin session rejected (403).
    login(client, 'admin')
    assert client.get('/api/v1/server/binding-info').status_code == 403

    # Parent session succeeds and returns sanitized LAN + trust + installer info.
    login(client)
    resp = client.get('/api/v1/server/binding-info')
    assert resp.status_code == 200
    assert 'no-store' in resp.headers.get('cache-control', '')
    data = resp.json()

    assert data['trust_configured'] is True
    assert data['trust_error'] is None
    assert data['kids_url'].endswith('/kids/')
    assert '192.168.50.20' in data['kids_url']
    assert '192.168.50.20' in data['server_api_url']
    assert data['signing_key_ids'] == ['sign-v1']
    assert len(data['certificate_sha256']) == 64
    assert ':' in data['certificate_fingerprint']
    assert data['tls_pins'] and data['tls_pins'][0].startswith('sha256/')

    assert data['installer_available'] is True
    assert data['installer_filename'] == 'OGK-Agent-Windows.zip'
    assert data['installer_sha256'] == expected_sha
    assert data['installer_download_path'] == '/kids/agent-windows.zip'
    assert data['public_trust_download_path'] == '/kids/public-trust.zip'

    raw_json = json.dumps(data)
    assert str(tmp_path) not in raw_json
    assert 'PRIVATE-KEY' not in raw_json


def test_kids_lan_download_page_serves_allowlisted_public_trust_and_verified_installer(server, tmp_path, monkeypatch):
    client, _sessions, _ids = server
    pub_dir = _stage_public_trust(tmp_path, 'B' * 43 + '=', ['localhost', '127.0.0.1', '192.168.50.21'])
    zip_path, expected_sha = _stage_installer_zip(tmp_path, b'VERIFIED-AGENT-PAYLOAD')
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))
    monkeypatch.setenv('MMT_AGENT_PACKAGE_PATH', str(zip_path))

    # Child PC accesses /kids without any parent cookie.
    page = client.get('/kids', follow_redirects=True)
    assert page.status_code == 200
    assert 'no-store' in page.headers.get('cache-control', '')
    assert page.headers.get('x-content-type-options') == 'nosniff'
    assert 'Xác thực TLS ban đầu' in page.text
    assert 'Get-FileHash' in page.text
    assert expected_sha in page.text
    assert '/kids/agent-windows.zip' in page.text
    assert '/kids/public-trust.zip' in page.text

    # Non-GET/HEAD methods are rejected on /kids.
    assert client.post('/kids/').status_code in {405, 410}

    # Download public-trust.zip and verify strict allowlist + setup_wizard compatibility.
    trust_resp = client.get('/kids/public-trust.zip')
    assert trust_resp.status_code == 200
    assert trust_resp.headers.get('x-content-type-options') == 'nosniff'
    with zipfile.ZipFile(io.BytesIO(trust_resp.content)) as archive:
        names = sorted(archive.namelist())
        assert names == [
            'public-trust/VERIFICATION.txt',
            'public-trust/cert.pem',
            'public-trust/trust.json',
        ]
        extract_dir = tmp_path / 'extracted'
        archive.extractall(extract_dir)
    summary = inspect_trust_material(
        extract_dir / 'public-trust' / 'cert.pem',
        extract_dir / 'public-trust' / 'trust.json',
    )
    assert summary.signing_key_ids == ('sign-v1',)

    # Download installer zip and verify exact SHA-256 match.
    inst_resp = client.get('/kids/agent-windows.zip')
    assert inst_resp.status_code == 200
    assert hashlib.sha256(inst_resp.content).hexdigest() == expected_sha

    # Checksums manifest includes both installer and trust files.
    sums_resp = client.get('/kids/SHA256SUMS.txt')
    assert sums_resp.status_code == 200
    assert f'{expected_sha}  OGK-Agent-Windows.zip' in sums_resp.text
    assert 'public-trust/cert.pem' in sums_resp.text
    assert 'public-trust/trust.json' in sums_resp.text


def test_tampered_trust_fails_closed_and_non_zip_installer_rejected(server, tmp_path, monkeypatch):
    client, _sessions, _ids = server
    pub_dir = _stage_public_trust(tmp_path, 'B' * 43 + '=', ['localhost', '127.0.0.1'])
    # Tamper trust.json pin so it no longer matches cert.pem.
    trust_doc = json.loads((pub_dir / 'trust.json').read_text(encoding='utf-8'))
    trust_doc['tls_pins'] = ['sha256/' + 'A' * 43 + '=']
    (pub_dir / 'trust.json').write_text(json.dumps(trust_doc), encoding='utf-8')

    # Point MMT_AGENT_PACKAGE_PATH at a non-.zip file.
    bad_file = tmp_path / 'not-a-zip.txt'
    bad_file.write_text('hello', encoding='utf-8')
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))
    monkeypatch.setenv('MMT_AGENT_PACKAGE_PATH', str(bad_file))

    login(client)
    info = client.get('/api/v1/server/binding-info').json()
    assert info['trust_configured'] is False
    assert info['trust_error']
    assert info['installer_available'] is False

    # Download endpoints fail closed.
    assert client.get('/kids/public-trust.zip').status_code == 503
    assert client.get('/kids/SHA256SUMS.txt').status_code == 503
    assert client.get('/kids/agent-windows.zip').status_code == 404


def test_agent_normalizes_grouped_pairing_code_and_safely_extracts_public_trust_zip(server, tmp_path, monkeypatch):
    import pytest
    from agent.enroll import normalize_pairing_code
    from agent.setup_wizard import extract_public_trust_zip

    assert normalize_pairing_code('ab3k 9m2q') == 'AB3K9M2Q'
    assert normalize_pairing_code(' AB3K-9M2Q\n') == 'AB3K9M2Q'
    with pytest.raises(ValueError, match='Nonempty'):
        normalize_pairing_code('   -  ')

    client, _sessions, _ids = server
    pub_dir = _stage_public_trust(tmp_path, 'B' * 43 + '=', ['localhost', '127.0.0.1', '192.168.50.25'])
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))

    # Round-trip the server's /kids/public-trust.zip directly through setup_wizard extraction.
    zip_bytes = client.get('/kids/public-trust.zip').content
    downloaded_zip = tmp_path / 'downloaded-public-trust.zip'
    downloaded_zip.write_bytes(zip_bytes)

    ca_path, trust_path = extract_public_trust_zip(downloaded_zip, tmp_path / 'agent-trust')
    summary = inspect_trust_material(ca_path, trust_path)
    assert '192.168.50.25' in summary.san_hosts
    assert summary.signing_key_ids == ('sign-v1',)

    # Path traversal archive must be rejected without writing files.
    evil_zip = tmp_path / 'evil.zip'
    with zipfile.ZipFile(evil_zip, 'w') as archive:
        archive.writestr('../escape.txt', 'bad')
        archive.writestr('public-trust/cert.pem', 'x')
        archive.writestr('public-trust/trust.json', '{}')
    with pytest.raises(ValueError, match='Path traversal'):
        extract_public_trust_zip(evil_zip, tmp_path / 'evil-out')

    # Disallowed extra files (e.g., key.pem) must be rejected.
    extra_zip = tmp_path / 'extra.zip'
    with zipfile.ZipFile(extra_zip, 'w') as archive:
        archive.writestr('public-trust/key.pem', 'secret')
        archive.writestr('public-trust/cert.pem', 'x')
        archive.writestr('public-trust/trust.json', '{}')
    with pytest.raises(ValueError, match='Disallowed file'):
        extract_public_trust_zip(extra_zip, tmp_path / 'extra-out')


def test_forged_host_header_never_injects_untrusted_origin_into_kids_or_binding_info(server, tmp_path, monkeypatch):
    """F-P2-01 & F-P2-05 regression: forged Host headers outside cert SANs must not be injected
    into /kids/, SHA256SUMS.txt, or /api/v1/server/binding-info; stale trust.json missing the
    active MMT_SIGNING_KEY_ID must fail closed."""
    import pytest
    from backend.app.services import binding

    client, _sessions, _ids = server
    pub_dir = _stage_public_trust(tmp_path, 'B' * 43 + '=', ['localhost', '127.0.0.1', '192.168.50.25'])
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))

    parent = login(client)
    forged = {'Host': 'evil.example:8443'}

    info = client.get('/api/v1/server/binding-info', headers={**parent, **forged}).json()
    assert 'evil.example' not in info['kids_url']
    assert 'evil.example' not in info['server_api_url']
    assert 'evil.example' not in info['lan_hosts']
    assert '192.168.50.25' in info['kids_url']

    kids_html = client.get('/kids/', headers=forged).text
    assert 'evil.example' not in kids_html
    assert '192.168.50.25' in kids_html

    # F-P2-05: trust.json missing active rotated signing key ID fails loudly.
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v2')
    with pytest.raises(ValueError, match='missing active signing key'):
        binding.load_public_trust()


def test_phase1_kids_safety_code_and_recoverable_initial_policy_publish(server, tmp_path, monkeypatch):
    """Phase 1 regression: /kids/ displays grouped Safety Code alongside full SHA-256 and
    tucks manual PowerShell verification in <details>; enrolled device awaiting policy v1
    immediately unblocks once parent confirms and publishes the preselected template."""
    client, _sessions, ids = server
    pub_dir = _stage_public_trust(tmp_path, 'C' * 43 + '=', ['localhost', '127.0.0.1', '192.168.10.12'])
    installer_zip = tmp_path / 'OGK-Agent-Windows.zip'
    installer_zip.write_bytes(b'PK\x05\x06' + b'\x00' * 18)
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))
    monkeypatch.setenv('MMT_AGENT_PACKAGE_PATH', str(installer_zip))

    kids_html = client.get('/kids/').text
    assert 'Mã đối chiếu nhanh:' in kids_html
    assert 'binding-safety-code' in kids_html
    assert 'Vân tay chứng chỉ máy chủ đầy đủ (SHA-256):' in kids_html
    assert '<details class="tech-details"' in kids_html
    assert 'Get-FileHash' in kids_html

    # Reproduce enrollment -> 404 policy -> parent template confirm -> 200 policy -> inline PIN
    parent = login(client)
    pair_res = client.post(f"/api/v1/children/{ids['child']}/pairing", headers=parent)
    assert pair_res.status_code == 200
    code = pair_res.json()['code']

    enrolled = client.post('/api/v1/enroll', json={'code': code, 'fingerprint': 'fp-phase1-test'})
    assert enrolled.status_code == 201
    dev_id = enrolled.json()['device_id']
    dev_token = enrolled.json()['access_token']

    # Before parent confirmation, agent receives 404
    assert client.get('/api/v1/policy', headers={'Authorization': f'Bearer {dev_token}'}).status_code == 404

    # Parent fetches preselected v1 template and confirms publish
    tpl = client.get(f'/api/v1/devices/{dev_id}/policy', headers=parent).json()
    assert tpl['published'] is False
    assert tpl['policy']['policy_version'] == 1
    pub = client.put(f'/api/v1/devices/{dev_id}/policy', json=tpl['policy'], headers=parent)
    assert pub.status_code == 200

    # Agent immediately retrieves verified signed policy v1
    got = client.get('/api/v1/policy', headers={'Authorization': f'Bearer {dev_token}'})
    assert got.status_code == 200
    assert got.json()['policy']['policy_version'] == 1

    # Parent sets Child PIN using active session + CSRF (no separate login page required)
    pin_res = client.put(f'/api/v1/devices/{dev_id}/child-pin', json={'pin': '246810'}, headers=parent)
    assert pin_res.status_code == 204


def test_phase8a_binding_info_exposes_san_validated_primary_origin_and_child_url(server, tmp_path, monkeypatch):
    """Phase 8A D1 regression: /api/v1/server/binding-info must provide a SAN-validated
    LAN primary_origin and child_url even when parent opens the dashboard via localhost,
    and must never reflect forged Host headers."""
    client, _sessions, _ids = server
    pub_dir = _stage_public_trust(tmp_path, 'D' * 43 + '=', ['localhost', '127.0.0.1', '192.168.50.25'])
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))

    parent = login(client)
    info = client.get('/api/v1/server/binding-info', headers={**parent, 'Host': 'localhost:8008'}).json()
    assert info['primary_origin'].startswith('https://192.168.50.25')
    assert info['child_url'] == f"{info['primary_origin']}/child/"
    assert 'localhost' not in info['primary_origin']

    # Forged Host header outside cert SANs is ignored.
    forged = client.get('/api/v1/server/binding-info', headers={**parent, 'Host': 'attacker.invalid:8008'}).json()
    assert 'attacker.invalid' not in forged['primary_origin']
    assert 'attacker.invalid' not in forged['child_url']
    assert forged['primary_origin'].startswith('https://192.168.50.25')


def test_phase8b1_kids_page_simplifies_primary_flow_and_exposes_extension_section(server, tmp_path, monkeypatch):
    """Phase 8B.1 regression: /kids/ prioritizes the recommended Windows installer &
    public-trust.zip, exposes a dedicated #extension section with Chrome/Edge manifest.json
    steps, and tucks technical fallback ZIP/PowerShell/SPKI metadata in <details>."""
    client, _sessions, _ids = server
    pub_dir = _stage_public_trust(tmp_path, 'E' * 43 + '=', ['localhost', '127.0.0.1', '192.168.50.25'])
    exe_file = tmp_path / 'OGK-Agent-Setup-x64.exe'
    exe_file.write_bytes(b'MZ' + b'\x00' * 128)
    zip_file = tmp_path / 'OGK-Agent-Windows.zip'
    zip_file.write_bytes(b'PK\x05\x06' + b'\x00' * 18)
    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(pub_dir))
    monkeypatch.setenv('MMT_AGENT_INSTALLER_EXE_PATH', str(exe_file))
    monkeypatch.setenv('MMT_AGENT_PACKAGE_PATH', str(zip_file))

    resp = client.get('/kids/')
    assert resp.status_code == 200
    body = resp.text
    assert 'href="/kids/agent-setup.exe"' in body
    assert 'href="/kids/public-trust.zip"' in body
    assert 'id="extension"' in body
    assert 'manifest.json' in body
    assert 'edge://extensions' in body and 'chrome://extensions' in body
    assert '<details class="tech-details">' in body
    # Fallback ZIP & PowerShell hash check live inside the collapsed advanced section
    details_idx = body.index('<details class="tech-details">')
    assert body.index('href="/kids/agent-windows.zip"') > details_idx
    assert body.index('Get-FileHash') > details_idx
    # Download endpoints remain intact (HTTP 200)
    assert client.get('/kids/agent-setup.exe').status_code == 200
    assert client.get('/kids/agent-windows.zip').status_code == 200
    assert client.get('/kids/public-trust.zip').status_code == 200
    assert client.get('/kids/SHA256SUMS.txt').status_code == 200
    assert client.get('/kids/extension.zip').status_code == 200





