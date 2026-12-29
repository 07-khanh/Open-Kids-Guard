# Reproducible development setup

Use **CPython 3.13, 64-bit**, on Windows 10/11 x64. This is the tested Python
minor; Python 3.11+ in the specification is a minimum, not the dependency-lock
target. Install the official Python 3.13 Windows x64 distribution with the `py`
launcher and Tcl/Tk support. Install Git and **Node.js 20+** (`node` on `PATH`),
which is required for the full test suite (both the browser-extension/frontend
Node tests and `pytest`'s Python↔JavaScript policy-parity test in
`backend/tests/test_pin_extension.py`). Run the commands below in **PowerShell**,
from the repository root. Development and pure logic/API tests do not require
administrator privileges.

## Create an empty environment

```powershell
git clone https://github.com/07-khanh/Open-Kids-Guard.git MMT-Project
Set-Location MMT-Project
py -3.13 -c "import sys, struct; print(sys.version); assert struct.calcsize('P') == 8"
node --version
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==25.2
.\.venv\Scripts\python.exe -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m tkinter
```

Close the Tk test window. Using the full interpreter path avoids PowerShell
activation/execution-policy changes. For a fresh baseline, use an unused folder
such as `.venv\foundation-check` with `py -3.13 -m venv`, and substitute that
interpreter path in installation and test commands. Do not reuse a global Python
environment to establish a clean-install result.

| Set | Purpose |
| --- | --- |
| [backend.in](../requirements/backend.in) → [backend.txt](../requirements/backend.txt) | FastAPI, SQLAlchemy, Uvicorn, Passlib Argon2id/backend, cryptography, timezone data and dependencies needed by legacy shared imports |
| [windows-agent.in](../requirements/windows-agent.in) → [windows-agent.txt](../requirements/windows-agent.txt) | Process observation, DNS, bundled PSL, pinned HTTPX/httpcore transport, WebSockets, cryptography, authenticated loopback API and Windows-only pywin32 |
| [dev.in](../requirements/dev.in) → [dev.txt](../requirements/dev.txt) | pytest, pytest-asyncio, pip-tools and build/installer tooling |

Install only the relevant runtime set on a backend-only or agent-only machine.
The dev set adds tooling; install it alongside both runtime sets for the full
test suite. The agent input constrains shared versions to the backend lock;
constraints do not install backend-only dependencies. The root
[requirements.txt](../requirements.txt) includes both runtime locks, and the old
[backend/requirements.txt](../backend/requirements.txt) includes only backend runtime.
Neither compatibility entry point installs test tools anymore.

## Provision a separate development database

Do this **before importing/starting the application**, using an unused SQLite
path. The existing [database administration module](../backend/scripts/database.py)
creates the clean schema explicitly and seeds stable household, parent, child,
and two unpaired device IDs. It refuses an existing database unless an explicit
reset is requested. It does not migrate legacy data.

```powershell
New-Item -ItemType Directory -Force .venv\local-data | Out-Null
$env:MMT_DB_PATH = Join-Path (Get-Location) '.venv\local-data\development.db'
$env:MMT_DATA_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
$env:MMT_SIGNING_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
.\.venv\Scripts\python.exe -m backend.scripts.database seed
```

Enter a unique password of at least ten characters at the hidden prompt. The
seeded parent's username is `parent`. No device tokens or production credentials
are seeded. Save the two distinct keys securely outside the checkout and restore
the same values in later shells before opening this database; regenerating the
data key makes existing encrypted fields unreadable. `MMT_DATA_KEY_ID` defaults
to `data-v1`. Do not commit keys, passwords, or database files. Production key
provisioning is separate from this development example.

If the path already exists, select a new unused database path. For an intentional
disposable demo reset only, stop the backend, verify `MMT_DB_PATH`, then run
`python -m backend.scripts.database seed --reset --confirm-reset` using the venv
interpreter. This deletes that database's records; it is never a startup step.
Local password recovery uses `python -m backend.scripts.database reset-password parent`
with the same database and keys and revokes existing sessions.

## Run the baseline

```powershell
.\.venv\Scripts\python.exe -m pytest -v
node --test browser-extension/tests/*.test.cjs frontend-tests/*.test.cjs
```

Run from the root so [pytest.ini](../pytest.ini) configures import paths. Tests
create isolated temporary databases and do not require seeding a live database,
installing the Windows service, or changing DNS/firewall settings. The seed
administration tests exercise clean creation, deterministic records, explicit
reset refusal/confirmation, and password recovery on disposable databases.

