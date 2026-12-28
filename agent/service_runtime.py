"""OGK-Agent lifecycle. Only verified policies reach the composed enforcers."""
import asyncio
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from agent.app_enforcer import AppDecision, AppTiming
from agent.app_inventory import AppInventoryCollector
from agent.dns_proxy import DNSProxy, Upstream
from agent.domain_filter import DomainFilter, DomainTable
from agent.enforcement_worker import EnforcementWorker, VisibilityUnavailable
from agent.local_cache import SQLiteCounterStore, QueuePressure
from agent.browser_timing import BrowserTiming
from agent.loopback import create_ipc
from agent.startup_diagnostics import configure_ipc_logging, record_runtime_event
from agent.sync_engine import SyncEngine
from agent.time_enforcer import TimeEnforcer, TimePolicy, SessionObservation
from shared.contracts.ipc import RemainingTime
from shared.contracts.policy import SignedPolicyEnvelope
from shared.contracts.events import ActivityEvent, SecurityEvent


class SessionChanged(RuntimeError):
    """Raised when the interactive Windows user session logs off or switches users.

    Distinct from VisibilityUnavailable: the Windows service should rotate IPC
    credentials and return to pre-login standby rather than permanently exiting.
    """


def create_ipc_server_config(ipc_app, *, host='127.0.0.1', port=8765, log_dir=None):
    """Build a console-less loopback Uvicorn config safe when stdio is None.

    Uses log_config=None so Uvicorn never runs dictConfig on its default
    colorized/StreamHandler(sys.stderr|sys.stdout) config, keeps IPC access
    logging disabled, and routes warnings/errors to protected redacted logging.
    """
    import uvicorn
    configure_ipc_logging(log_dir)
    return uvicorn.Config(
        ipc_app,
        host=host,
        port=port,
        access_log=False,
        proxy_headers=False,
        log_config=None,
        log_level='warning',
        use_colors=False,
        timeout_graceful_shutdown=2,
    )


def build_child_dashboard_url(server_base: str | None, device_id: str | None) -> str | None:
    """Derive a safe HTTPS /child/ shortcut URL without exposing any credentials."""
    if not server_base:
        return None
    parsed = urlsplit(str(server_base).strip())
    if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None
    origin = f'{parsed.scheme}://{parsed.netloc}'
    if device_id:
        try:
            return f'{origin}/child/?device_id={UUID(str(device_id))}'
        except ValueError:
            pass
    return f'{origin}/child/'


