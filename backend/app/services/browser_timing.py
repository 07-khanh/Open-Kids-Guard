"""In-memory hostname relay & extension enforcement liveness; never persist full hosts.

Domain attribution stays strictly bounded to 10 seconds so tab switches never
over-attribute browsing time. Extension navigation-enforcement liveness stays
valid for 45 seconds (covering the 30-second MV3 alarm window even when Chromium
suspends the service worker on New Tab pages) and clears immediately whenever
the extension reports navigation_enforcing=False or its credential expires/revokes.
"""
import threading
import time

DOMAIN_TTL_SECONDS = 10.0
ENFORCING_TTL_SECONDS = 45.0

_lock = threading.Lock()
_pulses = {}
_cleaning = False


def forget(device_ids):
    with _lock:
        for key in [key for key, value in _pulses.items() if value[0] in device_ids]:
            del _pulses[key]


def expire(now):
    mono_now = time.monotonic()
    for key in [
        key for key, value in _pulses.items()
        if (now - value[3] >= ENFORCING_TTL_SECONDS or mono_now >= value[7])
    ]:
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
    mono_now = time.monotonic()
    with _lock:
        expire(now)
        # One entry per scoped capability, with a hard installation-wide bound.
        if len(_pulses) >= 1000 and credential.digest not in _pulses:
            del _pulses[min(_pulses, key=lambda key: _pulses[key][3])]
        _pulses[credential.digest] = (
            credential.device_id,
            domain,
            browser,
            now,
            mono_now + DOMAIN_TTL_SECONDS,
            bool(navigation_enforcing),
            policy_version,
            mono_now + ENFORCING_TTL_SECONDS,
        )
        if not _cleaning:
            _cleaning = True
            threading.Thread(target=_cleanup, name='browser-host-expiry', daemon=True).start()


def current(db, device_id, browser, now):
    return current_state(db, device_id, browser, now)['domain']


def current_state(db, device_id, browser, now):
    from ..core_models import ExtensionCredential
    mono_now = time.monotonic()
    with _lock:
        expire(now)
        candidates = sorted(
            (
                (key, value[1], value[3], value[4], value[5], value[6])
                for key, value in _pulses.items()
                if value[0] == device_id and value[2] == browser
            ),
            key=lambda row: row[2],
            reverse=True,
        )
    # Release global _lock before querying SQLite.
    for key, domain, recorded_at, domain_mono_deadline, enforcing, policy_version in candidates:
        credential = db.get(ExtensionCredential, key)
        if credential and credential.device_id == device_id and credential.expires > now:
            domain_fresh = (now - recorded_at < DOMAIN_TTL_SECONDS) and (mono_now < domain_mono_deadline)
            return {
                'domain': domain if domain_fresh else None,
                'navigation_enforcing': enforcing,
                'policy_version': policy_version,
            }
    return {'domain': None, 'navigation_enforcing': False, 'policy_version': None}
