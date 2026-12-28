"""One async transport, durable outbox, policy verification and command state.

Overall usage is cumulative per-device, independent of attributed event batches.
Shared server snapshots are baselines, never copied into the local usage counter.
"""
import asyncio
import time
from datetime import datetime, timedelta
from uuid import UUID, uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

import httpx
from pydantic import TypeAdapter
from websockets.exceptions import WebSocketException

from shared.contracts.commands import Command, CommandAcknowledgement, HeartbeatRequest, HeartbeatResponse
from shared.contracts.policy import SignedPolicyEnvelope, verify_policy, policy_signing_bytes


# Bounded tolerance for benign LAN HTTP/WSS RTT lag between server_time anchoring
# on heartbeat and immediate WSS command delivery (matches TrustedClock.reconcile).
COMMAND_TIME_SKEW_TOLERANCE = timedelta(seconds=5)


class AmbiguousRefreshError(RuntimeError):
    """Raised when a rotating refresh token had an ambiguous network outcome."""


class CommandProcessor:
    def __init__(self, cache, clock, *, device_id, child_id, period_id, changed, visible):
        self.cache, self.clock = cache, clock
        self.device_id, self.child_id = UUID(str(device_id)), UUID(str(child_id))
        self.period_id, self.changed, self.visible = period_id, changed, visible
        self.guard = asyncio.Lock()

    async def apply(self, raw, *, wipe_token=None):
        command = TypeAdapter(Command).validate_python(raw)
        if (command.device_id, command.child_id) != (self.device_id, self.child_id):
            raise ValueError('command binding mismatch')
        async with self.guard:
            key = 'command:' + str(command.command_id)
            if saved := self.cache.get(key):
                if saved['command'] != command.model_dump(mode='json'):
                    raise ValueError('conflicting command redelivery')
                return CommandAcknowledgement.model_validate(saved['ack'])
            instant = self.clock.now()
            status, error = 'applied', None
            state = self.cache.get('command_state', {'sequence': 0, 'manual_sequence': 0,
                                                    'manual_lock': False, 'grants': {}})
            notify = True
            if instant >= command.expires_at:
                status = 'expired'
            elif self.clock.uncertain or instant < command.issued_at - COMMAND_TIME_SKEW_TOLERANCE:
                status, error = 'failed', 'untrusted_command_time'
            elif command.action == 'lock_now' and not self.visible():
                status, error = 'failed', 'tray_unavailable'
            elif command.action in {'lock_now', 'unlock'}:
                if command.sequence > state['manual_sequence']:
                    state['manual_sequence'] = command.sequence
                    state['manual_lock'] = command.action == 'lock_now'
                else:
                    notify = False
            elif command.action == 'add_15m':
                if command.period_id != self.period_id():
                    status, error = 'failed', 'quota_period_mismatch'
                else:
                    state['grants'][str(command.command_id)] = {
                        'period_id': str(command.period_id), 'seconds': 900}
            elif command.action == 'schedule_exception':
                if command.sequence > state.get('schedule_sequence', 0):
                    state['schedule_sequence'] = command.sequence
                    state['schedule_until'] = command.expires_at.isoformat()
            state['sequence'] = max(state['sequence'], command.sequence)
            ack = CommandAcknowledgement(command_id=command.command_id, device_id=self.device_id,
                sequence=command.sequence, ts=instant, status=status, error_code=error)
            saved = {'command': command.model_dump(mode='json'), 'ack': ack.model_dump(mode='json')}
            if command.action == 'wipe_local_data' and status == 'applied':
                # Tombstone contains only delivery evidence. No activity/token/
                # policy survives. The scoped wipe receipt can be retried after
                # restart; no uploads or refresh are allowed after this point.
                if wipe_token:
                    saved['wipe_token'] = wipe_token
                self.cache.wipe(saved)
            else:
                self.cache.put_many({key: saved, 'command_state': state})
            if notify:
                try:
                    await self.changed(command, status)
                except Exception:
                    ack = ack.model_copy(update={'status': 'failed', 'error_code': 'command_effect_failed'})
                    saved['ack'] = ack.model_dump(mode='json')
                    if command.action != 'wipe_local_data':
                        self.cache.put(key, saved)
            return ack