For macOS/Linux baseline checks with Python 3.13:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install pip==25.2
.venv/bin/python -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.venv/bin/python -m pip check
.venv/bin/python -m pytest -v
```

`pywin32` is skipped outside Windows. These tests do not establish native Windows
service, DPAPI/ACL, tray visibility, enforcement timing, or browser acceptance.
See [service setup and acceptance gates](../agent/SERVICE.md). TLS provisioning
remains a separate release gate; the legacy plain-HTTP launcher is not a secure
deployment recipe. Milestone 2 retains source launchers; the Windows-built
PyInstaller **directory bundle** and install/uninstall validation remain in
Milestone 14.

## Guided Windows child-device installation and household onboarding

For parents setting up a child's Windows 10/11 x64 computer after building or
extracting `dist\OGK-Agent\OGK-Agent.exe`, double-click
[CaiDat_MayCon.bat](../packaging/CaiDat_MayCon.bat) (pure ASCII):

1. Prompts once for standard Windows Administrator (UAC) elevation via
   `Start-Process -Verb RunAs` — no credentials, private keys, or default
   passwords are embedded in the launcher.
2. Checks prerequisites and presents an interactive menu for:
   - First-time install (`packaging\install-windows.ps1 -Mode Install`) +
     guided `OGK-Agent.exe setup` (server HTTPS URL, out-of-band TLS SHA-256
     fingerprint verification, and 10-minute pairing code).
   - Safe in-place update (`packaging\install-windows.ps1 -Mode Update`,
     preserving `C:\ProgramData\OGK-Agent`).
   - Service status and startup diagnostics inspection.
   - Clean uninstall (`OGK-Agent.exe stop`, `remove`, DNS/DoH restore).
3. On the parent dashboard (`/parent/`), after setting the device PIN under
   **Device PIN settings**, click **Sao chép liên kết đăng nhập cho con** to copy
   `/child/?device_id=<UUID>`. Opening that link on the child's browser prefills
   the Device ID and clears the query string from the address bar so the child
   only needs to enter their 6–12 digit PIN (preserving device-bound PIN
   authentication and zero `localStorage` usage).

## Refresh locks deliberately

After editing direct requirements, use the installed dev tools and Python 3.13:

```powershell
.\.venv\Scripts\python.exe requirements/compile.py
```

[compile.py](../requirements/compile.py) calls pip-tools in backend → agent → dev
order. It retains existing pins where possible. To intentionally upgrade, run
`python -m piptools compile --upgrade --allow-unsafe --strip-extras --no-emit-index-url --no-emit-trusted-host --output-file requirements/backend.txt requirements/backend.in`
and repeat for agent then dev, followed by the helper. Review all changed pins
and run clean installation, `pip check`, and the full baseline before committing.
Do not use `pip freeze` as the dependency source.

The locks were compiled on CPython 3.13/macOS. The helper preserves fully pinned
inactive direct marker requirements (currently dependency-free pywin32), since
pip-tools normally drops them on macOS/Linux. Windows-specific transitive
dependencies greenlet/colorama are explicit inputs. Regenerate on Windows when
changing platform-dependent dependency graphs and verify the resulting diff.
The Windows wheel availability check used for this baseline is:

```powershell
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.13 --implementation cp --abi cp313 --dest .venv\windows-wheels -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt pywin32==311
```

The explicit pywin32 pin also checks its wheel when this command runs on a
non-Windows host, whose marker evaluation would otherwise skip it. A wheel check
does not replace a native Windows install/test run.

## Recorded historical foundation baseline (2026-11-30)

Host: macOS arm64, CPython **3.13.7** (Milestone 2 clean-environment check).
Installed all three compiled sets into the existing environment and independently
into an empty `.venv/foundation-check` environment created with `python -m venv`
(no system site packages). For current automated test baselines across later
revisions, see [docs/progress.md](./progress.md).

| Verification | Result |
| --- | --- |
| `.venv/bin/python -m pytest -v` | 228 passed in 18.61 seconds |
| `.venv/foundation-check/bin/python -m pytest -v` | 228 passed in 23.23 seconds |
| `python -m pip check` in both environments | No broken requirements |
| `node --test browser-extension/tests/worker.test.cjs` | 6 passed |
| Windows x64 CPython 3.13 binary-wheel download above | All locked packages plus pywin32 311 available |

Both Python runs reported 40 dependency/legacy deprecation warnings, plus the
pytest-asyncio unset fixture-loop-scope warning; no failures or skips. Existing
database administration tests ran against disposable paths; no existing database
was reset. Native Windows execution and release acceptance remain unverified by
this macOS run.
