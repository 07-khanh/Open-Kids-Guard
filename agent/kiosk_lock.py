"""Retired fullscreen kiosk and local password unlock.

An application kiosk is not an OS emergency boundary. Use the service's
explained native Windows lock and authenticated parent controls. Authentication
and recovery belong to the server with Argon2id, persistent lockout/rate limits
and session revocation, never a local password comparison.
"""


def is_kiosk_active() -> bool:
    return False


def show_kiosk_lock(reason: str = "Đã hết thời gian sử dụng hôm nay",
                    is_bedtime: bool = False,
                    backend_url: str = "http://127.0.0.1:8008"):
    raise RuntimeError("Legacy kiosk retired: use the service native Windows lock and authenticated parent controls")


def hide_kiosk_lock():
    """Compatibility cleanup: no local kiosk or unlock capability exists."""


if __name__ == "__main__":
    show_kiosk_lock()
