"""Retired legacy Windows anti-tamper service script generator.

Unconditional auto-restart (restart/1000/restart/2000/restart/5000) and hidden
background operation defeat NT1/F5 mandatory visibility stop. Use
agent.windows_service and packaging/install-windows.ps1 instead.
"""

WINDOWS_SERVICE_NAME = "MMTAgentService"
WINDOWS_DISPLAY_NAME = "MMT Parental Control Client Agent"


def generate_windows_install_script(working_dir: str = "", python_path: str = "") -> str:
    raise RuntimeError(
        "Legacy anti-tamper Windows service script retired: unconditional restart defeats NT1/F5 visibility stop; "
        "use agent.windows_service and packaging/install-windows.ps1"
    )


def install_windows_service():
    raise RuntimeError(
        "Legacy anti-tamper Windows service installer retired: use packaging/install-windows.ps1"
    )


if __name__ == "__main__":
    raise SystemExit("Legacy anti-tamper Windows service script retired: use packaging/install-windows.ps1")
