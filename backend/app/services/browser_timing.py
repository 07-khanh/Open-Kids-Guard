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
    for key in [key for key, (_, _, _, ts, deadline) in _pulses.items()
                if now - ts >= 10 or time.monotonic() >= deadline]:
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


def record(credential, domain, browser, now):
    global _cleaning
    with _lock:
        expire(now)
        # One entry per scoped capability, with a hard installation-wide bound.
        if len(_pulses) >= 1000 and credential.digest not in _pulses:
            del _pulses[min(_pulses, key=lambda key: _pulses[key][3])]
        _pulses[credential.digest] = (credential.device_id, domain, browser, now, time.monotonic() + 10)
        if not _cleaning:
            _cleaning = True
            threading.Thread(target=_cleanup, name='browser-host-expiry', daemon=True).start()


def current(db, device_id, browser, now):
    from ..core_models import ExtensionCredential
    with _lock:
        expire(now)
        candidates = sorted(((key, domain, ts) for key, (device, domain, executable, ts, _) in _pulses.items()
                            if device == device_id and executable == browser), key=lambda row: row[2], reverse=True)
        for key, domain, _ in candidates:
            credential = db.get(ExtensionCredential, key)
            if credential and credential.device_id == device_id and credential.expires > now:
                return domain
        return None
