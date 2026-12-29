"""Source runner and parent-controlled provisioning for OGK-Agent."""
import argparse
import asyncio
import base64
import json
import os
import signal
import sys
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agent.dns_proxy import Upstream
from agent.dns_settings import MirroredDnsJournal, SettingsTransaction, WindowsDNSDriver
from agent.local_cache import LocalCache, SQLiteJournal
from agent.loopback import CompanionBridge
from agent.platform_adapters import WindowsProtectedFiles, WindowsProcesses
from agent.secure_transport import SecureTransport
from agent.service_platform import (active_session, boot_clock, data_directory,
    issue_session, session_shell_ready, WindowsHandoff, launch_companion, stop_companion)
from agent.service_runtime import AgentService, SessionChanged
from agent.startup_diagnostics import record_runtime_event
from agent.time_enforcer import TimeEnforcer, TimePolicy, SessionObservation
from agent.trusted_clock import TrustedClock
from shared.contracts.policy import SignedPolicyEnvelope, verify_policy


class DevelopmentProtection:
    """Explicit env-provided wrapping key for diagnostics, never a DPAPI fallback."""
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o700)
        self.cipher = AESGCM(base64.b64decode(os.environ['OGK_DEVELOPMENT_KEY'], validate=True))

    def protect(self, value):
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, value, b'ogk-development-key')

    def unprotect(self, value):
        return self.cipher.decrypt(value[:12], value[12:], b'ogk-development-key')


def provision(cache, clock, config, keys, path):
    if cache.get('policy') or cache.get('wiped'):
        raise RuntimeError('already provisioned; no implicit reset or re-enrollment')
    value = json.loads(path.read_text(encoding='utf-8'))
    envelope = SignedPolicyEnvelope.model_validate(value['policy'])
    instant = datetime.fromisoformat(value['trusted_time'].replace('Z', '+00:00'))
    identity = config['identity']
    policy = verify_policy(envelope, keys, now=instant,
        expected_parent_id=UUID(identity['parent_id']), expected_child_id=UUID(identity['child_id']),
        expected_device_id=UUID(identity['device_id']), minimum_version=0)
    tokens = value['tokens']
    if any(str(tokens[k]) != identity[k] for k in ('device_id', 'child_id')):
        raise ValueError('token enrollment binding mismatch')
    if not all(isinstance(tokens.get(k), str) and len(tokens[k]) >= 32 for k in ('access_token', 'refresh_token')):
        raise ValueError('device credentials required')
    counter = TimeEnforcer.provision(TimePolicy(policy.daily_quotas.weekday_seconds,
        policy.daily_quotas.weekend_seconds, policy.weekly_schedule, policy.timezone),
        instant, monotonic=time.monotonic(), observation=SessionObservation(False, 300))
    cache.put_many({'tokens': tokens, 'policy': envelope.model_dump(mode='json'), 'counter': counter.state.dump()})
    clock.reconcile(instant)


def _is_windows():
    return os.name == 'nt'


def _is_frozen():
    return bool(getattr(sys, 'frozen', False))


def companion_interpreter(config, *, frozen=None):
    """Return companion Python interpreter for source launches, or None when frozen."""
    if _is_frozen() if frozen is None else frozen:
        return None
    interpreter = config.get('python_executable')
    if not isinstance(interpreter, str) or not interpreter.strip():
        raise ValueError('python_executable is required in service.json for source launches')
    path = Path(interpreter)
    if not path.is_file():
        raise FileNotFoundError(f'Configured python_executable not found: {path}')
    return str(path)


