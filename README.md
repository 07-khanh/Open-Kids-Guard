# MMT Project — Open Kids Guard (OGK)

> *"Công cụ đồng hành, không phải phần mềm theo dõi lén"*

Open Kids Guard (OGK) is a transparent, household/lab LAN parental support system for **Windows 10/11 x64** child devices with a cross-platform FastAPI/SQLite backend. It enforces visible screen-time limits, weekly schedules, executable-hash app rules, and local DNS filtering (`127.0.0.1:53` + SafeSearch) with **zero covert operation, zero content inspection, and zero third-party telemetry**.

See [SPEC.md](./SPEC.md) (instructor specification), [PRIVACY.md](./PRIVACY.md) (data schema & privacy inventory), [PROGRESS.md](./PROGRESS.md) (current implementation & test status), [AUDIT.md](./AUDIT.md) (security audit & remediation tracker), and the operational documentation:
- [Reproducible development setup (Python 3.13 / Windows 10/11 x64)](./docs/windows-development.md)
- [Backend server core & v1 API contract](./backend/SERVER_CORE.md)
- [Authentication, child PINs, TLS provisioning and key rotation](./docs/auth-and-trust.md)
- [OGK-Agent Windows service, IPC and visible companion](./agent/SERVICE.md)
- [Offline operation, queue limits, local recovery and timing](./docs/offline-and-timing.md)
- [DNS proxy, SafeSearch and bundled classification dataset](./agent/DNS.md) ([dataset details](./agent/dns_data/README.md))
- [v1 dashboards, reports and curated DNS filtering](./docs/v1-dashboards-and-reports.md)
- [Browser-extension cached-page navigation blocking](./docs/extension-navigation-blocking.md)
- [Lifecycle, 90-day retention, erasure and backup procedures](./docs/lifecycle-and-release.md)
- [Windows 10/11 packaging, acceptance runbook and two-device demo](./docs/windows-acceptance.md) and [native AMD64 handoff](./docs/windows-amd64-handoff.md) *(execution pending — `F-P0-05`)*

---

## Architecture Overview

| Component | Role |
| --- | --- |
| **OGK-Server (`backend/`)** | Mandatory HTTPS/TLS 1.2+ FastAPI + Uvicorn server (`backend.serve`), SQLite WAL, Argon2id parent/PIN auth, CSRF-protected sessions, Ed25519-signed versioned policies, AES-GCM encrypted identifying/free-text fields, durable WSS/heartbeat command queue, 90-day retention, atomic child erasure. |
| **Parent & Child Portals (`parent-app/`, `child-app/`)** | Same-origin HTTPS HTML/JS portals at `/parent/`, `/parent/v1-auth.html`, `/child/`, and the public child-device setup download page `/kids/` (which serves `OGK-Agent-Windows.zip` and `public-trust.zip` alongside `/api/v1/server/binding-info` for the 2-step QR/code binding wizard). Design tokens are maintained in `design-system/` and verified with `python design-system/generate.py --check`. |
| **OGK-Agent Service (`agent/`, `LocalSystem`)** | Windows SCM service (`OGK-Agent.exe` / `python -m agent.windows_service`) handling pinned HTTPS/WSS sync, Ed25519 policy verification, SYSTEM DPAPI-protected encrypted local cache, monotonic trusted clock, per-app and overall time enforcement, `127.0.0.1:53` UDP/TCP DNS proxy + SafeSearch + Chrome/Edge Secure DNS management, and immutable NT6 emergency exemptions (`tongdai111.vn`, provisioned school portals, OS emergency functions). |
| **Visible Companion (`agent/child_tray.py`)** | Unprivileged user-session Win32 notification-area icon and Tk dialogs over authenticated `127.0.0.1:8765` IPC. Shows remaining time, block explanations (reason + author), reports, audit history, and appeal buttons. If tray visibility fails beyond 15s bounded recovery, the service suspends enforcement and stops. |
| **Chrome/Edge Extension (`browser-extension/`)** | Scoped 12-hour bearer credential for active foreground tab hostname timing pulses and device-only block notices. Performs no page-content inspection; overall timing continues even if the extension or dashboard is logged out/disabled. |

---

## Quick Start (Development & Lab Provisioning)

### 1. Create a Python 3.13 environment and run baseline checks

