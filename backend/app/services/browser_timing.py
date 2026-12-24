"""Ten-second in-memory hostname relay; never persist full browsing hosts."""
import threading
import time

_lock = threading.Lock()
_pulses = {}
_cleaning = False


def forget(device_ids):
    with _lock:
        for key in [key for key, value in _pulses.items() if value[0] in device_ids]:
            del _pulses[key]


def expire(now):
    for key in [key for key, value in _pulses.items()
                if now - value[3] >= 10 or time.monotonic() >= value[4]]:
        del _pulses[key]


def _cleanup():
    global _cleaning
    while True:
        time.sleep(1)
        with _lock:
            expire(time.time())
            if not _pulses:
                _cleaning = False
                return


def record(credential, domain, browser, now, *, navigation_enforcing=False, policy_version=None):
    global _cleaning
    with _lock:
        expire(now)
        # One entry per scoped capability, with a hard installation-wide bound.
        if len(_pulses) >= 1000 and credential.digest not in _pulses:
            del _pulses[min(_pulses, key=lambda key: _pulses[key][3])]
        _pulses[credential.digest] = (
            credential.device_id, domain, browser, now, time.monotonic() + 10,
            bool(navigation_enforcing), policy_version,
        )
        if not _cleaning:
            _cleaning = True
            threading.Thread(target=_cleanup, name='browser-host-expiry', daemon=True).start()


def current(db, device_id, browser, now):
    return current_state(db, device_id, browser, now)['domain']


def current_state(db, device_id, browser, now):
    from ..core_models import ExtensionCredential
    with _lock:
        expire(now)
        candidates = sorted(
            (
                (key, value[1], value[3], value[5], value[6])
                for key, value in _pulses.items()
                if value[0] == device_id and value[2] == browser
            ),
            key=lambda row: row[2],
            reverse=True,
        )
    # Release global _lock before querying SQLite.
    for key, domain, _, enforcing, policy_version in candidates:
        credential = db.get(ExtensionCredential, key)
        if credential and credential.device_id == device_id and credential.expires > now:
            return {
                'domain': domain,
                'navigation_enforcing': enforcing,
                'policy_version': policy_version,
            }
    return {'domain': None, 'navigation_enforcing': False, 'policy_version': None}
