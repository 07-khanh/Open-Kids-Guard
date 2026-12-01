"""Parent-controlled recovery consumed by SYSTEM, never a child IPC endpoint."""
from datetime import datetime
import argparse
import ctypes
import hashlib
import json
import os
import sys
from pathlib import Path
from uuid import UUID, uuid4
from shared.contracts.events import SecurityEvent
from shared.contracts.policy import SignedPolicyEnvelope, verify_policy, policy_signing_bytes
from shared.quota_period import advance
from agent.local_cache import QueuePressure


def recover(cache, clock, config, keys, request):
    if cache.get('wiped'):
        raise ValueError('wiped installation requires enrollment')
    request_digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    if cache.get('local_recovery_request') == request_digest:
        return
    instant = datetime.fromisoformat(request['trusted_time'].replace('Z', '+00:00'))
    if instant.tzinfo is None:
        raise ValueError('aware trusted time required')
    old = SignedPolicyEnvelope.model_validate(cache.get('policy'))
    envelope = SignedPolicyEnvelope.model_validate(request.get('policy', old.model_dump(mode='json')))
    identity = config['identity']
    # Recovery cannot renew an expired signed policy. A new envelope must be
    # provisioned by the parent server to resume restrictions after seven days.
    verification_time = instant if 'policy' in request else old.policy.issued_at
    policy = verify_policy(envelope, keys, now=verification_time,
        expected_parent_id=UUID(identity['parent_id']), expected_child_id=UUID(identity['child_id']),
        expected_device_id=UUID(identity['device_id']), minimum_version=old.policy.policy_version)
    if policy.policy_version == old.policy.policy_version and policy_signing_bytes(policy) != policy_signing_bytes(old.policy):
        raise ValueError('conflicting policy version')
    state = cache.get('counter')
    if instant < datetime.fromisoformat(state['trusted_time']):
        raise ValueError('recovery time cannot move backwards')
    # Explicit recovery carries consumption into the current high-water date,
    # never clears quota, grants, outbox or replay protection.
    reset = advance(None, instant, policy.timezone)
    reset['day'] = max(reset['day'], state['period'])
    state.update(trusted_time=instant.isoformat(), period=reset['day'], reset_state=reset)
    clock.reconcile(instant)
    cache.put_many({'counter': state, 'policy': envelope.model_dump(mode='json'),
                    'local_recovery_boot': clock.boot_id, 'quota': None,
                    'local_recovery_request': request_digest, 'local_recovery_notice': True})
    event = SecurityEvent(security_event_id=uuid4(), ts=instant,
        device_id=identity['device_id'], child_id=identity['child_id'], policy_id=policy.policy_id,
        type='local_recovery', reason_code='parent_local_recovery')
    cache.maintain(instant)
    try:
        cache.enqueue('security', event.model_dump(mode='json'), event.security_event_id)
    except QueuePressure:
        pass  # persistent collection-gap evidence already records failed admission


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='OGK-Agent recover' if getattr(sys, 'frozen', False) else 'python -m agent.local_recovery',
        description='Stage parent recovery for the stopped Windows SYSTEM service',
    )
    parser.add_argument('--trusted-time', required=True, help='Parent-verified UTC ISO timestamp')
    parser.add_argument('--policy', type=Path, help='Fresh signed policy envelope, required to resume an expired policy')
    args = parser.parse_args(argv)
    if os.name != 'nt' or not ctypes.windll.shell32.IsUserAnAdmin():
        raise PermissionError('Recovery requires an elevated parent administrator on Windows')
    import win32service
    import win32serviceutil
    if win32serviceutil.QueryServiceStatus('OGKAgentService')[1] != win32service.SERVICE_STOPPED:
        raise RuntimeError('Stop OGKAgentService before staging recovery')
    instant = datetime.fromisoformat(args.trusted_time.replace('Z', '+00:00'))
    if instant.tzinfo is None:
        raise ValueError('aware trusted time required')
    from agent.service_platform import data_directory
    from agent.platform_adapters import WindowsProtectedFiles
    directory = data_directory()
    # Only set ACLs here. DPAPI/cache decryption remains in SYSTEM.
    WindowsProtectedFiles(directory)
    request = {'trusted_time': instant.isoformat()}
    if args.policy:
        request['policy'] = SignedPolicyEnvelope.model_validate_json(args.policy.read_text(encoding='utf-8')).model_dump(mode='json')
    target = directory / 'parent-recovery.json'
    with target.open('x', encoding='utf-8') as stream:
        json.dump(request, stream)
        stream.flush()
        os.fsync(stream.fileno())
    print('Recovery staged. Start OGKAgentService as SYSTEM; consumption and queued records are preserved.')


if __name__ == '__main__':
    main()
