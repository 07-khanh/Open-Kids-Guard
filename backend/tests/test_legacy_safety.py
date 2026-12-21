"""Milestone 3 regressions; never touch real hosts, processes or desktop APIs."""
import ast
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from agent import blocker, kiosk_lock, tray_companion
from agent.anti_tamper.supervisor import AntiTamperSupervisor, verify_admin_password


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("password", ["", "admin123", "a-real-parent-password"])
def test_retired_local_auth_never_accepts_passwords_or_matching_old_hashes(password):
    assert not verify_admin_password(password, "")
    assert not verify_admin_password(password, hashlib.sha256(password.encode()).hexdigest())
    with pytest.raises(RuntimeError, match="retired"):
        AntiTamperSupervisor("agent_main.py")
    with pytest.raises(RuntimeError, match="retired"):
        kiosk_lock.show_kiosk_lock()
    assert not kiosk_lock.is_kiosk_active()


def test_no_universal_password_in_any_agent_python_module():
    for path in (ROOT / "agent").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "admin123" not in node.value, path


@pytest.mark.parametrize("target", [
    "tongdai111.vn", "help.tongdai111.vn", "https://WWW.TONGDAI111.VN./help",
    "schoolportal.edu.vn", "login.schoolportal.edu.vn",
])
def test_nt6_precedes_policy_and_direct_hosts_blocking(target, tmp_path, monkeypatch):
    hosts = tmp_path / "hosts"
    hosts.write_bytes(b"127.0.0.1 localhost\r\n")
    monkeypatch.setattr(blocker, "HOSTS_PATH", str(hosts))
    assert blocker.enforce_block_policy(target, "blocked by parent", "Parent")
    blocker.block_websites([target])
    assert hosts.read_bytes() == b"127.0.0.1 localhost\r\n"


@pytest.mark.parametrize("target", [
    "111.vn", "vietsi.net", "tongdai111.vn.evil.example", "nottongdai111.vn",
    "schoolportal.edu.vn.evil.example",
    "notschoolportal.edu.vn", "emergency-game.example",
    "wikipedia.org.evil.example", "khanacademy.org", "duolingo.com",
])
def test_lookalikes_and_ordinary_education_are_not_immutable_exemptions(target, tmp_path, monkeypatch):
    hosts = tmp_path / "hosts"
    hosts.write_text("")
    monkeypatch.setattr(blocker, "HOSTS_PATH", str(hosts))
    assert not blocker.enforce_block_policy(target, "explicit block", "Parent")
    blocker.block_websites([target])
    assert f"127.0.0.1 {target} {blocker.MMT_TAG}" in hosts.read_text()


def test_provisioned_school_and_rescue_domains_have_label_boundary_priority(tmp_path, monkeypatch):
    hosts = tmp_path / "hosts"
    hosts.write_text("")
    monkeypatch.setattr(blocker, "HOSTS_PATH", str(hosts))
    provisioned = dict(school_portals=("school.example",), emergency_domains=("rescue.example",))
    for domain in ("school.example", "login.school.example", "rescue.example"):
        assert blocker.enforce_block_policy(domain, "conflicting rule", "Parent", **provisioned)
        blocker.block_websites([domain], **provisioned)
    assert hosts.read_text() == ""
    assert not blocker.enforce_block_policy("rescue.example.evil.example", "block", "Parent", **provisioned)


@pytest.mark.parametrize("target", ["bad.example\n127.0.0.1 tongdai111.vn", "bad.example # MMT_BLOCK", "https://tongdai111.vn@evil.example", "https://[invalid"])
def test_invalid_hosts_targets_cannot_inject_entries(target, tmp_path, monkeypatch):
    hosts = tmp_path / "hosts"
    hosts.write_text("")
    monkeypatch.setattr(blocker, "HOSTS_PATH", str(hosts))
    blocker.block_websites([target])
    assert hosts.read_text() == ""


@pytest.mark.parametrize("selective", [False, True])
def test_cleanup_preserves_every_unowned_byte(selective, tmp_path, monkeypatch):
    hosts = tmp_path / "hosts"
    original = (
        b"# MMT PARENTAL CONTROL\r\n# END MMT BLOCK\r\n"
        b"# example of # MMT_BLOCK\r\n"
        b"127.0.0.1 localhost\r\n127.0.0.1 youtube.com\r\n"
        b"::1 www.youtube.com # local administrator\r\n"
        b"0.0.0.0 youtube.com # personal block\r\n"
        b"127.0.0.1 youtube.com # MMT_BLOCK_OTHER\r\n"
        b"127.0.0.1 youtube.com # mentions MMT_BLOCK\r\n"
        b"192.0.2.1 youtube.com # MMT_BLOCK\r\n"
        b"# non-UTF8 administrator comment: \xff\r\n\r\n"
    )
    owned = b"127.0.0.1 youtube.com # MMT_BLOCK\r\n::1 www.youtube.com # MMT_BLOCK\r\n"
    hosts.write_bytes(owned + original)
    monkeypatch.setattr(blocker, "HOSTS_PATH", str(hosts))
    cleanup = lambda: blocker.unblock_websites(["youtube.com"]) if selective else blocker.unblock_all_websites()
    cleanup()
    assert hosts.read_bytes() == original
    cleanup()
    assert hosts.read_bytes() == original


