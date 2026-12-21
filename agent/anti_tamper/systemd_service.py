"""Retired legacy systemd anti-tamper daemon generator.

Unconditional Restart=always defeats NT1/F5 mandatory visibility stop. Use the
supported visible service architecture instead.
"""

SERVICE_NAME = "mmt-agent.service"
SYSTEMD_PATH = f"/etc/systemd/system/{SERVICE_NAME}"


def generate_service_file(working_dir: str = "", python_path: str = "") -> str:
    raise RuntimeError(
        "Legacy anti-tamper systemd service script retired: Restart=always defeats NT1/F5 visibility stop"
    )


def install_systemd_daemon() -> bool:
    raise RuntimeError("Legacy anti-tamper systemd daemon installer retired")


def uninstall_systemd_daemon() -> bool:
    raise RuntimeError("Legacy anti-tamper systemd daemon uninstaller retired")


if __name__ == "__main__":
    raise SystemExit("Legacy anti-tamper systemd service script retired")
