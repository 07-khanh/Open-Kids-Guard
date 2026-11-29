"""Retired password-gated respawning watchdog.

Unconditional restart defeats NT1/F5 visibility stop. Use supported service
lifecycle and server authentication/recovery; no local password unlock remains.
"""


def verify_admin_password(input_password: str, stored_hash: str) -> bool:
    """Deny every legacy authentication attempt, including old SHA-256 hashes."""
    return False


def report_tamper_attempt(reason: str = "Agent stopped"):
    raise RuntimeError("Legacy watchdog retired: use the service security-event path")


class AntiTamperSupervisor:
    def __init__(self, target_script: str, admin_password_hash: str = ""):
        raise RuntimeError("Legacy watchdog retired: must not restart after visibility failure")


if __name__ == "__main__":
    raise SystemExit("Legacy watchdog retired: use agent.service_cli")
