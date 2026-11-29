"""Retired hideable widget: cannot meet NT1/F5.

Refuse synchronously before a caller starts collection/enforcement. No hidden
thread or headless fallback. The supported service/native companion suspends
work immediately on visibility loss and stops after fifteen seconds of recovery.
"""


def start_tray_companion(backend_url: str = "http://127.0.0.1:8008"):
    raise RuntimeError("Legacy tray widget retired: use agent.service_cli and the native visible companion")


def stop_tray_companion():
    """Compatibility cleanup: the retired widget never starts resources."""


if __name__ == "__main__":
    start_tray_companion()