class AgentService:
    def __init__(self, *, cache, clock, transport, identity, keys, bridge,
                 processes, dns_upstream, settings=None, dns_port=53, session_check=lambda: True,
                 recovery_seconds=15, startup_tracker=None, log_dir=None, pre_lock_delay=3.0,
                 ipc_port=8765):
        self.startup_tracker = startup_tracker
        self.log_dir = log_dir if log_dir is not None else getattr(cache, 'directory', None)
        self.pre_lock_delay = max(0.0, float(pre_lock_delay))
        self.ipc_port = int(ipc_port)
        self.cache, self.clock, self.transport = cache, clock, transport
        self.bridge, self.processes, self.settings = bridge, processes, settings
        self.dns_upstream, self.dns_port, self.session_check = dns_upstream, dns_port, session_check
        self.recovery_seconds = recovery_seconds
        self.stop_event, self.policy_changed = asyncio.Event(), asyncio.Event()
        self.stopping = False
        self.desktop_operation = asyncio.Lock()
        self.worker = self.dns = None
        self.store = SQLiteCounterStore(cache)
        self._mark('load_cached_policy')
        saved = cache.get('policy')
        if saved is None:
            raise ValueError('provision a signed initial policy and trusted time before service start')
        policy = SignedPolicyEnvelope.model_validate(saved).policy
        time_policy = TimePolicy(policy.daily_quotas.weekday_seconds, policy.daily_quotas.weekend_seconds,
                                 policy.weekly_schedule, policy.timezone)
        self._mark('load_counter_state')
        state = self.store.load()  # Missing state must not mint fresh quota.
        if cache.get('local_recovery_boot') == clock.boot_id and not clock.uncertain:
            state.rollover_trusted = True
        self.counter = TimeEnforcer(time_policy, state, monotonic=time.monotonic(),
                                    observation=SessionObservation(False, 300))
        self._mark('init_sync_engine')
        self.engine = SyncEngine(cache=cache, clock=clock, transport=transport, identity=identity,
            keys=keys, counter=self.counter, bridge=bridge, on_policy=self.on_policy, on_command=self.on_command,
            on_wipe_complete=self.finish_wipe_stop, diagnostic_log=self._log_dns_event)
        self._mark('accept_cached_policy')
        self.engine.accept_policy(saved, cached=True)
        self.counter.remaining_override = self.engine.remaining
        self.counter.schedule_override = self.engine.schedule_allowed
        self.browser_timing = BrowserTiming(cache)
        self.app_timing = AppTiming(cache)
        self.app_inventory = AppInventoryCollector()
        self.engine.browser_timing = self.browser_timing
        self.engine.app_inventory = self.app_inventory
        self.bridge.appeal_sink = self.queue_appeal
        self.bridge.child_dashboard_url = build_child_dashboard_url(
            getattr(transport, 'base', None),
            identity.get('device_id') if isinstance(identity, dict) else None,
        )
        self.bridge.daily_limit_seconds = self._current_daily_limit_seconds()
        self._domain_table = DomainTable()
        for kind in self.bridge.transparency:
            self.bridge.transparency[kind] = cache.get('transparency:' + kind, [])
        self._mark('create_ipc_app')
        self.ipc_app = create_ipc(bridge)

    def _mark(self, stage):
        if self.startup_tracker is not None:
            self.startup_tracker.mark(stage)

    def active(self):
        return not self.stopping and not self.cache.get('wiped') and not self.clock.expired(self.engine.policy)

    def _counter_period(self) -> str:
        with self.counter.locked():
            return self.counter.state.period

    def _current_daily_limit_seconds(self) -> int:
        with self.counter.locked():
            day = datetime.fromisoformat(self.counter.state.period).weekday()
            base = self.counter.policy.weekend_seconds if day >= 5 else self.counter.policy.weekday_seconds
        current_period = str(self.engine.period_id())
        snapshot = self.cache.get('quota')
        if snapshot and snapshot.get('period_id') == current_period:
            eff = snapshot.get('limit_seconds')
            if eff is None:
                eff = snapshot.get('effective_limit_seconds')
            if isinstance(eff, (int, float)) and eff >= 0:
                return int(eff)
        grants = self.cache.get('command_state', {}).get('grants', {})
        local_grant = sum(
            int(entry.get('seconds', 0))
            for entry in grants.values()
            if isinstance(entry, dict)
            and entry.get('period_id') == current_period
            and isinstance(entry.get('seconds'), (int, float))
            and entry['seconds'] > 0
        )
        return int(base) + local_grant

    def on_policy(self, policy):
        self.bridge.policy_id, self.bridge.timezone = policy.policy_id, policy.timezone
        self.bridge.daily_limit_seconds = self._current_daily_limit_seconds()
        self.policy_changed.set()

    def finish_wipe_stop(self):
        self.stopping = True
        self.bridge.stop()

    async def on_command(self, command, status):
        if status != 'applied':
            return
        if command.action == 'wipe_local_data':
            # Local cache is already wiped so self.active() is False (enforcement suspended);
            # halt the enforcement worker immediately so it cannot write to the wiped cache,
            # while deferring service/transport teardown until POST commands/wipe-ack completes.
            if self.worker is not None:
                self.worker._stopped = True
                self.worker._stop_event.set()
            return
        if command.action in {'unlock', 'add_15m', 'schedule_exception'} and self.engine.policy is not None:
            event = ActivityEvent(
                ts=self.clock.now(),
                device_id=self.engine.identity['device_id'],
                child_id=self.engine.identity['child_id'],
                type='override_granted',
                subject='mmt-agent.exe',
                duration_sec=0,
                policy_id=self.engine.policy.policy_id,
            )
            delivery_id = uuid5(NAMESPACE_URL, f'mmt-event:override_granted:{command.command_id}')
            self.collect('activity', event.model_dump(mode='json'), delivery_id)
        elif command.action == 'lock_now' and self.active():
            await self.manual_lock()

    async def manual_lock(self):
        async with self.desktop_operation:
            if self.active() and self.bridge.visible() and self.bridge.observe().unlocked:
                await asyncio.to_thread(self.bridge.notice, AppDecision('mmt-agent.exe', 'Phụ huynh yêu cầu nghỉ ngay. Máy sẽ khóa sau vài giây.'))
                if self.pre_lock_delay > 0:
                    await asyncio.sleep(self.pre_lock_delay)
                if (
                    self.active()
                    and self.bridge.visible()
                    and self.bridge.observe().unlocked
                    and self.cache.get('command_state', {}).get('manual_lock', True)
                ):
                    if self.worker is not None:
                        await asyncio.to_thread(self.worker.flush)
                    await asyncio.to_thread(self.bridge.lock)
                    if self.engine.policy is not None:
                        event = ActivityEvent(
                            ts=self.clock.now(),
                            device_id=self.engine.identity['device_id'],
                            child_id=self.engine.identity['child_id'],
                            type='locked',
                            subject='mmt-agent.exe',
                            duration_sec=0,
                            policy_id=self.engine.policy.policy_id,
                        )
                        self.collect('activity', event.model_dump(mode='json'))

    async def fault(self, code):
        self.security('dns_unavailable', code)

    def security(self, kind, code):
        event = SecurityEvent(security_event_id=uuid4(), ts=self.clock.now(),
            device_id=self.engine.identity['device_id'], child_id=self.engine.identity['child_id'],
            policy_id=self.engine.policy.policy_id, type=kind, reason_code=code)
        self.collect('security', event.model_dump(mode='json'), event.security_event_id)

    def collect(self, kind, value, delivery_id=None):
        if not self.clock.uncertain:
            self.cache.maintain(self.clock.now())
        try:
            stored_id = self.cache.enqueue(kind, value, delivery_id)
        except QueuePressure:
            # The durable admission/retention gap and supervisor's acknowledged
            # warning are independent of the full outbox. Keep quota enforcement.
            return None
        event_payload = value.get('event') if isinstance(value, dict) and isinstance(value.get('event'), dict) else value
        event_type = event_payload.get('type') if isinstance(event_payload, dict) else None
        if kind in {'security', 'appeal'} or event_type in {
            'blocked_app', 'blocked_domain', 'locked', 'quota_warning', 'override_granted',
        }:
            self.engine.notify_outbox()
        return stored_id

    def queue_appeal(self, appeal):
        if self.collect('appeal', appeal.model_dump(mode='json'), appeal.request_id) is None:
            raise QueuePressure('Appeal not stored; reconnect and retry')

    async def activity(self, event):
        payload = event.model_dump(mode='json')
        if event.type.value == 'blocked_domain':
            self.collect('activity', {'event': payload, 'block_source': 'dns_filter'})
        else:
            self.collect('activity', payload)

    def _build_domain_filter(self, policy):
        return DomainFilter(
            policy,
            school_portals=policy.nt6_allowlist.school_portals,
            used_seconds=lambda category, domain: self.browser_timing.used(self._counter_period(), category, domain),
            table=self._domain_table,
        )

    def _log_dns_event(self, event, **fields):
        record_runtime_event(self.log_dir, event, **fields)

    async def components(self):
        """Keep DNSProxy bound across policy updates; restart EnforcementWorker cleanly."""
        self.dns = DNSProxy(
            self._build_domain_filter(self.engine.policy),
            upstream=self.dns_upstream,
            activity_sink=self.activity,
            tray=self.bridge,
            trusted_now=self.clock.now,
            fault_sink=self.fault,
            settings=self.settings,
            port=self.dns_port,
            restrictions_active=self.active,
            visibility_recovery_seconds=self.recovery_seconds,
            notice_cooldown_seconds=30.0,
            blocked_event_cooldown_seconds=30.0,
            extension_notice_active=self.engine.check_extension_handles_notice,
            diagnostic_log=self._log_dns_event,
        )

        async def worker_loop():
            while not self.stopping:
                self.policy_changed.clear()
                policy = self.engine.policy
                self.counter.update_policy(TimePolicy(
                    policy.daily_quotas.weekday_seconds,
                    policy.daily_quotas.weekend_seconds,
                    policy.weekly_schedule,
                    policy.timezone,
                ))
                if self.dns.filter.policy is not policy:
                    self.dns.replace_filter(self._build_domain_filter(policy))
                self.worker = EnforcementWorker(
                    policy=policy, counter=self.counter, store=self.store,
                    session=self.bridge, processes=self.processes,
                    activity_sink=lambda value: self.collect('activity', value.model_dump(mode='json')),
                    security_sink=lambda value: self.collect('security', value.model_dump(mode='json'), value.security_event_id),
                    tray=self.bridge, restrictions_active=self.active,
                    foreground=lambda: self.bridge.foreground_app,
                    foreground_pid=lambda: self.bridge.foreground_pid,
                    clock_uncertain=lambda: self.clock.uncertain, pre_lock_delay=self.pre_lock_delay,
                )
                self.worker.browser_timing = self.browser_timing
                self.worker.app_timing = self.app_timing
                self.worker.domain_activity_sink = lambda event, category: self.collect('activity', {
                    'event': event.model_dump(mode='json'), 'attribution_category': category.value})
                self.worker.app_activity_sink = lambda event, sha256: self.collect('activity', {
                    'event': event.model_dump(mode='json'), 'app_sha256': sha256})
                self.worker.app_inventory = self.app_inventory
                self.worker.on_inventory_changed = self.engine.notify_outbox
                self.app_inventory.hashes = self.worker.apps.hashes
                self.worker.apps.fault = lambda: self.security('enforcement_fault', 'executable_identity_unavailable')
                async with asyncio.TaskGroup() as worker_group:
                    enforcement = worker_group.create_task(self.worker.run())
                    await self.policy_changed.wait()
                    enforcement.cancel()

        # TaskGroup propagates any collection, DNS or visibility failure;
        # DNSProxy's finally waits for listener closure and resolver restoration.
        async with asyncio.TaskGroup() as group:
            group.create_task(self.dns.run())
            group.create_task(worker_loop())

    async def supervise(self):
        missing_since = None
        reported_gap = None
        gap_notice_at = float('-inf')
        while not self.stopping:
            now = time.monotonic()
            if not await asyncio.to_thread(self.session_check):
                raise SessionChanged('interactive session changed; rotate credentials for next session')
            if not self.bridge.visible():
                if missing_since is None:
                    last_seen = getattr(self.bridge, 'last_seen', None)
                    icon_visible = getattr(self.bridge, 'icon_visible', False)
                    if icon_visible and isinstance(last_seen, (int, float)) and last_seen <= now:
                        missing_since = last_seen
                    else:
                        missing_since = now
                if now - missing_since >= self.recovery_seconds:
                    raise VisibilityUnavailable('companion heartbeat missing for fifteen seconds')
            else:
                missing_since = None
            if self.cache.get('wiped'):
                # Local cache has been wiped; wait for in-flight POST commands/wipe-ack
                # to finish and trigger finish_wipe_stop() without writing to wiped cache.
                await asyncio.sleep(0.1)
                continue
            if not self.clock.uncertain:
                self.cache.maintain(self.clock.now())
            gaps = self.cache.get('collection_gaps')
            if gaps and gaps != reported_gap and now - gap_notice_at >= 60 and self.bridge.visible():
                await asyncio.to_thread(self.bridge.notice, AppDecision('mmt-agent.exe',
                    'Thu thập suy giảm: hàng đợi đầy hoặc quá 30 ngày. Nhật ký có khoảng trống; bộ đếm thời gian vẫn được giữ.'))
                reported_gap = gaps
                gap_notice_at = now
            expired = self.clock.expired(self.engine.policy)
            self.bridge.daily_limit_seconds = self._current_daily_limit_seconds()
            self.bridge.remaining = RemainingTime(session_id=self.bridge.session.session_id,
                child_id=self.engine.identity['child_id'], remaining_seconds=int(self.engine.remaining()),
                source='expired_fail_open' if expired else 'online_shared' if self.engine.online else 'offline_local',
                locked=not expired and self.cache.get('command_state', {}).get('manual_lock', False))
            if self.bridge.visible() and self.active() and self.cache.get('command_state', {}).get('manual_lock'):
                if self.bridge.observe().unlocked:
                    try:
                        await self.manual_lock()
                    except Exception as exc:
                        self._log_dns_event('manual_lock_retry_failed', error_type=type(exc).__name__)
            self.clock.save()
            await asyncio.sleep(0.5)

    async def _shutdown_ipc_server(self, server, server_task):
        """Gracefully close Uvicorn so its listening socket never leaks across sessions."""
        if server is None:
            return
        server.should_exit = True
        try:
            if server_task is not None and not server_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(server_task), timeout=3.0)
                except (asyncio.TimeoutError, TimeoutError):
                    server.force_exit = True
                    server_task.cancel()
                    await asyncio.gather(server_task, return_exceptions=True)
                except BaseException:
                    if not server_task.done():
                        server.force_exit = True
                        server_task.cancel()
                        await asyncio.gather(server_task, return_exceptions=True)
                    raise
            elif server_task is not None:
                await asyncio.gather(server_task, return_exceptions=True)
        finally:
            for srv in list(getattr(server, 'servers', None) or ()):
                try:
                    srv.close()
                except OSError:
                    pass
                try:
                    await asyncio.wait_for(srv.wait_closed(), timeout=2.0)
                except (asyncio.TimeoutError, TimeoutError, OSError, asyncio.CancelledError):
                    pass

    async def run(self, *, serve_ipc=True):
        import uvicorn
        self._mark('init_ipc_server')
        server = uvicorn.Server(
            create_ipc_server_config(self.ipc_app, host='127.0.0.1', port=self.ipc_port, log_dir=self.log_dir)
        ) if serve_ipc else None
        if server is not None:
            # SCM service threads cannot install process signal handlers; avoid Uvicorn touching them.
            server.install_signal_handlers = lambda: None
        server_task = None
        tasks = []
        try:
            if self.settings:
                self._mark('restore_pending_dns')
                await asyncio.to_thread(self.settings.restore)
            if server is not None:
                self._mark('start_ipc_server')
                server_task = asyncio.create_task(server.serve())
            # Pre-login/startup never enables enforcers before a genuine icon
            # heartbeat. The same bounded recovery applies at startup and later.
            self._mark('wait_companion_visible')
            deadline = time.monotonic() + self.recovery_seconds
            while not self.bridge.visible():
                if not await asyncio.to_thread(self.session_check):
                    raise SessionChanged('interactive session changed while waiting for companion')
                if time.monotonic() >= deadline or self.stop_event.is_set():
                    raise VisibilityUnavailable('companion did not become visible')
                if server_task is not None and server_task.done():
                    await server_task
                    raise RuntimeError('IPC listener stopped')
                await asyncio.sleep(0.1)
            self._mark('send_startup_notice')
            await asyncio.to_thread(self.bridge.notice, AppDecision('mmt-agent.exe', 'OGK-Agent đã khởi động. Em có thể xem hoạt động và quy tắc.'))
            if self.cache.get('local_recovery_notice'):
                await asyncio.to_thread(self.bridge.notice, AppDecision('mmt-agent.exe',
                    'Phụ huynh đã khôi phục thời gian/chính sách tại máy. Thời gian đã dùng vẫn được giữ.'))
                self.cache.put('local_recovery_notice', False)
            self._mark('reconcile_startup_clock')
            if self.clock.uncertain and not self.cache.get('wiped'):
                # Avoid a false post-reboot "policy expired" flash while online:
                # attempt bounded server-time reconciliation before starting enforcers.
                try:
                    await asyncio.wait_for(self.engine.cycle(include_uploads=False), timeout=3.0)
                except Exception:
                    if self.engine.wiped:
                        return
            if self.engine.wiped:
                return
            self._mark('running')
            tasks.extend(asyncio.create_task(coro) for coro in (
                self.components(), self.supervise(), self.engine.heartbeat_loop(),
                self.engine.outbox_loop(), self.engine.websocket_loop(), self.engine.browser_loop()))
            stop = asyncio.create_task(self.stop_event.wait())
            tasks.append(stop)
            wait_set = [*tasks, server_task] if server_task is not None else list(tasks)
            done, _ = await asyncio.wait(wait_set, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if not task.cancelled() and isinstance(task.exception(), SessionChanged):
                    await task
            for task in done:
                try:
                    await task
                except SessionChanged:
                    raise
                except Exception as exc:
                    if not self.engine.wiped:
                        if not self.stopping and not await asyncio.to_thread(self.session_check):
                            raise SessionChanged('interactive session changed; rotate credentials for next session') from exc
                        raise
                else:
                    if task is server_task and not self.stopping and not self.engine.wiped:
                        raise RuntimeError('IPC listener stopped unexpectedly')
        finally:
            self.stopping = True
            if self.worker:
                self.worker._stopped = True
                self.worker._stop_event.set()
            self.bridge.stop()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self._shutdown_ipc_server(server, server_task)
            if self.settings:
                await asyncio.to_thread(self.settings.restore)
            if not self.cache.get('wiped'):
                self.counter.save(self.store)
                self.clock.save()
            await self.transport.close()
