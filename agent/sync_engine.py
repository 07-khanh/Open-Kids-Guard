"""One async transport, durable outbox, policy verification and command state.

Overall usage is cumulative per-device, independent of attributed event batches.
Shared server snapshots are baselines, never copied into the local usage counter.
"""
import asyncio
import time
from datetime import datetime, timedelta
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

import httpx
from pydantic import TypeAdapter
from websockets.exceptions import WebSocketException

from shared.contracts.commands import Command, CommandAcknowledgement, HeartbeatRequest, HeartbeatResponse
from shared.contracts.events import ActivityBatch, DeliveredEvent
from shared.contracts.policy import SignedPolicyEnvelope, verify_policy, policy_signing_bytes


# Bounded tolerance for benign LAN HTTP/WSS RTT lag between server_time anchoring
# on heartbeat and immediate WSS command delivery (matches TrustedClock.reconcile).
COMMAND_TIME_SKEW_TOLERANCE = timedelta(seconds=5)


def _parse_iso_dt(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None


def _http_error_detail(exc: httpx.HTTPStatusError) -> str:
    """Extract normalized lowercase server error detail without logging raw user payloads."""
    try:
        body = exc.response.json()
        if isinstance(body, dict) and 'detail' in body:
            detail = body['detail']
            if isinstance(detail, str):
                return detail.strip().lower()
            return str(detail).strip().lower()
    except Exception:
        pass
    try:
        return (exc.response.text or '').strip().lower()[:160]
    except Exception:
        return ''


def _is_network_or_server_error(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TransportError, OSError, AmbiguousRefreshError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code >= 500 or code in {401, 408, 429}
    return False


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
                    snap = self.cache.get('quota')
                    snap_time = _parse_iso_dt(snap.get('server_time')) if isinstance(snap, dict) else None
                    already_in_snap = bool(
                        isinstance(snap, dict)
                        and snap.get('period_id') == str(command.period_id)
                        and snap_time is not None
                        and command.issued_at <= snap_time
                    )
                    state['grants'][str(command.command_id)] = {
                        'period_id': str(command.period_id),
                        'seconds': 900,
                        'issued_at': command.issued_at.isoformat(),
                        'sequence': int(command.sequence),
                        'pending_snapshot': not already_in_snap,
                    }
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
        self.policy_sync_ok = True
        self.last_policy_sync_error = None
        self.ws_connected = False
        self.wiped = False
        self._wiping = False
        self._last_outbox_hb_probe = float('-inf')
        self._outbox_deferred = False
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

    def _log_diag(self, event: str, **fields) -> None:
        if self._diagnostic_log is not None:
            self._diagnostic_log(event, **fields)

    def _request_connectivity_check(self) -> None:
        """Throttle heartbeat wakeups triggered by outbox network/5xx errors."""
        now_mono = time.monotonic()
        if now_mono - self._last_outbox_hb_probe >= self.retry_seconds:
            self._last_outbox_hb_probe = now_mono
            self.wakeup.set()

    def _is_recoverable_422(self, kind: str, detail: str, payload: dict | None = None) -> bool:
        if 'future' in detail:
            return True
        if kind == 'security' and 'retention window' in detail and isinstance(payload, dict):
            ev_ts = _parse_iso_dt(payload.get('ts'))
            if self.clock.uncertain:
                return True
            if ev_ts is not None and ev_ts > self.clock.now():
                return True
        return False

    def _is_permanent_409(self, detail: str) -> bool:
        return 'conflict' in detail

    async def _upload_security_rows(self) -> tuple[bool, bool]:
        """Upload security events; isolate per-item on HTTP 422/409 without blocking valid rows."""
        uploaded = False
        deferred = False
        skipped_ids: set[str] = set()
        while True:
            rows = [r for r in self.cache.rows('security') if r[0] not in skipped_ids]
            if not rows:
                break
            try:
                response = await self.request('POST', 'security/batch', {'events': [event for _, event in rows]})
                if response != {'accepted': [event['security_event_id'] for _, event in rows]}:
                    raise ValueError('security receipt mismatch')
                self.cache.discard([delivery_id for delivery_id, _ in rows])
                uploaded = True
                continue
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if code not in {422, 409}:
                    raise
                # Isolate offending item(s) one-by-one so valid security events still deliver.
                for delivery_id, event in rows:
                    try:
                        single = await self.request('POST', 'security/batch', {'events': [event]})
                        if single != {'accepted': [event['security_event_id']]}:
                            raise ValueError('security receipt mismatch')
                        self.cache.discard([delivery_id])
                        uploaded = True
                    except httpx.HTTPStatusError as item_exc:
                        item_code = item_exc.response.status_code
                        if item_code not in {422, 409}:
                            raise
                        detail = _http_error_detail(item_exc)
                        if item_code == 422 and not self._is_recoverable_422('security', detail, event):
                            self.cache.quarantine('security', [(delivery_id, 'http_422')])
                            self._log_diag('outbox_item_quarantined', kind='security', status_code=422)
                        elif item_code == 409 and self._is_permanent_409(detail):
                            self.cache.quarantine('security', [(delivery_id, 'http_409_conflict')])
                            self._log_diag('outbox_item_quarantined', kind='security', status_code=409)
                        else:
                            deferred = True
                            skipped_ids.add(delivery_id)
                            self._log_diag('outbox_item_deferred', kind='security', status_code=item_code)
                            if item_code == 422 and 'future' in detail:
                                self._request_connectivity_check()
                if deferred or not uploaded:
                    break
        return uploaded, deferred

    async def _upload_activity_rows(self) -> tuple[bool, bool]:
        """Upload activity batches; bisect/isolate per-item on whole-batch HTTP 422/409."""
        uploaded = False
        deferred = False
        skipped_ids: set[str] = set()
        while True:
            raw_rows = [r for r in self.cache.rows('activity') if r[0] not in skipped_ids]
            if not raw_rows:
                break
            batch = ActivityBatch(
                batch_id=uuid4(),
                device_id=self.identity['device_id'],
                child_id=self.identity['child_id'],
                events=tuple(
                    DeliveredEvent(idempotency_key=key, **value) if 'event' in value else
                    DeliveredEvent(idempotency_key=key, event=value)
                    for key, value in raw_rows
                ),
            )
            try:
                quarantined = self.cache.receipt(
                    batch, await self.request('POST', 'events/batch', batch.model_dump(mode='json'))
                )
                if quarantined:
                    self._log_diag('outbox_events_quarantined', count=len(quarantined))
                uploaded = True
                continue
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if code not in {422, 409}:
                    raise
                for key, value in raw_rows:
                    single_batch = ActivityBatch(
                        batch_id=uuid4(),
                        device_id=self.identity['device_id'],
                        child_id=self.identity['child_id'],
                        events=(
                            DeliveredEvent(idempotency_key=key, **value) if 'event' in value else
                            DeliveredEvent(idempotency_key=key, event=value),
                        ),
                    )
                    try:
                        quarantined = self.cache.receipt(
                            single_batch,
                            await self.request('POST', 'events/batch', single_batch.model_dump(mode='json')),
                        )
                        if quarantined:
                            self._log_diag('outbox_events_quarantined', count=len(quarantined))
                        uploaded = True
                    except httpx.HTTPStatusError as item_exc:
                        item_code = item_exc.response.status_code
                        if item_code not in {422, 409}:
                            raise
                        detail = _http_error_detail(item_exc)
                        if item_code == 422 and not self._is_recoverable_422('activity', detail):
                            self.cache.quarantine('activity', [(key, 'http_422')])
                            self._log_diag('outbox_item_quarantined', kind='activity', status_code=422)
                        elif item_code == 409 and self._is_permanent_409(detail):
                            self.cache.quarantine('activity', [(key, 'http_409_conflict')])
                            self._log_diag('outbox_item_quarantined', kind='activity', status_code=409)
                        else:
                            deferred = True
                            skipped_ids.add(key)
                            self._log_diag('outbox_item_deferred', kind='activity', status_code=item_code)
                            if item_code == 422 and 'future' in detail:
                                self._request_connectivity_check()
                if deferred or not uploaded:
                    break
        return uploaded, deferred

    async def upload(self):
        uploaded = False
        deferred = False
        if not self.clock.uncertain:
            self.cache.maintain(self.clock.now())
            for kind in self.bridge.transparency:
                self.bridge.transparency[kind] = self.cache.get('transparency:' + kind, [])
        gaps = self.cache.get('collection_gaps')
        if gaps:
            try:
                await self.request('POST', 'agent/collection-health', {'gaps': gaps})
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {422, 409}:
                    deferred = True
                    self._log_diag('outbox_collection_health_rejected', status_code=exc.response.status_code)
                else:
                    raise
        sec_uploaded, sec_deferred = await self._upload_security_rows()
        uploaded = uploaded or sec_uploaded
        deferred = deferred or sec_deferred
        act_uploaded, act_deferred = await self._upload_activity_rows()
        uploaded = uploaded or act_uploaded
        deferred = deferred or act_deferred
        for delivery_id, appeal in self.cache.rows('appeal', limit=100):
            try:
                await self.request('POST', 'agent/appeals', appeal)
                self.cache.discard([delivery_id])
                uploaded = True
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if code == 422:
                    self.cache.quarantine('appeal', [(delivery_id, 'http_422')])
                    self._log_diag('outbox_item_quarantined', kind='appeal', status_code=422)
                elif code == 409:
                    detail = _http_error_detail(exc)
                    if self._is_permanent_409(detail):
                        self.cache.quarantine('appeal', [(delivery_id, 'http_409_conflict')])
                        self._log_diag('outbox_item_quarantined', kind='appeal', status_code=409)
                    else:
                        deferred = True
                        self._log_diag('outbox_item_deferred', kind='appeal', status_code=409)
                else:
                    raise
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
                code = exc.response.status_code
                if code in {404, 405}:
                    pass
                elif code in {422, 409}:
                    deferred = True
                    self._log_diag('outbox_inventory_rejected', status_code=code)
                else:
                    raise
        self._outbox_deferred = deferred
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

    def _unreflected_local_grants(self, current_period: str, snapshot: dict | None) -> int:
        """Sum applied current-period local grants not yet reflected in `snapshot`."""
        grants = self.cache.get('command_state', {}).get('grants', {})
        if not isinstance(grants, dict) or not grants:
            return 0
        snapshot_matches = isinstance(snapshot, dict) and snapshot.get('period_id') == current_period
        if not snapshot_matches:
            return sum(
                int(entry['seconds'])
                for entry in grants.values()
                if isinstance(entry, dict)
                and entry.get('period_id') == current_period
                and isinstance(entry.get('seconds'), (int, float))
                and entry['seconds'] > 0
            )
        synced_ids = set(snapshot.get('synced_grant_ids') or ())
        snap_time = _parse_iso_dt(snapshot.get('server_time'))
        total = 0
        for cmd_id, entry in grants.items():
            if not isinstance(entry, dict) or entry.get('period_id') != current_period:
                continue
            secs = entry.get('seconds')
            if not isinstance(secs, (int, float)) or secs <= 0:
                continue
            if cmd_id in synced_ids:
                continue
            issued_at = _parse_iso_dt(entry.get('issued_at'))
            if snap_time is not None and issued_at is not None:
                # Server inserts QuotaGrant at command creation (issued_at), so any
                # snapshot with server_time >= issued_at already includes this grant.
                if issued_at <= snap_time:
                    continue
                total += int(secs)
            elif entry.get('pending_snapshot') is True:
                total += int(secs)
        return total

    def daily_limit_seconds(self) -> int:
        """Effective daily quota limit consistent across enforcement and Child Tray."""
        with self.counter.locked():
            period = self.counter.state.period
            counter_policy = self.counter.policy
        current_period = str(uuid5(NAMESPACE_URL, f"mmt-quota:{self.identity['child_id']}:{period}"))
        day = datetime.fromisoformat(period).weekday()
        base = int(counter_policy.weekend_seconds if day >= 5 else counter_policy.weekday_seconds)
        snapshot = self.cache.get('quota')
        unreflected = self._unreflected_local_grants(current_period, snapshot)
        if isinstance(snapshot, dict) and snapshot.get('period_id') == current_period:
            eff = snapshot.get('limit_seconds')
            if eff is None:
                eff = snapshot.get('effective_limit_seconds')
            if isinstance(eff, (int, float)) and eff >= 0:
                return int(eff) + unreflected
        return base + unreflected

    def remaining(self):
        with self.counter.locked():
            period = self.counter.state.period
            used_seconds = self.counter.state.used_seconds
            counter_policy = self.counter.policy
        current_period = str(uuid5(NAMESPACE_URL, f"mmt-quota:{self.identity['child_id']}:{period}"))
        snapshot = self.cache.get('quota')
        unreflected = self._unreflected_local_grants(current_period, snapshot)
        if isinstance(snapshot, dict) and snapshot.get('period_id') == current_period:
            delta = max(0, used_seconds - snapshot['local_baseline'])
            if 'limit_seconds' in snapshot and 'used_seconds' in snapshot:
                return max(0, (snapshot['limit_seconds'] + unreflected) - (snapshot['used_seconds'] + delta))
            return max(0, snapshot['remaining_seconds'] + unreflected - delta)
        day = datetime.fromisoformat(period).weekday()
        quota = counter_policy.weekend_seconds if day >= 5 else counter_policy.weekday_seconds
        return max(0, quota + unreflected - used_seconds)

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
            try:
                self.accept_policy(await self.request('GET', 'policy'))
                self.policy_sync_ok = True
                self.last_policy_sync_error = None
            except (httpx.HTTPError, OSError, ValueError, AmbiguousRefreshError) as exc:
                if self.policy is None or _is_network_or_server_error(exc):
                    raise
                self.policy_sync_ok = False
                self.last_policy_sync_error = type(exc).__name__
                self._log_diag(
                    'policy_sync_failed',
                    error_type=type(exc).__name__,
                    status_code=exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None,
                )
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
            try:
                self.accept_policy(await self.request('GET', 'policy'))
                self.policy_sync_ok = True
                self.last_policy_sync_error = None
            except (httpx.HTTPError, OSError, ValueError, AmbiguousRefreshError) as exc:
                # Heartbeat just succeeded: Server is reachable, but policy sync failed.
                # Keep previous verified policy active and preserve self.online=True while
                # logging the sync failure for prompt retry.
                self.policy_sync_ok = False
                self.last_policy_sync_error = type(exc).__name__
                self._log_diag(
                    'policy_sync_failed',
                    error_type=type(exc).__name__,
                    status_code=exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None,
                    target_version=response.latest_policy_version,
                )
        else:
            self.policy_sync_ok = True
            self.last_policy_sync_error = None
        for command in response.commands:
            try:
                await self.deliver(command.model_dump(mode='json'))
            except ValueError as exc:
                self._log_diag('command_delivery_failed', error_type=type(exc).__name__)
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
        synced_grants = sorted(
            cid for cid, entry in self.cache.get('command_state', {}).get('grants', {}).items()
            if isinstance(entry, dict) and entry.get('period_id') == str(payload.period_id)
        )
        self.cache.put('quota', {
            **response.quota.model_dump(mode='json'),
            'local_baseline': usage,
            'server_time': response.server_time.isoformat(),
            'synced_grant_ids': synced_grants,
        })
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
            # another task drains an offline outbox. If the network drops right
            # after command delivery, local remaining() honors the unreflected
            # grant safely until the next heartbeat refreshes the server snapshot.
            try:
                await self.quota_heartbeat()
            except (httpx.HTTPError, OSError, ValueError, AmbiguousRefreshError) as exc:
                self._log_diag('post_grant_heartbeat_deferred', error_type=type(exc).__name__)
                self.wakeup.set()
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
                self._log_diag(
                    'heartbeat_failed',
                    error_type=type(exc).__name__,
                    status_code=exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None,
                    detail=str(exc)[:180],
                )
            if self.wiped:
                return
            if failed or not self.policy_sync_ok:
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
                if self._outbox_deferred:
                    consecutive_failures += 1
                    failed = True
                else:
                    consecutive_failures = 0
            except (httpx.HTTPError, OSError, ValueError, AmbiguousRefreshError) as exc:
                # Never clobber heartbeat-owned self.online from outbox_loop.
                # For genuine network/5xx/auth failures, wake heartbeat_loop (throttled)
                # so the authoritative heartbeat path verifies server connectivity.
                failed = True
                consecutive_failures += 1
                status_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
                if _is_network_or_server_error(exc):
                    self._log_diag(
                        'outbox_network_error',
                        error_type=type(exc).__name__,
                        status_code=status_code,
                        failures=consecutive_failures,
                    )
                    self._request_connectivity_check()
                else:
                    self._log_diag(
                        'outbox_rejected',
                        error_type=type(exc).__name__,
                        status_code=status_code,
                        failures=consecutive_failures,
                    )
            if self.wiped:
                return
            if failed:
                backoff = min(60.0, self.retry_seconds * (2 ** min(consecutive_failures - 1, 3)))
                # Wait out backoff, but still allow an explicit reconnect wakeup
                # (when heartbeat transitions offline -> online) to resume promptly.
                try:
                    await asyncio.wait_for(self.outbox_wakeup.wait(), timeout=backoff)
                except TimeoutError:
                    pass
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
