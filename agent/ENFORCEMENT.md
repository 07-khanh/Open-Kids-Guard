# F1/F2 Time and Application Enforcement

Authoritative reference for `TimeEnforcer`, `AppEnforcer`, `AppTiming`, and
`EnforcementWorker` (screen-time accounting, clock-tamper detection, executable
SHA-256 identity, and shared desktop application-group budgets). For Windows SCM
service composition and IPC, see [SERVICE.md](./SERVICE.md); for current test
baselines and pending native `AMD64` acceptance (`F-P0-05`), see
[docs/progress.md](../docs/progress.md) and [docs/windows-acceptance.md](../docs/windows-acceptance.md).

## Components and host integration

- `time_enforcer.py`: deterministic session counter (`RLock`-synchronized),
  weekday/weekend quotas, Monday-first 336-slot schedule, 10/5/1-minute warnings
  with post-grant re-arming, and trusted-time handling.
- `app_enforcer.py`: psutil process interface, exact case-insensitive names OR
  enrolled SHA-256 block matches, racy-stat & Windows `st_birthtime_ns`/`ChangeTime`
  file-identity cache invalidation, `canonical_process_subject()` sanitization for
  non-ASCII/special filenames, persisted SHA-256 + shared `AppGroup` daily budgets
  (`AppTiming`), and visible enforcement faults. Unknown executables remain allowed.
  An allow filename cannot override a matching block; immutable emergency hashes
  take precedence.
- `counter_store.py` & `local_cache.py`: atomic, fsynced anchor/counter replacement
  inside the `LocalSystem` DPAPI-protected cache. Missing/corrupt state is an error,
  never a reset.
- `platform_adapters.py`: lazy Windows APIs for interactive idle/lock observation,
  native locking, child-session process enumeration, service-account DPAPI and
  SYSTEM/Administrators-only directory ACLs. No Windows imports at module load.
- `enforcement_worker.py`: one-second timing task (coalescing foreground
  `app_stop`/`domain_query` intervals to 60-second checkpoints with exact
  fractional carry across rapid switches) and independent app-scanning task;
  blocking operations run in executor threads. Re-checks quota/schedule overrides
  after `pre_lock_delay` before native locking. Emits canonical seven-field
  `ActivityEvent`s and separate `ClockTamperEvent`s to host-provided sinks.
- `tray_notices.py`: acknowledged, bounded worker-to-Tk delivery. Attach on the
  companion's GUI thread with `TrayNotices.attach_tk(root, visible=..., recover=...)`.
  The visible callback must reflect an actual notification-area icon. A queued
  notice alone is not a successful explanation; lock waits for display acknowledgement.

Compose `EnforcementWorker` with a previously verified canonical `Policy`, a
`TimeEnforcer`, `CounterStore`, session/process adapters, durable activity/security
sinks, and a visible companion bridge. Call/await `worker.run()` in the host's
asyncio lifecycle. Cancel/await it on stop. Sinks must be thread safe and fail
visibly on delivery/storage failure. The worker never connects to third parties.

Provision the initial trusted server-time anchor explicitly using
`TimeEnforcer.provision(...)`; save its state before starting. On subsequent
starts load state and construct `TimeEnforcer` with a fresh monotonic sample and
initial session observation. On Windows, put the counter inside the dedicated
`WindowsProtectedFiles.directory` and use that adapter for protection. Do not put
an unprotected counter in a child-writable directory.

`WindowsSession` executes in the interactive session. Session 0 cannot call its
input APIs to observe/lock another user's desktop. The `LocalSystem` service
([service_runtime.py](./service_runtime.py)) receives observations and sends
explanations/lock actions through the authenticated `127.0.0.1:8765` session
bridge ([loopback.py](./loopback.py)), binding observations, process enumeration,
and lock actions to the same child session without exposing privileged device
credentials.

## Timing semantics

Count one overall device counter, independent of app/browser, extension, dashboard
login, or the number of running processes. Count only intervals bracketed by
unlocked observations. Clip idle intervals at exactly 300 seconds; ignore sampling
gaps over five seconds (sleep or a stalled observer). The worker samples every
second; new input following idle resumes timing at the next observed interval.
Foreground attribution is separate and is not added to this counter.

Timezone defaults to Asia/Ho_Chi_Minh. Slots are half open and indexed by
`weekday * 48 + hour * 2 + minute // 30`. Split usage at trusted local midnight;
Saturday/Sunday use weekend quotas. Warnings occur once per day at 600/300/60
seconds remaining (thresholds above a short daily quota are omitted). The final
60 seconds are the saving period **inside** quota. At zero, explain and lock;
there is no extra minute. Warn in the final minute of an allowed slot preceding
a blocked slot. An OS unlock does not clear an exhausted budget or schedule.

Trusted UTC time advances by monotonic elapsed time. The system wall clock is
diagnostic only: neither a backward nor a forward jump grants quota. A rollback
over two seconds produces a separate security record, once per continuing
rollback episode. UTC anchors avoid arithmetic errors at local DST transitions.

On restart, consumed quota and warning state survive. Offline elapsed time over a
process/reboot boundary is ambiguous: retain the old budget period and freeze
rollover until an authenticated `reconcile_time` or local parent recovery supplies
trusted time. Never guess a new day from the wall clock. Fully trusted offline
expiry across machine power cycles remains part of the offline integration gate.
Within a running worker, expired policy suspends parental app/lock restrictions
with a visible notice. Visibility loss suspends collection/enforcement immediately,
attempts companion recovery for at most fifteen seconds, then stops the worker.

## Acceptance evidence

Run from the project root:

```sh
.venv/bin/python -m pytest -v
```

`../backend/tests/test_agent_enforcement.py` exercises idle cutoff, locked/sleep
intervals, three-hour rollback, forward jumps, all seven schedule days, midnight
quota split, restart persistence/reconciliation, ten/five/one-minute warnings,
three-minute quota deadline, renamed notepad-to-game recognition, cache mutation,
emergency precedence, minimal activity/security records, acknowledged notices,
visibility loss and independent timing during slow app scans.

Windows VM acceptance still must verify actual idle/lock state, standard-user
termination, DPAPI/ACL access denial, native icon liveness, explanation visibility,
schedule lock within five seconds, and stopwatch accuracy within 30 seconds/hour.
macOS logic tests cannot establish Windows API or deployed-service behavior.