def test_existing_lookalike_hosts_entry_does_not_suppress_real_block(tmp_path, monkeypatch):
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 game.example.evil.example\n")
    monkeypatch.setattr(blocker, "HOSTS_PATH", str(hosts))
    blocker.block_websites(["game.example"])
    assert "127.0.0.1 game.example # MMT_BLOCK" in hosts.read_text()


def test_source_cleanup_launcher_works_outside_project_directory(tmp_path):
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 youtube.com\n::1 youtube.com # MMT_BLOCK\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
    env.update({"MMT_HOSTS_PATH": str(hosts), "PYTHONIOENCODING": "cp1252:strict"})
    result = subprocess.run([sys.executable, str(ROOT / "agent" / "blocker.py"), "--unblock-all"],
                            cwd=tmp_path, env=env, capture_output=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert hosts.read_text(encoding="utf-8") == "127.0.0.1 youtube.com\n"


def test_blocker_console_output_survives_strict_cp1252_stream(tmp_path, monkeypatch):
    import io
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 youtube.com\n", encoding="utf-8")
    monkeypatch.setattr(blocker, "HOSTS_PATH", str(hosts))
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", stream)
    assert not blocker.enforce_block_policy("game.example", "Bị chặn", "Phụ huynh")
    blocker.block_websites(["game.example"])
    assert "127.0.0.1 game.example # MMT_BLOCK" in hosts.read_text(encoding="utf-8")
    blocker.unblock_websites(["game.example"])
    assert blocker.MMT_TAG not in hosts.read_text(encoding="utf-8")
    blocker.block_websites(["other.example"])
    assert blocker.unblock_all_websites() is True
    stream.flush()
    remaining = hosts.read_text(encoding="utf-8")
    assert "127.0.0.1 youtube.com" in remaining
    assert blocker.MMT_TAG not in remaining
    assert buffer.getvalue()


def test_retired_widget_stops_synchronously_even_with_desktop_available(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(threading.Thread, "start", lambda _: pytest.fail("started hidden GUI thread"))
    with pytest.raises(RuntimeError, match="retired"):
        tray_companion.start_tray_companion()
    tray_companion.stop_tray_companion()


@pytest.mark.parametrize("module", [
    "agent.tray_companion",
    "agent.kiosk_lock",
    "agent.anti_tamper.supervisor",
    "agent.anti_tamper.windows_service",
    "agent.anti_tamper.systemd_service",
])
def test_retired_launchers_exit_unsuccessfully_without_waiting(module):
    result = subprocess.run([sys.executable, "-m", module], cwd=ROOT, capture_output=True, timeout=5)
    assert result.returncode != 0
    assert b"retired" in result.stderr


def test_retired_anti_tamper_service_scripts_cannot_generate_auto_restart_configs():
    from agent.anti_tamper import systemd_service, windows_service
    for fn in (
        windows_service.generate_windows_install_script,
        windows_service.install_windows_service,
        systemd_service.generate_service_file,
        systemd_service.install_systemd_daemon,
        systemd_service.uninstall_systemd_daemon,
    ):
        with pytest.raises(RuntimeError, match="retired"):
            fn()


def test_extension_pulse_remains_visibility_only():
    pulse = (ROOT / "browser-extension" / "pulse.js").read_text(encoding="utf-8")
    assert 'type: "pulse"' in pulse
    # Strip comments before checking executable DOM access.
    code = "\n".join(line for line in pulse.splitlines() if not line.lstrip().startswith("//"))
    assert "document.hidden" in code
    for inspection in ("document.title", "document.body", "querySelector", "innerText", "textContent", "location.", "fetch("):
        assert inspection not in code


def test_child_v1_html_stays_synced_with_child_index_html():
    index_bytes = (ROOT / "child-app" / "index.html").read_bytes()
    v1_bytes = (ROOT / "child-app" / "v1.html").read_bytes()
    assert v1_bytes == index_bytes
