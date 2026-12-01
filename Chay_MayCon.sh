#!/usr/bin/env bash
echo "[RETIRED] Chay_MayCon.sh (legacy plain-HTTP/hosts launcher) has been retired." >&2
echo "" >&2
echo "Windows 10/11 x64 is the supported enforcement target (see agent/SERVICE.md and docs/windows-acceptance.md)." >&2
echo "For non-Windows cross-platform diagnostics, run:" >&2
echo "  python -m agent.service_cli --diagnostic --data-dir ./private-agent-data --config ./private-service.json" >&2
echo "  python -m agent.child_tray --diagnostic --handoff ./private-agent-data/diagnostic-session.json" >&2
exit 1