On Windows 10/11 x64 (PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==25.2
.\.venv\Scripts\python.exe -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -v
node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs
```

On macOS/Linux, substitute `python3.13` and `.venv/bin/python`. See [docs/windows-development.md](./docs/windows-development.md) for clean-install verification and pip-tools lock updates.

### 2. Guided household server setup and HTTPS launch

For routine household setup (no manual key/TLS environment variables), run `KhoiDong_ChaMe.bat` on Windows or `./KhoiDong_ChaMe.sh` on macOS/Linux (or `python -m backend.scripts.setup_server --launch`). On first run it creates distinct keys outside the repo, prompts for a ≥10-character parent password, generates a local HTTPS TLS 1.2+ certificate, and exports a public-only `public-trust/` folder (`cert.pem`, `trust.json`, `VERIFICATION.txt`) with the SHA-256 fingerprint for out-of-band verification on child devices. Subsequent runs reuse the existing database and keys without resetting anything.

For manual/custom lab provisioning, generate distinct 32-byte base64 keys outside source control, seed a clean disposable lab database, generate local lab certificates + public `trust.json`, and launch the mandatory HTTPS server:

```powershell
$env:MMT_DB_PATH = Join-Path (Get-Location) '.venv\local-data\lab.db'
$env:MMT_DATA_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
$env:MMT_SIGNING_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
.\.venv\Scripts\python.exe -m backend.scripts.database seed
.\.venv\Scripts\python.exe -m backend.scripts.lab_tls --out lab-tls --host localhost --host 127.0.0.1 --host 192.168.1.10 --include-signing-keys
.\.venv\Scripts\python.exe -m backend.serve --cert lab-tls\cert.pem --key lab-tls\key.pem --port 8008
```

Verify the certificate SHA-256 fingerprint and Ed25519 public keys out-of-band before copying `lab-tls/cert.pem` and `lab-tls/trust.json` (or downloading `public-trust.zip` from `https://<LAN-IP>:8008/kids/`) to child machines. `KhoiDong_ChaMe.bat` / `KhoiDong_ChaMe.sh` invoke `backend.scripts.setup_server --launch`, which automatically provisions and reuses the local TLS certificate and keys outside the repo and serves HTTPS on port `8008`.

### 3. Build the Windows x64 bundle and enroll a child device

On Windows 10/11 x64:

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1
```

For guided installation and enrollment (applies NTFS ACLs, verifies bundle `self-check`, and opens the parent-verified GUI wizard `OGK-Agent.exe setup`), run in an elevated PowerShell after copying `public-trust\` from the household server:

```powershell
powershell -ExecutionPolicy Bypass -File packaging/install-windows.ps1 -TrustDir C:\OGK\public-trust
# Lock-safe upgrade preserving %ProgramData%\OGK-Agent (supports -UseVersionedRelease or -PrepareRebootOnLock):
powershell -ExecutionPolicy Bypass -File packaging/install-windows.ps1 -Mode Update
```

For manual CLI enrollment, install `dist\OGK-Agent` to `C:\Program Files\OGK-Agent` with `SYSTEM`/`Administrators` full control and `Users` read/execute only. Generate a 10-minute pairing code in `https://<LAN-IP>:8008/parent/`, then in an elevated terminal on the child device:

```powershell
# 1. Enroll over pinned TLS and stage protected service.json + bootstrap.json:
& 'C:\Program Files\OGK-Agent\OGK-Agent.exe' enroll `
  --server https://192.168.1.10:8008/api/v1 `
  --ca-file C:\OGK\lab-ca.pem `
  --trust-bundle C:\OGK\trust.json `
  --dns-upstream 192.168.1.1 `
  --interface-index 12

# 2. Install and start the LocalSystem service (binds DPAPI to SYSTEM):
& 'C:\Program Files\OGK-Agent\OGK-Agent.exe' --startup auto install
& 'C:\Program Files\OGK-Agent\OGK-Agent.exe' start
```

After startup succeeds, securely remove `bootstrap.json`. Additional frozen administrator commands:
- **TLS/signing-key overlap & retirement:** `OGK-Agent.exe trust --config ... --bundle ... [--ca-file ...] [--replace]` ([docs/auth-and-trust.md](./docs/auth-and-trust.md))
- **Offline local parent recovery:** `OGK-Agent.exe recover --trusted-time <UTC-ISO> [--policy <envelope.json>]` ([docs/offline-and-timing.md](./docs/offline-and-timing.md))
- **Stop & remove service:** `OGK-Agent.exe stop` then `OGK-Agent.exe remove` ([docs/windows-acceptance.md](./docs/windows-acceptance.md))

For source-mode enrollment, pass `--python-executable C:\OGK\.venv\Scripts\python.exe` to `python -m agent.enroll`.

### 4. Browser extension setup (optional domain attribution & notices)

Load `browser-extension/` unpacked in Chrome/Edge (`chrome://extensions` or `edge://extensions`), trust the verified local CA certificate in the OS/browser store, set a per-device PIN in `/parent/v1-auth.html`, sign in at `https://<LAN-IP>:8008/child/`, and click **Connect timing extension**.

---

## Diagnostics & Acceptance Status

- For non-Windows cross-platform diagnostics, run `python -m agent.service_cli --diagnostic` (Windows 10/11 x64 is the supported enforcement target via `OGK-Agent.exe` SCM service).
- Full Windows 10/11 runtime validation, DPAPI/ACL checks, timing measurements, DNS/SafeSearch checks, and the two-device demonstration are tracked in [docs/windows-acceptance.md](./docs/windows-acceptance.md) and remain pending until executed with recorded evidence.
