"""Phase 4 regression tests: Windows Inno Setup installers, CaiDat_MayCon.bat
syntax fixes, bundled browser extension, extension setup guide, lock-safe
rollback, and clean uninstall invariants.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from agent import bundle_check, extension_guide, maintenance_gui
from backend.app.main import app
from backend.app.services import binding as binding_service

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# 1. CaiDat_MayCon.bat CMD syntax & teammate bug regressions
# ---------------------------------------------------------------------------


def test_caidat_maycon_bat_is_ascii_and_fixes_teammate_cmd_syntax_bugs():
    """Reproduces and guards against both Windows 10 AMD64 acceptance failures:
    - Unescaped '&' in echo lines -> "'Quan' is not recognized"
    - Unescaped ')' inside parenthesized if (...) blocks -> ". was unexpected at this time."
    """
    raw = (ROOT / 'packaging' / 'CaiDat_MayCon.bat').read_bytes()
    assert all(b < 128 for b in raw), 'CaiDat_MayCon.bat must stay pure ASCII for cmd.exe'
    text = raw.decode('ascii')
    lines = text.splitlines()

    # Check every echo line: any '&' outside quotes must be escaped as '^&'.
    for lineno, line in enumerate(lines, start=1):
        stripped = line.lstrip()
        if stripped.lower().startswith('echo '):
            body = stripped[5:]
            # Walk characters outside double quotes; bare '&' without preceding '^' is a cmd.exe command separator.
            in_quote = False
            for idx, ch in enumerate(body):
                if ch == '"':
                    in_quote = not in_quote
                elif ch == '&' and not in_quote:
                    assert idx > 0 and body[idx - 1] == '^', (
                        f'Unescaped & on line {lineno} of CaiDat_MayCon.bat: {line!r}'
                    )

    # Check parenthesized if (...) blocks: no unescaped ')' may appear in echo statements inside them.
    paren_depth = 0
    for lineno, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.lower().startswith('rem ') or stripped.startswith('::'):
            continue
        if stripped.startswith(')'):
            paren_depth = max(0, paren_depth - 1)
            if stripped.endswith('('):
                paren_depth += 1
            continue
        if paren_depth > 0 and stripped.lower().startswith('echo '):
            body = stripped[5:]
            for idx, ch in enumerate(body):
                if ch == ')':
                    assert idx > 0 and body[idx - 1] == '^', (
                        f'Unescaped ) inside if (...) block on line {lineno}: {line!r}'
                    )
        if stripped.endswith('('):
            paren_depth += 1
    assert paren_depth == 0, 'Unbalanced parenthesized blocks in CaiDat_MayCon.bat'

    # Required guided fallback behaviors
    assert 'Cai Dat ^& Quan Ly May Con' in text
    assert '-UseVersionedRelease' in text
    assert 'health-check' in text
    assert 'maintenance' in text
    assert '-Mode Uninstall' in text


# ---------------------------------------------------------------------------
# 2. Bundled Browser Extension & /kids/ installer distribution
# ---------------------------------------------------------------------------


def test_build_extension_zip_is_deterministic_and_excludes_tests():
    data1 = binding_service.build_extension_zip()
    data2 = binding_service.build_extension_zip()
    assert data1 is not None and data2 is not None
    assert data1 == data2, 'Extension ZIP should be deterministic for stable SHA-256 checksums'

    with zipfile.ZipFile(io.BytesIO(data1), 'r') as zf:
        names = zf.namelist()
    assert 'OGK-Browser-Extension/manifest.json' in names
    assert 'OGK-Browser-Extension/worker.js' in names
    assert 'OGK-Browser-Extension/blocked.html' in names
    assert 'OGK-Browser-Extension/connect.js' in names
    assert any(n.startswith('OGK-Browser-Extension/icons/') for n in names)
    assert not any('/tests/' in n or '.test.' in n for n in names)


def test_kids_endpoints_serve_extension_zip_and_exe_installer_with_sha256(tmp_path, monkeypatch):
    # Stage both a fake OGK-Agent-Setup-x64.exe and OGK-Agent-Windows.zip in an isolated package dir.
    pkg_dir = tmp_path / 'packages'
    pkg_dir.mkdir()
    fake_exe = b'MZ-fake-inno-setup-installer-x64'
    fake_zip = b'PK\x03\x04fake-agent-zip-fallback'
    exe_path = pkg_dir / 'OGK-Agent-Setup-x64.exe'
    zip_path = pkg_dir / 'OGK-Agent-Windows.zip'
    exe_path.write_bytes(fake_exe)
    zip_path.write_bytes(fake_zip)
    monkeypatch.setenv('MMT_AGENT_INSTALLER_EXE_PATH', str(exe_path))
    monkeypatch.setenv('MMT_AGENT_PACKAGE_PATH', str(zip_path))
    monkeypatch.delenv('MMT_PUBLIC_TRUST_DIR', raising=False)
    monkeypatch.delenv('MMT_TLS_CERT', raising=False)

    client = TestClient(app)

    # 1. /kids/agent-setup.exe serves the staged graphical installer
    r_exe = client.get('/kids/agent-setup.exe')
    assert r_exe.status_code == 200
    assert r_exe.content == fake_exe
    assert 'OGK-Agent-Setup-x64.exe' in r_exe.headers.get('content-disposition', '')
    assert 'no-store' in (r_exe.headers.get('cache-control') or '')

    # 2. /kids/extension.zip serves the bundled browser extension ZIP
    r_ext = client.get('/kids/extension.zip')
    assert r_ext.status_code == 200
    assert 'OGK-Browser-Extension.zip' in r_ext.headers.get('content-disposition', '')
    with zipfile.ZipFile(io.BytesIO(r_ext.content), 'r') as zf:
        assert 'OGK-Browser-Extension/manifest.json' in zf.namelist()

    # 3. /kids/SHA256SUMS.txt includes .exe, .zip fallback, and extension.zip hashes
    r_sums = client.get('/kids/SHA256SUMS.txt')
    assert r_sums.status_code == 200
    sums_text = r_sums.text
    assert f'{hashlib.sha256(fake_exe).hexdigest()}  OGK-Agent-Setup-x64.exe' in sums_text
    assert f'{hashlib.sha256(fake_zip).hexdigest()}  OGK-Agent-Windows.zip' in sums_text
    assert f'{hashlib.sha256(r_ext.content).hexdigest()}  OGK-Browser-Extension.zip' in sums_text

    # 4. /kids/ HTML promotes graphical .exe primary download and includes ZIP fallback + extension ZIP
    r_html = client.get('/kids/')
    assert r_html.status_code == 200
    assert '/kids/agent-setup.exe' in r_html.text
    assert '/kids/agent-windows.zip' in r_html.text
    assert '/kids/extension.zip' in r_html.text

    # 5. When no .exe is staged, /kids/agent-setup.exe fails cleanly with 404
    exe_path.unlink()
    r_missing = client.get('/kids/agent-setup.exe')
    assert r_missing.status_code == 404


def test_mt01_kids_downloads_support_head_range_resumption_and_skip_unnecessary_hashing(tmp_path, monkeypatch):
    """MT-01 regression: /kids/ download endpoints must accept HEAD (200 + Content-Length),
    support HTTP 206 Partial Content range requests cleanly, and avoid synchronous full-file
    SHA-256 hashing on the binary download path."""
    from backend.app.main import app as main_app
    from backend.app.services import binding
    from backend.scripts import setup_server
    state_dir = tmp_path / 'server-mt01'
    setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1'],
        port=8008,
        password_provider=lambda: 'Mt01Download#2026',
    )
    exe_path = tmp_path / 'OGK-Agent-Setup-x64.exe'
    payload = b'MZ' + bytes(range(256)) * 512  # 131074 bytes
    exe_path.write_bytes(payload)
    zip_path = tmp_path / 'OGK-Agent-Windows.zip'
    zip_payload = b'PK\x03\x04' + b'Z' * 8192
    zip_path.write_bytes(zip_payload)

    monkeypatch.setenv('MMT_PUBLIC_TRUST_DIR', str(state_dir / 'public-trust'))
    monkeypatch.setenv('MMT_AGENT_INSTALLER_EXE_PATH', str(exe_path))
    monkeypatch.setenv('MMT_AGENT_PACKAGE_PATH', str(zip_path))

    hash_calls = [0]
    orig_sha = binding._sha256_file
    def counting_sha(p):
        hash_calls[0] += 1
        return orig_sha(p)
    monkeypatch.setattr(binding, '_sha256_file', counting_sha)

    client = TestClient(main_app, base_url='https://127.0.0.1:8008')

    # HEAD on binary and trust endpoints returns 200 (never 405) with exact Content-Length & empty body.
    for path, exp_len in (
        ('/kids/agent-setup.exe', len(payload)),
        ('/kids/agent-windows.zip', len(zip_payload)),
    ):
        h = client.head(path)
        assert h.status_code == 200, path
        assert h.content == b''
        assert int(h.headers['content-length']) == exp_len
        assert h.headers.get('accept-ranges') == 'bytes'
        assert 'attachment' in (h.headers.get('content-disposition') or '')

    for path in ('/kids/', '/kids/public-trust.zip', '/kids/extension.zip', '/kids/SHA256SUMS.txt'):
        h = client.head(path)
        assert h.status_code == 200, path
        assert h.content == b''

    # Range request returns HTTP 206 with exact slice and Content-Range header.
    r_part = client.get('/kids/agent-setup.exe', headers={'Range': 'bytes=0-1023'})
    assert r_part.status_code == 206
    assert r_part.content == payload[:1024]
    assert r_part.headers.get('content-range') == f'bytes 0-1023/{len(payload)}'

    # Full binary GET downloads never trigger _sha256_file on the download path itself.
    before = hash_calls[0]
    r_full = client.get('/kids/agent-setup.exe')
    assert r_full.status_code == 200
    assert r_full.content == payload
    r_zip = client.get('/kids/agent-windows.zip')
    assert r_zip.status_code == 200
    assert r_zip.content == zip_payload
    assert hash_calls[0] == before, 'Binary download routes must not synchronously hash installers'


# ---------------------------------------------------------------------------
# 3. Browser Extension Setup Guide (agent/extension_guide.py)
# ---------------------------------------------------------------------------


def test_extension_guide_locates_extension_builds_portal_url_and_uses_design_tokens(tmp_path):
    ext_dir = extension_guide.find_bundled_extension_dir()
    assert ext_dir is not None and (ext_dir / 'manifest.json').is_file()

    # Prefers bundled extension/ folder when passed via extra_roots
    bundled_ext = tmp_path / 'bundle' / 'extension'
    bundled_ext.mkdir(parents=True)
    (bundled_ext / 'manifest.json').write_text('{"manifest_version": 3}', encoding='utf-8')
    (bundled_ext / 'worker.js').write_text('// worker', encoding='utf-8')
    assert extension_guide.find_bundled_extension_dir(extra_roots=[bundled_ext]) == bundled_ext.resolve()

    # Portal URL builder reads service.json and appends device_id cleanly
    data_dir = tmp_path / 'agent-data'
    data_dir.mkdir()
    (data_dir / 'service.json').write_text(
        json.dumps({'server_url': 'https://192.168.1.50:8008/api/v1', 'identity': {'device_id': 'dev-123'}}),
        encoding='utf-8',
    )
    assert extension_guide.build_child_portal_url(data_dir=data_dir) == (
        'https://192.168.1.50:8008/child/?device_id=dev-123'
    )
    (data_dir / 'service.json').write_text(
        json.dumps({'server_url': 'https://192.168.1.50:8008/api/v1', 'identity': {}}),
        encoding='utf-8',
    )
    assert extension_guide.build_child_portal_url(data_dir=data_dir) == 'https://192.168.1.50:8008/child/'

    # Zero hardcoded hex colors in extension_guide.py (design-system consistency)
    src = (ROOT / 'agent' / 'extension_guide.py').read_text(encoding='utf-8')
    assert re.findall(r'#[0-9A-Fa-f]{6}\b', src) == []

    # Wired into bundle_check and bundle_entry
    assert 'agent.extension_guide' in bundle_check.CORE_MODULES
    entry_src = (ROOT / 'agent' / 'bundle_entry.py').read_text(encoding='utf-8')
    assert "'extension-guide'" in entry_src


def test_extension_guide_tk_smoke_in_isolated_subprocess():
    code = (
        "import tkinter as tk\n"
        "from agent import extension_guide\n"
        "orig_mainloop = tk.Misc.mainloop\n"
        "def quick_loop(self, n=0):\n"
        "    self.update_idletasks()\n"
        "    assert 'Tiện ích' in self.title()\n"
        "    self.destroy()\n"
        "tk.Misc.mainloop = quick_loop\n"
        "try:\n"
        "    rc = extension_guide.launch_extension_guide(child_url='https://192.168.1.10:8008/child/?device_id=dev-1')\n"
        "except tk.TclError:\n"
        "    raise SystemExit(3)\n"
        "assert rc == 0\n"
    )
    proc = subprocess.run([sys.executable, '-c', code], cwd=str(ROOT), capture_output=True, text=True, timeout=20)
    if proc.returncode == 3:
        pytest.skip('No GUI display available for Tkinter smoke test')
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------------------
# 4. Headless Clean Uninstall & DNS Restoration Safety
# ---------------------------------------------------------------------------


def test_headless_uninstall_returns_exit_code_2_and_preserves_data_on_dns_restore_failure(tmp_path, monkeypatch):
    data_dir = tmp_path / 'agent-data'
    data_dir.mkdir()
    journal = data_dir / 'dns-settings-journal.json'
    journal.write_text('{"entries": [{"interface_index": 12}]}', encoding='utf-8')

    seen_services = []

    # Case 1: DNS restore fails -> must return exit code 2 and NEVER delete data_dir or journal!
    monkeypatch.setattr(
        maintenance_gui,
        'perform_clean_uninstall',
        lambda data_dir, service_name='OGKAgentService', remove_data=False: (
            seen_services.append(service_name)
            or {'dns': {'restored': False, 'reason': 'restore_failed'}, 'data_removed': False}
        ),
    )
    rc_fail = maintenance_gui.main([
        '--data-dir', str(data_dir), '--service-name', 'OGKCustomSvc',
        '--headless-uninstall', '--remove-data',
    ])
    assert rc_fail == 2
    assert journal.is_file()
    assert seen_services == ['OGKCustomSvc']

    # Case 2: DNS restore succeeds -> returns exit code 0
    monkeypatch.setattr(
        maintenance_gui,
        'perform_clean_uninstall',
        lambda data_dir, service_name='OGKAgentService', remove_data=False: {
            'dns': {'restored': True, 'reason': 'restored_from_journal'},
            'data_removed': False,
        },
    )
    rc_ok = maintenance_gui.main(['--data-dir', str(data_dir), '--headless-uninstall'])
    assert rc_ok == 0


def test_perform_clean_uninstall_honors_custom_service_name_without_touching_default_service(tmp_path, monkeypatch):
    """Real perform_clean_uninstall() must accept service_name and target ONLY that service."""
    from types import SimpleNamespace

    cmds = []
    monkeypatch.setattr(maintenance_gui, 'os', SimpleNamespace(name='nt', environ={}))
    data_dir = tmp_path / 'isolated-data'
    data_dir.mkdir()
    res = maintenance_gui.perform_clean_uninstall(
        data_dir=data_dir,
        install_root=tmp_path / 'nonexistent-root',
        service_name='OGKCustomTestSvc',
        remove_data=False,
        run_cmd=lambda cmd, **kw: (cmds.append(cmd) or SimpleNamespace(returncode=0, stdout='', stderr='')),
        shared_cert_paths=[],
    )
    assert ['sc.exe', 'stop', 'OGKCustomTestSvc'] in cmds
    assert ['sc.exe', 'delete', 'OGKCustomTestSvc'] in cmds
    assert not any('OGKAgentService' in str(c) for c in cmds)
    assert res['dns']['reason'] == 'no_pending_journal'


# ---------------------------------------------------------------------------
# 5. Inno Setup (.iss), PowerShell installer, and PyInstaller spec invariants
# ---------------------------------------------------------------------------


def test_inno_setup_installers_have_utf8_bom_vietnamese_ui_and_safe_lifecycle_hooks():
    agent_iss_path = ROOT / 'packaging' / 'installer-agent.iss'
    server_iss_path = ROOT / 'packaging' / 'installer-server.iss'

    for path in (agent_iss_path, server_iss_path):
        raw = path.read_bytes()
        assert raw.startswith(b'\xef\xbb\xbf'), f'{path.name} must carry UTF-8 BOM for Inno Setup 6'
        text = raw.decode('utf-8-sig')
        assert 'compiler:Default.isl' in text, f'{path.name} should use stock Default.isl + inline Vietnamese messages'
        assert 'DisableWelcomePage=no' in text
        assert 'WizardReady=' in text and 'ReadyLabel2b=' in text
        assert 'UninstallAppFullTitle=' in text
        assert 'AppId={{' in text
        assert 'UninstallDisplayName=' in text
        assert '[Icons]' in text
        assert '[Run]' in text
        assert '/Users/' not in text and 'C:\\Users\\' not in text, f'Hardcoded dev path in {path.name}'

    agent_iss = agent_iss_path.read_text(encoding='utf-8-sig')
    assert 'PrivilegesRequired=admin' in agent_iss
    assert 'DefaultDirName={autopf64}\\OGK-Agent' in agent_iss
    assert 'install-windows.ps1' in agent_iss
    assert '-UseVersionedRelease' in agent_iss
    assert '-Mode Uninstall -KeepInstallDir' in agent_iss
    assert 'ResultCode = 2' in agent_iss
    assert 'dns-settings-journal.json' in agent_iss
    assert 'extension-guide' in agent_iss
    assert 'maintenance' in agent_iss

    server_iss = server_iss_path.read_text(encoding='utf-8-sig')
    assert 'PrivilegesRequired=lowest' in server_iss
    assert 'DefaultDirName={localappdata}\\Programs\\OGK-Server' in server_iss
    assert 'OpenGuardKidsServer' in server_iss
    assert '{localappdata}\\OGK-Server' in server_iss
    assert 'OGK-Server.exe' in server_iss


def test_install_windows_ps1_and_build_scripts_and_specs_preserve_phase4_invariants():
    # All packaging/*.ps1 must remain pure ASCII for Windows PowerShell 5.1
    for ps_path in sorted((ROOT / 'packaging').glob('*.ps1')):
        ps_path.read_text(encoding='utf-8').encode('ascii')

    install_ps1 = (ROOT / 'packaging' / 'install-windows.ps1').read_text(encoding='ascii')
    for required in (
        "'Uninstall'",
        '[switch]$DisableVersionedRelease',
        '[switch]$RemoveData',
        '[switch]$KeepInstallDir',
        '--headless-uninstall',
        "unins*.exe",
        "unins*.dat",
        "'scripts'",
        "'releases'",
        'active-release.txt',
        'Rolling back failed release directory',
        'dns-settings-journal.json',
        '[System.InvalidOperationException]',
        'already removed or marked for deletion',
        'Service $Name is not installed',
    ):
        assert required in install_ps1, f'Missing Phase 4 invariant in install-windows.ps1: {required}'
    assert 'Stop-Process' not in install_ps1
    assert 'taskkill' not in install_ps1

    for script_name in ('build-windows.ps1', 'build-server-windows.ps1'):
        txt = (ROOT / 'packaging' / script_name).read_text(encoding='ascii')
        assert '[WARN-NON-X64]' in txt
        assert 'ISCC.exe' in txt
        assert 'verified_amd64' in txt
        assert 'build-info.json' in txt

    agent_spec = (ROOT / 'packaging' / 'windows-agent.spec').read_text(encoding='utf-8')
    assert "'agent.extension_guide'" in agent_spec
    assert 'browser-extension' in agent_spec
    assert "'extension'" in agent_spec

    server_spec = (ROOT / 'packaging' / 'windows-server.spec').read_text(encoding='utf-8')
    assert 'browser-extension' in server_spec


def test_phase8b1_inno_installers_use_branded_artwork_valid_vi_messages_and_upgrade_copy():
    """Phase 8B.1 regression: both Inno Setup installers bind original OGK BMP artwork,
    use valid Inno Setup 6 Vietnamese message keys (no StatusExtractingFiles), and
    distinguish fresh installation from in-place upgrades."""
    for filename, variant in (
        ('installer-server.iss', 'server'),
        ('installer-agent.iss', 'agent'),
    ):
        txt = (ROOT / 'packaging' / filename).read_text(encoding='utf-8')
        assert f'WizardImageFile=assets\\installer-{variant}-wizard.bmp' in txt
        assert f'WizardSmallImageFile=assets\\installer-{variant}-small.bmp' in txt
        assert 'StatusExtractFiles=' in txt
        assert 'StatusExtractingFiles=' not in txt
        assert 'UpgradeWelcomeTitle=' in txt
        assert 'procedure InitializeWizard();' in txt
        assert (ROOT / 'packaging/assets' / f'installer-{variant}-wizard.bmp').is_file()
        assert (ROOT / 'packaging/assets' / f'installer-{variant}-small.bmp').is_file()


def test_ux10_ux11_kids_arch_labeling_dual_arch_and_bundled_extension_guidance(tmp_path, monkeypatch):
    """UX-10 & UX-11 regression:
    - Never label an ARM64 installer as recommended for most Windows PCs.
    - Support accurate x64-only, arm64-only, and dual x64+arm64 downloads & SHA256SUMS.
    - Explain the initial self-signed LAN browser privacy warning securely.
    - Prefer the bundled C:\\Program Files\\OGK-Agent\\extension folder over unnecessary ZIP extraction."""
    from backend.app.main import app
    from backend.app.services import binding

    monkeypatch.delenv('MMT_PUBLIC_TRUST_DIR', raising=False)
    monkeypatch.delenv('MMT_TLS_CERT', raising=False)
    monkeypatch.delenv('MMT_AGENT_PACKAGE_PATH', raising=False)

    arm_exe = tmp_path / 'OGK-Agent-Setup-arm64.exe'
    x64_exe = tmp_path / 'OGK-Agent-Setup-x64.exe'
    arm_exe.write_bytes(b'MZ' + b'A' * 4096)
    x64_exe.write_bytes(b'MZ' + b'X' * 8192)

    client = TestClient(app)

    # 1. ARM64-only staged build: explicit ARM64 warning, never "recommended for most Windows PCs".
    monkeypatch.setenv('MMT_AGENT_INSTALLER_EXE_PATH', str(arm_exe))
    r_arm_html = client.get('/kids/')
    assert r_arm_html.status_code == 200
    assert 'Windows ARM64' in r_arm_html.text
    assert 'Khuyên dùng cho hầu hết máy tính Windows' not in r_arm_html.text
    assert 'không phải' in r_arm_html.text.lower()
    assert client.get('/kids/agent-setup-arm64.exe').status_code == 200
    assert client.get('/kids/agent-setup-x64.exe').status_code == 404

    # UX-10 checks: HTTPS warning explanation + bundled extension folder guidance.
    assert 'Vì sao trình duyệt hiện cảnh báo bảo mật' in r_arm_html.text
    assert 'Tin cậy chứng chỉ gia đình' in r_arm_html.text
    assert r'C:\Program Files\OGK-Agent\extension' in r_arm_html.text
    assert 'Tải tệp ZIP dự phòng' in r_arm_html.text

    # 2. x64-only staged build: explicitly labeled Windows 64-bit (x64) for Intel/AMD.
    monkeypatch.setenv('MMT_AGENT_INSTALLER_EXE_PATH', str(x64_exe))
    r_x64_html = client.get('/kids/')
    assert r_x64_html.status_code == 200
    assert 'Windows 64-bit (x64' in r_x64_html.text
    assert 'Intel/AMD' in r_x64_html.text
    assert client.get('/kids/agent-setup-x64.exe').status_code == 200
    assert client.get('/kids/agent-setup-arm64.exe').status_code == 404

    # 3. Dual x64 + ARM64 staged builds: both buttons, both routes, both SHA-256 hashes.
    monkeypatch.delenv('MMT_AGENT_INSTALLER_EXE_PATH', raising=False)
    monkeypatch.setattr(binding, '_candidate_installer_exe_paths', lambda: [x64_exe, arm_exe])
    r_dual_html = client.get('/kids/')
    assert r_dual_html.status_code == 200
    assert '/kids/agent-setup.exe' in r_dual_html.text
    assert '/kids/agent-setup-arm64.exe' in r_dual_html.text
    assert 'Windows 64-bit (x64' in r_dual_html.text
    assert 'Windows ARM64' in r_dual_html.text
    assert client.get('/kids/agent-setup-x64.exe').content == x64_exe.read_bytes()
    assert client.get('/kids/agent-setup-arm64.exe').content == arm_exe.read_bytes()
    sums = client.get('/kids/SHA256SUMS.txt').text
    assert 'OGK-Agent-Setup-x64.exe' in sums
    assert 'OGK-Agent-Setup-arm64.exe' in sums