def companion_working_directory(*, frozen=None):
    if _is_frozen() if frozen is None else frozen:
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _cleanup_provision_file(path: Path) -> None:
    """Remove plaintext bootstrap.json once credentials are committed to DPAPI cache."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


async def run(config_path, *, directory=None, diagnostic=False, service_mode=False, tracker=None):
    def mark(stage):
        if tracker is not None:
            tracker.mark(stage)

    mark('startup_platform_check')
    directory = Path(directory) if directory else data_directory()
    if not _is_windows() and not diagnostic:
        raise OSError('native enforcement requires Windows; use --diagnostic elsewhere')
    mark('load_service_config')
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    mark('validate_trust')
    from agent.trust import validate_trust
    keys = validate_trust(config)
    mark('init_protection')
    protection = DevelopmentProtection(directory) if diagnostic else WindowsProtectedFiles(directory)
    mark('open_local_cache')
    cache = LocalCache(directory, protection)
    mark('init_trusted_clock')
    elapsed, boot_id = boot_clock()
    clock = TrustedClock(cache, elapsed=elapsed, boot_id=boot_id)
    recovery_path = directory / 'parent-recovery.json'
    if recovery_path.exists():
        mark('apply_local_recovery')
        from agent.local_recovery import recover
        recover(cache, clock, config, keys, json.loads(recovery_path.read_text(encoding='utf-8')))
        recovery_path.unlink()
    mark('init_secure_transport')
    try:
        mark('check_wipe_tombstone')
        if cache.get('wiped'):
            dns_journal = MirroredDnsJournal(SQLiteJournal(cache), directory / 'dns-settings-journal.json')
            if os.name == 'nt' and dns_journal.read() is not None:
                wipe_driver = WindowsDNSDriver(config['interface_indexes'])
                if hasattr(wipe_driver, 'configure_adapter_identity'):
                    wipe_driver.configure_adapter_identity(
                        adapters=cache.get('adapter_identity') or config.get('interface_adapters')
                    )
                await asyncio.to_thread(SettingsTransaction(wipe_driver, dns_journal).restore)
            tombstone = cache.get('wiped')
            if tombstone.get('wipe_token'):
                wipe_transport = SecureTransport(config['server_url'], cafile=config['ca_file'], pins=config['tls_pins'])
                try:
                    await wipe_transport.request('POST', 'commands/wipe-ack', token=tombstone['wipe_token'], json=tombstone['ack'])
                    tombstone.pop('wipe_token')
                    cache.put('wiped', tombstone)
                finally:
                    await wipe_transport.close()
            return
        if not cache.get('policy'):
            mark('provision_bootstrap')
            # SCM provisioning runs as SYSTEM, binding DPAPI to the service
            # account rather than to the installing administrator.
            provision_path = Path(config['provision_file'])
            provision(cache, clock, config, keys, provision_path)
            _cleanup_provision_file(provision_path)

        while True:
            if cache.get('wiped'):
                return
            handoff = process = bridge = transport = None
            try:
                transport = SecureTransport(config['server_url'], cafile=config['ca_file'], pins=config['tls_pins'])
                if diagnostic:
                    mark('init_diagnostic_session')
                    session = issue_session(1, 'S-1-5-21-1')
                    path = directory / 'diagnostic-session.json'
                    path.write_text(json.dumps({**session.model_dump(mode='json'), 'token': session.token.get_secret_value()}))
                    path.chmod(0o600)
                    print(f'Diagnostic companion: python -m agent.child_tray --diagnostic --handoff {path}')
                    check, processes, settings = lambda: True, lambda: [], None
                else:
                    mark('resolve_companion_interpreter')
                    interpreter = companion_interpreter(config)
                    mark('wait_active_session')
                    while True:
                        try:
                            session_id, sid = await asyncio.to_thread(active_session)
                        except RuntimeError:
                            await asyncio.sleep(1)  # pre-login: no observation/enforcement
                            continue
                        if not await asyncio.to_thread(session_shell_ready, session_id):
                            await asyncio.sleep(0.5)  # wait for user desktop shell before launching tray
                            continue
                        break
                    mark('create_session_handoff')
                    session = issue_session(session_id, sid)
                    handoff = WindowsHandoff(directory.parent / 'OGK-Agent-IPC' / str(session_id), session)
                    mark('launch_companion')
                    try:
                        process = await asyncio.to_thread(launch_companion, session_id, handoff.path,
                            working_directory=companion_working_directory(), python_executable=interpreter)
                    except Exception as exc:
                        try:
                            still_same = (await asyncio.to_thread(active_session)) == (session_id, sid)
                        except RuntimeError:
                            still_same = False
                        if not still_same:
                            raise SessionChanged('interactive session changed during companion launch') from exc
                        raise
                    mark('init_windows_adapters')
                    def check(expected_sid=sid, expected_session=session_id):
                        try:
                            return active_session() == (expected_session, expected_sid)
                        except RuntimeError:
                            return False
                    processes = WindowsProcesses(session_id)
                    dns_driver = WindowsDNSDriver(config['interface_indexes'])
                    if hasattr(dns_driver, 'configure_adapter_identity'):
                        saved_adapters = cache.get('adapter_identity') or config.get('interface_adapters')
                        def _persist_adapters(rows, _cache=cache):
                            if not _cache.get('wiped'):
                                _cache.put('adapter_identity', rows)
                        dns_driver.configure_adapter_identity(
                            adapters=saved_adapters,
                            on_resolved=_persist_adapters,
                        )
                    settings = SettingsTransaction(
                        dns_driver,
                        MirroredDnsJournal(SQLiteJournal(cache), directory / 'dns-settings-journal.json'),
                    )
                mark('init_companion_bridge')
                bridge = CompanionBridge(session)
                if handoff:
                    bridge.on_pickup = handoff.pickup
                mark('init_dns_upstream')
                upstream = Upstream(config['dns_upstream'])
                mark('init_agent_service')
                service = AgentService(cache=cache, clock=clock, transport=transport, identity=config['identity'], keys=keys,
                    bridge=bridge, processes=processes, dns_upstream=upstream,
                    settings=settings, dns_port=0 if diagnostic else 53, session_check=check,
                    startup_tracker=tracker)
                if not service_mode:
                    loop = asyncio.get_running_loop()
                    for signum in (signal.SIGINT, signal.SIGTERM):
                        try:
                            loop.add_signal_handler(signum, service.stop_event.set)
                        except NotImplementedError:
                            pass
                mark('run_agent_service')
                await service.run()
                return
            except SessionChanged:
                if diagnostic:
                    return
                record_runtime_event(directory, 'session_changed', reason='rotate_ipc_and_standby')
                # Interactive user logged off or switched users: clean up old session
                # credentials/companion in finally and return to pre-login standby.
                continue
            finally:
                if bridge:
                    bridge.stop()
                if handoff:
                    handoff.close()
                if process:
                    await asyncio.to_thread(stop_companion, process)
                if diagnostic:
                    (directory / 'diagnostic-session.json').unlink(missing_ok=True)
                if transport:
                    await transport.close()
    finally:
        cache.close()


def main():
    parser = argparse.ArgumentParser(description='Visible OGK-Agent service runner')
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--data-dir', type=Path)
    parser.add_argument('--diagnostic', action='store_true', help='No native lock/process enforcement; visible companion required')
    args = parser.parse_args()
    if os.name != 'nt':
        os.umask(0o077)
    try:
        asyncio.run(run(args.config, directory=args.data_dir, diagnostic=args.diagnostic))
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