class SyncEngine:
    def __init__(self, *, cache, clock, transport, identity, keys, counter, bridge,
                 on_policy, on_command, on_wipe_complete=None, diagnostic_log=None, retry_seconds=10.0,
                 heartbeat_seconds=60.0, fallback_heartbeat_seconds=45.0,
                 outbox_interval_seconds=15.0, urgent_flush_debounce_seconds=2.0):
        self.cache, self.clock, self.transport = cache, clock, transport
        self.identity, self.keys, self.counter, self.bridge = identity, keys, counter, bridge
        self.on_policy = on_policy
        self.on_wipe_complete = on_wipe_complete or (lambda: None)
        self._diagnostic_log = diagnostic_log
        self.retry_seconds = max(0.05, float(retry_seconds))
        self.heartbeat_seconds = max(0.05, float(heartbeat_seconds))
        self.fallback_heartbeat_seconds = max(0.05, float(fallback_heartbeat_seconds))
        self.outbox_interval_seconds = max(0.05, float(outbox_interval_seconds))
        self.urgent_flush_debounce_seconds = max(0.0, float(urgent_flush_debounce_seconds))
        self.policy = None
        self.online = False
        self.ws_connected = False
        self.wiped = False
        self._wiping = False
        self.io_guard = asyncio.Lock()
        self.quota_guard = asyncio.Lock()
        self.delivery_guard = asyncio.Lock()
        self.deletion_guard = asyncio.Lock()
        self.wakeup = asyncio.Event()
        self.outbox_wakeup = asyncio.Event()
        self._outbox_loop_ref = None
        self.browser_timing = None
        self.extension_enforcing = None
        self.app_inventory = None
        self._inventory_force_refresh = False
        self._browser_poll_task = None
        self._views_sync_at = None
        self._views_policy_version = None
        self.views_sync_interval_seconds = 300.0
        self.events_view_window_hours = 48
        self.commands = CommandProcessor(cache, clock, device_id=identity['device_id'],
            child_id=identity['child_id'], period_id=self.period_id, changed=on_command, visible=bridge.visible)

    def period_id(self):
        with self.counter.locked():
            period = self.counter.state.period
        return uuid5(NAMESPACE_URL, f"mmt-quota:{self.identity['child_id']}:{period}")

    def accept_policy(self, value, *, cached=False):
        envelope = SignedPolicyEnvelope.model_validate(value)
        previous = self.cache.get('policy')
        minimum = previous['policy']['policy_version'] if previous else 0
        # An expired cache is signature/binding checked at its issuance; the
        # independent trusted clock suspends ALL enforcement at runtime.
        now = envelope.policy.issued_at if cached else self.clock.now()
        policy = verify_policy(envelope, self.keys, now=now,
            expected_parent_id=UUID(self.identity['parent_id']),
            expected_child_id=UUID(self.identity['child_id']),
            expected_device_id=UUID(self.identity['device_id']), minimum_version=minimum)
        unchanged = False
        if previous and policy.policy_version == minimum:
            old = SignedPolicyEnvelope.model_validate(previous).policy
            if policy_signing_bytes(old) != policy_signing_bytes(policy):
                raise ValueError('conflicting policy version')
            unchanged = (
                self.policy is not None
                and policy_signing_bytes(self.policy) == policy_signing_bytes(policy)
            )
        if not unchanged:
            self.cache.put('policy', envelope.model_dump(mode='json'))
        self.policy = policy
        from agent.time_enforcer import TimePolicy
        self.counter.update_policy(TimePolicy(policy.daily_quotas.weekday_seconds,
            policy.daily_quotas.weekend_seconds, policy.weekly_schedule, policy.timezone))
        if not unchanged:
            self.on_policy(policy)

    async def _transport_call(self, method, path, *, token, payload, with_headers=False):
        if with_headers and hasattr(self.transport, 'request_with_headers'):
            return await self.transport.request_with_headers(method, path, token=token, json=payload)
        body = await self.transport.request(method, path, token=token, json=payload)
        if with_headers:
            headers = {k.lower(): v for k, v in (getattr(self.transport, 'last_headers', None) or {}).items()}
            return body, headers
        return body

    async def request(self, method, path, payload=None):
        return await self._request(method, path, payload=payload, with_headers=False)

    async def request_with_headers(self, method, path, payload=None):
        return await self._request(method, path, payload=payload, with_headers=True)

    async def _request(self, method, path, payload=None, *, with_headers=False):
        if self.wiped or self._wiping or self.cache.get('wiped'):
            raise ValueError('device wiped; parent enrollment required')
        tokens = self.cache.get('tokens')
        if not tokens:
            raise RuntimeError('provision device credentials first')
        try:
            response = await self._transport_call(method, path, token=tokens['access_token'], payload=payload, with_headers=with_headers)
            if self.wiped or self._wiping or self.cache.get('wiped'):
                raise ValueError('discard in-flight response after wipe')
            return response
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 401:
                raise
        # After profile erasure these secrets have no ordinary authority. The
        # pinned transport may use them only to retrieve this device's wipe.
        if await self.deletion_check(tokens):
            raise ValueError('profile deleted; local data wiped')
        # Ordinary requests remain concurrent so event/report uploads cannot
        # block urgent work. Only rotating refresh is serialized.
        async with self.io_guard:
            if self.wiped or self.cache.get('wiped'):
                raise RuntimeError('device wiped; parent enrollment required')
            current = self.cache.get('tokens')
            if current['access_token'] != tokens['access_token']:
                return await self._transport_call(method, path, token=current['access_token'], payload=payload, with_headers=with_headers)
            # Never retry a rotating refresh automatically after an ambiguous
            # network response: family reuse would revoke the replacement token.
            if self.cache.get('refresh_pending'):
                raise AmbiguousRefreshError('ambiguous refresh requires parent re-enrollment')
            self.cache.put('refresh_pending', True)
            try:
                replacement = await self.transport.request('POST', 'auth/refresh',
                    json={'refresh_token': tokens['refresh_token']})
            except httpx.ConnectError:
                # Connection was never established; refresh token was not sent to server.
                self.cache.put('refresh_pending', False)
                raise
            if any(str(replacement[k]) != self.identity[k] for k in ('device_id', 'child_id')):
                raise ValueError('refresh binding mismatch')
            self.cache.put_many({'tokens': replacement, 'refresh_pending': False})
            return await self._transport_call(method, path, token=replacement['access_token'], payload=payload, with_headers=with_headers)

    async def _deliver_wipe_ack(self, wipe_token: str, ack_payload: dict) -> None:
        """Send wipe acknowledgement before setting self.wiped=True so sibling loops
        (browser_loop/outbox_loop/websocket_loop) cannot trigger FIRST_COMPLETED teardown
        and cancel POST commands/wipe-ack in flight."""
        delays = (0.0, 0.3, 0.8)
        last_exc = None
        for delay in delays:
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                await self.transport.request('POST', 'commands/wipe-ack', token=wipe_token, json=ack_payload)
                tombstone = self.cache.get('wiped')
                if isinstance(tombstone, dict) and 'wipe_token' in tombstone:
                    tombstone.pop('wipe_token', None)
                    self.cache.put('wiped', tombstone)
                return
            except (httpx.HTTPError, OSError) as exc:
                last_exc = exc
        if last_exc is not None:
            if self._diagnostic_log is not None:
                self._diagnostic_log('wipe_ack_deferred', error_type=type(last_exc).__name__)
            raise last_exc

    async def deletion_check(self, tokens):
        async with self.deletion_guard:
            if self.wiped or self._wiping or self.cache.get('wiped'):
                return True
            try:
                result = await self.transport.request('GET', 'agent/deletion/' + self.identity['device_id'],
                    token=tokens['refresh_token'])
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 401:
                    return False
                raise
            command = TypeAdapter(Command).validate_python(result['command'])
            if command.action != 'wipe_local_data':
                raise ValueError('deletion endpoint returned a non-wipe command')
            # Authenticated server time permits an overdue offline wipe even
            # after reboot left the local trusted-time anchor uncertain.
            self.clock.reconcile(datetime.fromisoformat(result['server_time'].replace('Z', '+00:00')))
            ack = await self.commands.apply(result['command'], wipe_token=result['wipe_token'])
            if ack.status != 'applied':
                raise ValueError('wipe failed; parent recovery required')
            self._wiping = True
            try:
                await self._deliver_wipe_ack(result['wipe_token'], ack.model_dump(mode='json'))
            finally:
                self.wiped = True
                self.on_wipe_complete()
            return True

    async def upload(self):
        uploaded = False
        if not self.clock.uncertain:
            self.cache.maintain(self.clock.now())
            for kind in self.bridge.transparency:
                self.bridge.transparency[kind] = self.cache.get('transparency:' + kind, [])
        gaps = self.cache.get('collection_gaps')
        if gaps:
            await self.request('POST', 'agent/collection-health', {'gaps': gaps})
        while rows := self.cache.rows('security'):
            response = await self.request('POST', 'security/batch', {'events': [event for _, event in rows]})
            if response != {'accepted': [event['security_event_id'] for _, event in rows]}:
                raise ValueError('security receipt mismatch')
            self.cache.discard([delivery_id for delivery_id, _ in rows])
            uploaded = True
        while batch := self.cache.batch(self.identity['device_id'], self.identity['child_id']):
            quarantined = self.cache.receipt(
                batch, await self.request('POST', 'events/batch', batch.model_dump(mode='json'))
            )
            if quarantined and self._diagnostic_log is not None:
                self._diagnostic_log('outbox_events_quarantined', count=len(quarantined))
            uploaded = True
        for delivery_id, appeal in self.cache.rows('appeal', limit=100):
            await self.request('POST', 'agent/appeals', appeal)
            self.cache.discard([delivery_id])
            uploaded = True
        if self.app_inventory is not None:
            force_inv = self._inventory_force_refresh
            self._inventory_force_refresh = False
            try:
                await asyncio.to_thread(self.app_inventory.scan_installed, force=force_inv)
                pending = self.app_inventory.peek_if_changed(force=force_inv)
                if pending is not None:
                    items, sig = pending
                    await self.request('POST', 'agent/app-inventory', {'apps': items})
                    self.app_inventory.mark_uploaded(sig)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in {404, 405}:
                    raise
        return uploaded

    def schedule_allowed(self):
        state = self.cache.get('command_state', {})
        until = state.get('schedule_until')
        return bool(until and not self.clock.uncertain and self.clock.now() < datetime.fromisoformat(until))

    async def browser_loop(self):
        while not self.wiped:
            if self._wiping:
                await asyncio.sleep(0.1)
                continue
            await self._refresh_browser()
            await asyncio.sleep(1)

    async def _refresh_browser(self):
        task = self._browser_poll_task
        if task is None or task.done():
            task = asyncio.create_task(self.poll_browser())
            self._browser_poll_task = task
        try:
            await asyncio.shield(task)
        finally:
            if self._browser_poll_task is task and task.done():
                self._browser_poll_task = None

    async def poll_browser(self):
        try:
            executable = (self.bridge.foreground_app or '').lower()
            if executable in {'chrome.exe', 'msedge.exe'}:
                value, headers = await self.request_with_headers('GET', 'agent/browser-domain?browser=' + executable)
                if self.browser_timing is not None:
                    self.browser_timing.observe(value['domain'], executable)
                if headers.get('x-mmt-extension-enforcing') == '1':
                    raw_ver = headers.get('x-mmt-extension-policy-version')
                    ver = int(raw_ver) if raw_ver and raw_ver.isdigit() else None
                    self.extension_enforcing = {'browser': executable, 'policy_version': ver, 'at': time.monotonic()}
                else:
                    self.extension_enforcing = None
            else:
                if self.browser_timing is not None:
                    self.browser_timing.observe(None)
                self.extension_enforcing = None
        except (httpx.HTTPError, OSError, ValueError):
            if self.browser_timing is not None:
                self.browser_timing.observe(None)
            self.extension_enforcing = None

    def extension_handles_notice(self):
        state = self.extension_enforcing
        if not state or self.policy is None:
            return False
        if time.monotonic() - state['at'] > 5.0:
            return False
        if (self.bridge.foreground_app or '').lower() != state['browser']:
            return False
        return state['policy_version'] == self.policy.policy_version

    async def check_extension_handles_notice(self, *, timeout=0.4):
        if self.policy is None:
            return False
        executable = (self.bridge.foreground_app or '').lower()
        if executable not in {'chrome.exe', 'msedge.exe'}:
            return False
        state = self.extension_enforcing
        if (
            state
            and state['browser'] == executable
            and state['policy_version'] == self.policy.policy_version
            and time.monotonic() - state['at'] <= 0.25
        ):
            return True
        try:
            await asyncio.wait_for(self._refresh_browser(), timeout=timeout)
        except (asyncio.TimeoutError, httpx.HTTPError, OSError, ValueError):
            return False
        return self.extension_handles_notice()

    def remaining(self):
        with self.counter.locked():
            period = self.counter.state.period
            used_seconds = self.counter.state.used_seconds
            counter_policy = self.counter.policy
        period_uuid = uuid5(NAMESPACE_URL, f"mmt-quota:{self.identity['child_id']}:{period}")
        snapshot = self.cache.get('quota')
        if snapshot and snapshot['period_id'] == str(period_uuid):
            delta = max(0, used_seconds - snapshot['local_baseline'])
            return max(0, snapshot['remaining_seconds'] - delta)
        day = datetime.fromisoformat(period).weekday()
        quota = counter_policy.weekend_seconds if day >= 5 else counter_policy.weekday_seconds
        return max(0, quota - used_seconds)

    async def cycle(self, *, include_uploads=True):
        if not self.online or self.clock.uncertain:
            status = await self.request('GET', 'agent/status')
            if any(status[k] != self.identity[k] for k in ('device_id', 'child_id')):
                raise ValueError('server status binding mismatch')
            instant = datetime.fromisoformat(status['server_time'].replace('Z', '+00:00'))
            self.clock.reconcile(instant)
            # Preserve and reconcile old periods before permitting a new reset.
            observations = [dict(day=day, used_seconds=seconds) for day, seconds in self.cache.get('usage', {}).items()]
            for start in range(0, len(observations), 31):
                await self.request('POST', 'agent/usage', observations[start:start+31])
            # Fetch the effective zone before the first heartbeat. Otherwise a
            # policy changed during an outage can leave peers retrying different
            # period IDs forever. Old cumulative periods are already reconciled.
            self.accept_policy(await self.request('GET', 'policy'))
            from agent.local_cache import SQLiteCounterStore
            self.counter.reconcile_server_state(
                instant=instant,
                reset_state=status.get('quota_reset'),
                usage_by_day=self.cache.get('usage', {}),
                store=SQLiteCounterStore(self.cache),
            )
        if self.policy is None:
            # CA + SPKI validated before this authenticated server time is read.
            value = await self.request('GET', 'policy')
            # First provisioning must supply a trusted time anchor; never use
            # an unsigned local wall clock as policy verification authority.
            self.accept_policy(value)
        response = await self.quota_heartbeat()
        if response.latest_policy_version != self.policy.policy_version:
            self.accept_policy(await self.request('GET', 'policy'))
        for command in response.commands:
            await self.deliver(command.model_dump(mode='json'))
            if self.wiped:
                return
        if include_uploads:
            await self.sync_outbox_and_views()

    async def sync_outbox_and_views(self, *, force_views=True):
        uploaded = await self.upload()
        now_mono = time.monotonic()
        current_version = self.policy.policy_version if self.policy is not None else None
        views_due = (
            force_views
            or uploaded
            or self._views_sync_at is None
            or current_version != self._views_policy_version
            or (now_mono - self._views_sync_at) >= self.views_sync_interval_seconds
        )
        if not views_due:
            return
        since_param = ''
        if not self.clock.uncertain:
            cutoff = (self.clock.now() - timedelta(hours=self.events_view_window_hours)).timestamp()
            since_param = f'&since_ts={cutoff:.3f}'
        for kind in ('events', 'audit', 'requests'):
            # Bounded companion views: events cover the recent 48-hour window (all of
            # today in any household timezone/DST) instead of re-fetching 90 days every minute.
            rows, offset = [], 0
            page_limit = 500
            max_pages = 4 if kind == 'events' else 10
            extra = since_param if kind == 'events' else ''
            for _ in range(max_pages):
                page = await self.request('GET', f'agent/transparency/{kind}?offset={offset}&limit={page_limit}{extra}')
                rows.extend(page)
                if len(page) < page_limit:
                    break
                offset += page_limit
            self.bridge.transparency[kind] = rows
            self.cache.put('transparency:' + kind, rows)
        self._views_sync_at = now_mono
        self._views_policy_version = current_version

    async def quota_heartbeat(self):
        async with self.quota_guard:
            return await self._quota_heartbeat()

    async def _quota_heartbeat(self):
        with self.counter.locked():
            usage = int(self.counter.state.used_seconds)
            period_uuid = uuid5(NAMESPACE_URL, f"mmt-quota:{self.identity['child_id']}:{self.counter.state.period}")
        state = self.cache.get('command_state', {'sequence': 0})
        acknowledgements = [row[1] for row in self.cache.rows('ack', limit=100)]
        payload = HeartbeatRequest(device_id=self.identity['device_id'], child_id=self.identity['child_id'],
            ts=self.clock.now(), policy_version=self.policy.policy_version, period_id=period_uuid,
            local_used_seconds=usage, last_command_sequence=state['sequence'], tray_visible=self.bridge.visible(),
            acknowledgements=acknowledgements)
        response = HeartbeatResponse.model_validate(await self.request('POST', 'heartbeat', payload.model_dump(mode='json')))
        if (str(response.device_id), str(response.child_id)) != (self.identity['device_id'], self.identity['child_id']):
            raise ValueError('heartbeat binding mismatch')
        self.clock.reconcile(response.server_time)
        if response.quota.period_id != payload.period_id:
            raise ValueError('quota period mismatch')
        # Freeze local baseline at the amount SENT, not the usage after the
        # network roundtrip: usage accrued in flight remains unacknowledged.
        self.cache.put('quota', {**response.quota.model_dump(mode='json'),
                                'local_baseline': usage})
        self.cache.discard(ack.command_id for ack in payload.acknowledgements)
        was_offline = not self.online
        self.online = True
        if was_offline:
            self.notify_outbox()
        return response

    def notify_outbox(self):
        """Thread-safe signal to wake outbox_loop for prompt batched delivery."""
        loop = self._outbox_loop_ref
        if loop is None:
            self.outbox_wakeup.set()
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self.outbox_wakeup.set()
        elif not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self.outbox_wakeup.set)
            except RuntimeError:
                pass

    async def deliver(self, value):
        async with self.delivery_guard:
            return await self._deliver(value)

    async def _deliver(self, value):
        if tombstone := self.cache.get('wiped'):
            if tombstone['command']['command_id'] == value['command_id']:
                return CommandAcknowledgement.model_validate(tombstone['ack'])
            raise ValueError('device has been wiped')
        ticket = None
        if value['action'] == 'wipe_local_data':
            ticket = await self.request('POST', f"commands/{value['command_id']}/wipe-ticket")
        ack = await self.commands.apply(value, wipe_token=ticket['wipe_token'] if ticket else None)
        wipe = value['action'] == 'wipe_local_data' and ack.status == 'applied'
        if wipe:
            self._wiping = True
            try:
                await self._deliver_wipe_ack(ticket['wipe_token'], ack.model_dump(mode='json'))
            finally:
                self.wiped = True
                self.on_wipe_complete()
            return ack
        self.cache.enqueue('ack', ack.model_dump(mode='json'), ack.command_id)
        self.wakeup.set()
        # Immediate ack is best effort; heartbeat retries the durable receipt.
        try:
            await self.request('POST', 'commands/ack', ack.model_dump(mode='json'))
        except (httpx.HTTPError, OSError, ValueError, AmbiguousRefreshError):
            pass
        if value['action'] == 'add_15m' and ack.status == 'applied':
            # Obtain the authoritative shared budget immediately, even while
            # another task drains an offline outbox. Never add 900 locally and
            # then add it a second time when the server snapshot arrives.
            await self.quota_heartbeat()
        return ack

    async def heartbeat_loop(self):
        while True:
            self.wakeup.clear()
            started = time.monotonic()
            failed = False
            try:
                await self.cycle(include_uploads=False)
            except (httpx.HTTPError, OSError, ValueError, AmbiguousRefreshError) as exc:
                self.online = False
                failed = True
                if self._diagnostic_log is not None:
                    self._diagnostic_log(
                        'heartbeat_failed',
                        error_type=type(exc).__name__,
                        detail=str(exc)[:180],
                    )
            if self.wiped:
                return
            if failed:
                interval = self.retry_seconds
            elif self.ws_connected:
                interval = self.heartbeat_seconds
            else:
                # Without a live WSS policy-update channel, poll slightly inside
                # the 60s SLA so worst-case publish + HTTPS + reload stays <=60s.
                interval = min(self.heartbeat_seconds, self.fallback_heartbeat_seconds)
            try:
                await asyncio.wait_for(self.wakeup.wait(), timeout=max(0, interval - (time.monotonic() - started)))
            except TimeoutError:
                pass

    async def outbox_loop(self):
        self._outbox_loop_ref = asyncio.get_running_loop()
        consecutive_failures = 0
        while not self.wiped:
            if self._wiping:
                await asyncio.sleep(0.1)
                continue
            self.outbox_wakeup.clear()
            failed = False
            try:
                await self.sync_outbox_and_views(force_views=False)
                consecutive_failures = 0
            except (httpx.HTTPError, OSError, ValueError, AmbiguousRefreshError):
                self.online = False
                failed = True
                consecutive_failures += 1
            if self.wiped:
                return
            if failed:
                backoff = min(60.0, self.retry_seconds * (2 ** min(consecutive_failures - 1, 3)))
                # While offline, avoid spinning on every enqueued event; wait out backoff
                # (reconnect via heartbeat_loop still wakes outbox promptly once online).
                await asyncio.sleep(backoff)
            else:
                try:
                    await asyncio.wait_for(self.outbox_wakeup.wait(), timeout=self.outbox_interval_seconds)
                    if not self.wiped and self.urgent_flush_debounce_seconds > 0:
                        await asyncio.sleep(self.urgent_flush_debounce_seconds)
                except TimeoutError:
                    pass

    async def handle_ws_message(self, payload):
        if isinstance(payload, dict) and payload.get('type') == 'policy_updated':
            device_id = payload.get('device_id')
            if device_id is not None and str(device_id) != self.identity['device_id']:
                raise ValueError('policy notification binding mismatch')
            latest = payload.get('policy_version')
            if self.policy is None or (isinstance(latest, int) and latest > self.policy.policy_version):
                self.wakeup.set()
            return False
        if isinstance(payload, dict) and payload.get('type') == 'inventory_refresh':
            device_id = payload.get('device_id')
            if device_id is not None and str(device_id) != self.identity['device_id']:
                raise ValueError('inventory notification binding mismatch')
            self._inventory_force_refresh = True
            self.notify_outbox()
            return False
        await self.deliver(payload)
        return True

    async def websocket_loop(self):
        had_disconnect = False
        backoff = 1.0
        while not self.wiped:
            if self._wiping:
                await asyncio.sleep(0.1)
                continue
            try:
                tokens = self.cache.get('tokens')
                if not tokens:
                    await asyncio.sleep(1)
                    continue
                async with self.transport.commands(tokens['access_token']) as socket:
                    self.ws_connected = True
                    backoff = 1.0
                    if had_disconnect:
                        # Catch up on any policy published while WSS was down.
                        had_disconnect = False
                        self.wakeup.set()
                    async for message in socket:
                        import json
                        await self.handle_ws_message(json.loads(message))
                        if self.wiped:
                            return
                was_connected = self.ws_connected
                self.ws_connected = False
                had_disconnect = True
                if was_connected or self.online:
                    self.wakeup.set()
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2.0)
            except (OSError, ValueError, httpx.HTTPError, WebSocketException, AmbiguousRefreshError):
                was_connected = self.ws_connected
                self.ws_connected = False
                had_disconnect = True
                # Wake heartbeat_loop so expired access tokens refresh promptly
                # without clobbering HTTP-owned self.online state.
                if was_connected or backoff <= 2.0:
                    self.wakeup.set()
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2.0)
