"""Phase 5A Step 4 regression tests: DNS uninstall restoration (P5-P1-02),
clean Windows Server/Agent build dependencies (P5-P1-05), installation/upgrade/
uninstall lifecycle (P5-P2-05), and native Child Tray request ordering."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agent import child_tray, dns_settings, maintenance_gui, setup_wizard
from backend import server_entry


REPO_ROOT = Path(__file__).resolve().parents[2]


class _MemoryJournal:
    def __init__(self):
        self.data = None

    def read(self):
        return self.data

    def write(self, snapshot):
        self.data = snapshot

    def clear(self):
        self.data = None


class _FakeDnsDriver:
    def __init__(self, snapshot, *, fail_restore: bool = False):
        self._snapshot = snapshot
        self.fail_restore = fail_restore
        self.enabled = []
        self.restored = []
        self.configured_adapters = None

    def configure_adapter_identity(self, *, adapters=None):
        self.configured_adapters = adapters

    def snapshot(self):
        return self._snapshot

    def enable(self, snapshot, *, ipv6_enabled=False):
        self.enabled.append((snapshot, ipv6_enabled))

    def restore(self, snapshot):
        if self.fail_restore:
            raise RuntimeError('simulated netsh/powershell DNS restore failure')
        self.restored.append(snapshot)


def test_p5_p1_02_mirrored_dns_journal_writes_clears_and_preserves_on_failure(tmp_path):
    """P5-P1-02: MirroredDnsJournal mirrors SQLite DNS/DoH state to atomic JSON,
    preserves both copies when restore fails, and clears both only after restore succeeds."""
    mirror_path = tmp_path / 'dns-settings-journal.json'
    primary = _MemoryJournal()
    journal = dns_settings.MirroredDnsJournal(primary, mirror_path)
    original_snapshot = {
        'adapters': [
            {
                'index': 12,
                'family': 'IPv4',
                'servers': [],
                'guid': '{11111111-2222-3333-4444-555555555555}',
                'name': 'Ethernet',
            },
            {
                'index': 12,
                'family': 'IPv6',
                'servers': ['2001:4860:4860::8888'],
                'guid': '{11111111-2222-3333-4444-555555555555}',
                'name': 'Ethernet',
            },
        ],
        'policies': [
            {'present': False},
            {'present': True, 'type': 1, 'value': 'automatic'},
        ],
    }

    driver = _FakeDnsDriver(original_snapshot, fail_restore=True)
    tx = dns_settings.SettingsTransaction(driver, journal)
    tx.apply(ipv6_enabled=True)

    assert primary.read() == original_snapshot
    assert mirror_path.is_file()
    raw_text = mirror_path.read_text(encoding='utf-8')
    assert json.loads(raw_text) == original_snapshot
    assert 'token' not in raw_text.lower()
    assert len(driver.enabled) == 1 and driver.enabled[0][1] is True

    # Failed restore MUST preserve both primary SQLite journal and JSON mirror.
    with pytest.raises(RuntimeError, match='DNS restore failure'):
        tx.restore()
    assert primary.read() == original_snapshot
    assert mirror_path.is_file()

    # Succeeding restore clears both journals.
    driver.fail_restore = False
    tx.restore()
    assert primary.read() is None
    assert not mirror_path.exists()


def test_p5_p1_02_uninstall_restores_dhcp_static_ipv4_ipv6_and_doh_across_ifindex_shift(tmp_path):
    """P5-P1-02: Uninstall reads dns-settings-journal.json, passes saved adapter identity
    for reboot InterfaceIndex shifts, restores DHCP & static IPv4/IPv6 + DoH, then clears journal."""
    journal_path = tmp_path / 'dns-settings-journal.json'
    saved_adapters = [
        {'index': 12, 'guid': '{aaaa-bbbb}', 'name': 'Ethernet'},
        {'index': 14, 'guid': '{cccc-dddd}', 'name': 'Wi-Fi'},
    ]
    (tmp_path / 'service.json').write_text(
        json.dumps({'interface_indexes': [12, 14], 'interface_adapters': saved_adapters}),
        encoding='utf-8',
    )
    snapshot = {
        'adapters': [
            {'index': 12, 'family': 'IPv4', 'servers': [], 'guid': '{aaaa-bbbb}', 'name': 'Ethernet'},
            {'index': 14, 'family': 'IPv4', 'servers': ['8.8.8.8', '1.1.1.1'], 'guid': '{cccc-dddd}', 'name': 'Wi-Fi'},
            {'index': 14, 'family': 'IPv6', 'servers': ['2001:4860:4860::8888'], 'guid': '{cccc-dddd}', 'name': 'Wi-Fi'},
        ],
        'policies': [
            {'present': False},
            {'present': True, 'type': 1, 'value': 'secure'},
        ],
    }
    journal_path.write_text(json.dumps(snapshot), encoding='utf-8')

    created_drivers = []

    def _factory(indexes):
        drv = _FakeDnsDriver(snapshot)
        drv.indexes = list(indexes)
        created_drivers.append(drv)
        return drv

    result = maintenance_gui.restore_dns_settings_for_uninstall(tmp_path, driver_factory=_factory)

    assert result['restored'] is True
    assert result['reason'] == 'restored_from_journal'
    assert result['interfaces'] == [12, 14]
    assert len(created_drivers) == 1
    assert created_drivers[0].configured_adapters == saved_adapters
    assert created_drivers[0].restored == [snapshot]
    assert not journal_path.exists()


def test_p5_p1_02_uninstall_preserves_journal_and_exits_2_when_restore_fails(tmp_path, monkeypatch):
    """P5-P1-02: If DNS restore fails during uninstall, journal and ProgramData are preserved
    and headless uninstall returns exit code 2 (never silent success)."""
    journal_path = tmp_path / 'dns-settings-journal.json'
    journal_path.write_text(
        json.dumps({'adapters': [{'index': 7, 'family': 'IPv4', 'servers': []}], 'policies': [{'present': False}, {'present': False}]}),
        encoding='utf-8',
    )

    def _failing_factory(_indexes):
        return _FakeDnsDriver({}, fail_restore=True)

    def _fake_cmd(cmd, **_kw):
        return subprocess.CompletedProcess(cmd, 0, stdout='ok', stderr='')

    summary = maintenance_gui.perform_clean_uninstall(
        service_name='OGKAgentService',
        install_root=tmp_path / 'install',
        data_dir=tmp_path,
        remove_data=True,
        run_cmd=_fake_cmd,
        driver_factory=_failing_factory,
        shared_cert_paths=[],
    )
    assert summary['dns']['restored'] is False
    assert summary['dns']['reason'] == 'restore_failed'
    assert 'data_removed' not in summary['actions']
    assert tmp_path.is_dir()
    assert journal_path.is_file()

    # Headless uninstall CLI must propagate exit code 2 when DNS restore fails.
    monkeypatch.setattr(maintenance_gui, 'perform_clean_uninstall', lambda **_kw: summary)
    exit_code = maintenance_gui.main([
        '--headless-uninstall',
        '--service-name', 'OGKAgentService',
        '--data-dir', str(tmp_path),
        '--remove-data',
    ])
    assert exit_code == 2


def test_p5_p1_02_uninstall_loopback_fallback_resets_stuck_loopback_without_journal(tmp_path):
    """P5-P1-02: When no journal file exists (legacy/interrupted install), uninstall probes
    live adapters for stuck 127.0.0.1 / ::1 and resets only those loopback entries to DHCP + clears DoH."""
    (tmp_path / 'service.json').write_text(
        json.dumps({'interface_indexes': [9]}),
        encoding='utf-8',
    )
    live_snapshot = {
        'adapters': [
            {'index': 9, 'family': 'IPv4', 'servers': ['127.0.0.1'], 'guid': '{eth-9}', 'name': 'Ethernet'},
            {'index': 9, 'family': 'IPv6', 'servers': ['::1'], 'guid': '{eth-9}', 'name': 'Ethernet'},
            {'index': 15, 'family': 'IPv4', 'servers': ['1.1.1.1'], 'guid': '{other-15}', 'name': 'Other'},
        ],
        'policies': [
            {'present': True, 'type': 1, 'value': 'off'},
            {'present': True, 'type': 1, 'value': 'automatic'},
        ],
    }

    created_drivers = []

    def _factory(indexes):
        assert indexes == [9]
        drv = _FakeDnsDriver(live_snapshot)
        created_drivers.append(drv)
        return drv

    result = maintenance_gui.restore_dns_settings_for_uninstall(tmp_path, driver_factory=_factory)
    assert result['restored'] is True
    assert result['reason'] == 'loopback_fallback_restored'
    assert result['loopback_detected'] is True
    assert result['interfaces'] == [9]
    assert len(created_drivers) == 1
    assert len(created_drivers[0].restored) == 1
    restored = created_drivers[0].restored[0]
    # Only the two loopback entries (index 9 IPv4 & IPv6) are reset to DHCP (servers=[]).
    assert len(restored['adapters']) == 2
    assert all(a['index'] == 9 and a['servers'] == [] for a in restored['adapters'])
    # Only forced DoH='off' is cleared; pre-existing 'automatic' is untouched.
    assert restored['policies'] == [
        {'present': False},
        {'present': True, 'type': 1, 'value': 'automatic'},
    ]


def test_p5_p1_02_service_cli_wires_mirrored_dns_journal():
    """Verify agent/service_cli.py wires MirroredDnsJournal for both active service and wipe restore."""
    src = (REPO_ROOT / 'agent' / 'service_cli.py').read_text(encoding='utf-8')
    assert src.count('MirroredDnsJournal(') >= 2
    assert 'dns-settings-journal.json' in src


def test_p5_p1_05_server_clean_build_dependencies_spec_and_self_check():
    """P5-P1-05: Server requirements include win32 pywin32, spec drops unused dnspython,
    build script waits for GUI self-check exit code, and self-check verifies vi-datetime.js & worker.js."""
    backend_in = (REPO_ROOT / 'requirements' / 'backend.in').read_text(encoding='utf-8')
    backend_txt = (REPO_ROOT / 'requirements' / 'backend.txt').read_text(encoding='utf-8')
    assert 'pywin32==' in backend_in and 'win32' in backend_in
    assert 'pywin32==' in backend_txt and 'win32' in backend_txt

    server_spec = (REPO_ROOT / 'packaging' / 'windows-server.spec').read_text(encoding='utf-8')
    assert "'dns'" not in server_spec
    assert '"dns"' not in server_spec

    build_ps1 = (REPO_ROOT / 'packaging' / 'build-server-windows.ps1').read_text(encoding='utf-8')
    build_ps1.encode('ascii')
    assert 'Start-Process -FilePath $serverExe' in build_ps1
    assert '-Wait -PassThru' in build_ps1
    assert 'Refusing to package runtime/secret files' in build_ps1

    # Live check of server_entry self-check against repo assets (verifies vi-datetime.js & browser-extension/worker.js)
    # and ensures self-check does not create backend/app.db.
    report = server_entry.run_server_self_check(check_tk=False)
    assert report['argon2'] == 'ok'
    assert report['psl'] == 'ok'
    assert 'assets' in report['assets_verified']
    assert 'parent_app' in report['assets_verified']
    assert 'child_app' in report['assets_verified']
    assert 'TemporaryDirectory' in (REPO_ROOT / 'backend' / 'server_entry.py').read_text(encoding='utf-8')


def test_p5_p2_05_resolve_active_agent_exe_honors_pointer_and_blocks_traversal(tmp_path):
    """P5-P2-05: resolve_active_agent_exe follows active-release.txt strictly inside protected_root."""
    root = tmp_path / 'OGK-Agent'
    release_dir = root / 'releases' / '20261229-120000'
    release_dir.mkdir(parents=True)
    root_exe = root / 'OGK-Agent.exe'
    rel_exe = release_dir / 'OGK-Agent.exe'
    root_exe.write_bytes(b'root')
    rel_exe.write_bytes(b'rel')

    # Valid pointer inside protected_root -> returns versioned executable.
    (root / 'active-release.txt').write_text(str(rel_exe) + '\n', encoding='utf-8')
    assert setup_wizard.resolve_active_agent_exe(root) == rel_exe.resolve()

    # Path traversal outside protected_root -> rejected, falls back to root exe.
    outside_exe = tmp_path / 'outside' / 'OGK-Agent.exe'
    outside_exe.parent.mkdir(parents=True)
    outside_exe.write_bytes(b'evil')
    (root / 'active-release.txt').write_text(str(outside_exe), encoding='utf-8')
    assert setup_wizard.resolve_active_agent_exe(root) == root_exe

    # Missing pointer target -> falls back to root exe.
    (root / 'active-release.txt').write_text(str(root / 'releases' / 'gone' / 'OGK-Agent.exe'), encoding='utf-8')
    assert setup_wizard.resolve_active_agent_exe(root) == root_exe


def test_p5_p2_05_install_and_start_service_handles_existing_service_and_1073(tmp_path, monkeypatch):
    """P5-P2-05: Setup wizard handles existing OGKAgentService and ERROR_SERVICE_EXISTS (1073)
    by stopping and updating the service cleanly instead of failing."""
    root = tmp_path / 'OGK-Agent'
    root.mkdir()
    exe = root / 'OGK-Agent.exe'
    exe.write_bytes(b'fake')
    monkeypatch.setattr(setup_wizard, '_is_windows', lambda: True)

    # Case 1: sc.exe query reports service already exists (rc=0) -> stop + update + start.
    calls_existing = []

    def _fake_run_existing(cmd, **_kw):
        calls_existing.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout='RUNNING', stderr='')

    setup_wizard.install_and_start_windows_service(exe, protected_root=root, run_cmd=_fake_run_existing)
    assert any(c[:2] == ['sc.exe', 'query'] for c in calls_existing)
    assert any('--startup' in c and 'update' in c for c in calls_existing)
    assert not any('--startup' in c and 'install' in c for c in calls_existing)
    assert any(c[-1] == 'start' for c in calls_existing)

    # Case 2: sc.exe query says 1060 (absent), but install races with ERROR_SERVICE_EXISTS (1073).
    calls_race = []

    def _fake_run_race(cmd, **_kw):
        calls_race.append(cmd)
        if cmd[:2] == ['sc.exe', 'query']:
            return subprocess.CompletedProcess(cmd, 1060, stdout='', stderr='does not exist')
        if '--startup' in cmd and 'install' in cmd:
            return subprocess.CompletedProcess(
                cmd, 1, stdout='', stderr='(1073, "CreateService", "The specified service already exists.")'
            )
        return subprocess.CompletedProcess(cmd, 0, stdout='ok', stderr='')

    setup_wizard.install_and_start_windows_service(exe, protected_root=root, run_cmd=_fake_run_race)
    assert any('--startup' in c and 'install' in c for c in calls_race)
    assert any('--startup' in c and 'update' in c for c in calls_race)
    assert any(c[-1] == 'start' for c in calls_race)


def test_p5_p2_05_packaging_scripts_preserve_uninstaller_shortcuts_and_exit_codes():
    """P5-P2-05: Verify update-windows.ps1, install-windows.ps1, CaiDat_MayCon.bat,
    installer-agent.iss, and KhoiDong_ChaMe.bat lifecycle guards."""
    update_ps1 = (REPO_ROOT / 'packaging' / 'update-windows.ps1').read_text(encoding='utf-8')
    update_ps1.encode('ascii')
    assert "/XF 'unins*.exe' 'unins*.dat' 'active-release.txt'" in update_ps1
    assert "/XD 'scripts' 'releases'" in update_ps1
    assert 'active-release.txt' in update_ps1

    install_ps1 = (REPO_ROOT / 'packaging' / 'install-windows.ps1').read_text(encoding='utf-8')
    install_ps1.encode('ascii')
    assert 'Sync-StartMenuShortcuts' in install_ps1
    assert 'Stop-Process' not in install_ps1
    assert 'taskkill' not in install_ps1.lower()

    bat = (REPO_ROOT / 'packaging' / 'CaiDat_MayCon.bat').read_text(encoding='utf-8')
    assert ':RESOLVE_ACTIVE_EXE' in bat
    assert 'active-release.txt' in bat
    assert 'if "%UN_RC%"=="2"' in bat
    assert 'else if not "%UN_RC%"=="0"' in bat

    iss_bytes = (REPO_ROOT / 'packaging' / 'installer-agent.iss').read_bytes()
    assert iss_bytes.startswith(b'\xef\xbb\xbf')
    iss_text = iss_bytes.decode('utf-8-sig')
    assert 'ResultCode = 2' in iss_text
    assert 'DnsRestoreWarning' in iss_text
    assert 'UninstallCleanupWarning' in iss_text

    server_bat = (REPO_ROOT / 'KhoiDong_ChaMe.bat').read_text(encoding='utf-8')
    assert 'Python 3.13' in server_bat


def test_child_tray_formats_requests_newest_first():
    """Native Child Tray request history displays newest requests first (consistent with Web)."""
    backend_newest_first = [
        {'created_at': '2026-12-29T10:30:00Z', 'status': 'pending', 'reason': 'Moi nhat', 'feedback': ''},
        {'created_at': '2026-12-29T09:15:00Z', 'status': 'approved', 'reason': 'Giua', 'feedback': 'Dong y'},
        {'created_at': '2026-12-29T08:00:00Z', 'status': 'denied', 'reason': 'Cu nhat', 'feedback': 'Tu choi'},
    ]
    formatted = child_tray._format_request_transparency_rows(backend_newest_first, 'Asia/Ho_Chi_Minh')
    assert [row[2] for row in formatted] == ['Moi nhat', 'Giua', 'Cu nhat']
    assert formatted[0][1] == child_tray._REQUEST_STATUSES['pending']
    assert formatted[1][1] == child_tray._REQUEST_STATUSES['approved']
    assert formatted[2][1] == child_tray._REQUEST_STATUSES['denied']

    mixed = [
        {'created_at': 1766995200000, 'status': 'denied', 'reason': 'Old epoch ms', 'feedback': ''},
        {'created_at': '2026-12-29T12:00:00Z', 'status': 'pending', 'reason': 'Newest ISO', 'feedback': ''},
        {'created_at': 1766998800, 'status': 'approved', 'reason': 'Mid epoch s', 'feedback': 'OK'},
    ]
    formatted_mixed = child_tray._format_request_transparency_rows(mixed, 'Asia/Ho_Chi_Minh')
    assert [row[2] for row in formatted_mixed] == ['Newest ISO', 'Mid epoch s', 'Old epoch ms']
