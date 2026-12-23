"""Authenticated session-scoped HTTP IPC and acknowledged desktop operations."""
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, HTTPException, Response
from pydantic import Field

from agent.time_enforcer import SessionObservation
from shared.contracts.base import Contract, ProcessName
from shared.contracts.ipc import (LocalSession, require_local_session, ChildAppeal,
    TrayHeartbeat, RemainingTime, AppealReceipt, TrayState, BlockExplanation)


class Observation(TrayHeartbeat):
    unlocked: bool = False
    idle_seconds: float = Field(default=300, ge=0, allow_inf_nan=False)
    foreground_app: ProcessName | None = None
    foreground_pid: int | None = Field(default=None, ge=1)


class DisplayReceipt(Contract):
    message_id: UUID
    displayed: bool
    disposition: Literal['displayed', 'updated', 'deduplicated', 'suppressed', 'failed'] | None = None


class CompanionBridge:
    """Thread-safe service side; no device credential or Tk object enters IPC."""
    def __init__(self, session, *, monotonic=time.monotonic):
        self.session, self.monotonic = session, monotonic
        self.last_seen = None
        self.icon_visible = False
        self.started = monotonic()
        self.observation = SessionObservation(False, 300)
        self.foreground_app = None
        self.foreground_pid = None
        self.policy_id = None
        self.timezone = 'Asia/Ho_Chi_Minh'
        self.child_dashboard_url = None
        self.daily_limit_seconds = None
        self.messages = deque(maxlen=100)
        self.pending = {}
        self.lock_guard = threading.RLock()
        self.stopped = False
        self.remaining = None
        self.transparency = {'events': [], 'audit': [], 'requests': []}
        self.appeal_sink = None
        self.on_pickup = lambda: None
        self.last_notice_latency_ms = None
        self.last_notice_disposition = None
        self.notice_latencies_ms = deque(maxlen=50)

    def visible(self):
        with self.lock_guard:
            return (not self.stopped and self.icon_visible and self.last_seen is not None
                    and self.monotonic() - self.last_seen <= 6)

    def recover(self):
        # The UI re-adds its icon on TaskbarCreated and each health check. No
        # service-session GUI calls or counterfeit liveness during recovery.
        return None

    def heartbeat(self, body):
        if body.session_id != self.session.session_id:
            raise HTTPException(403, 'Session mismatch')
        with self.lock_guard:
            self.last_seen, self.icon_visible = self.monotonic(), body.icon_visible
            self.observation = SessionObservation(body.unlocked, body.idle_seconds)
            self.foreground_app = body.foreground_app
            self.foreground_pid = body.foreground_pid
        self.on_pickup()
        return TrayState(session_id=body.session_id, state='visible' if self.visible() else 'recovering')

    def observe(self):
        if not self.visible():
            return SessionObservation(False, 300)
        return self.observation

    def _last_seen_age_ms(self):
        with self.lock_guard:
            if self.last_seen is None:
                return None
            return round(max(0.0, self.monotonic() - self.last_seen) * 1000)

    def send(self, kind, *, name='mmt-agent.exe', reason='', author='Phụ huynh', timeout=2, reason_code='parent_rule'):
        if not self.visible():
            age_ms = self._last_seen_age_ms()
            raise RuntimeError(
                f'visible companion required (kind={kind}, stopped={self.stopped}, '
                f'icon_visible={self.icon_visible}, last_seen_age_ms={age_ms})'
            )
        started = self.monotonic()
        message_id = str(uuid4())
        receipt = threading.Event()
        result = []
        message = dict(message_id=message_id, kind=kind, name=name, reason=reason, author=author)
        if kind == 'explanation' and self.policy_id:
            message['explanation'] = BlockExplanation(explanation_id=message_id,
                session_id=self.session.session_id, target_type='app' if name.lower().endswith('.exe') else 'domain',
                subject=name, reason_code=reason_code, policy_id=self.policy_id).model_dump(mode='json')
        with self.lock_guard:
            if len(self.messages) == self.messages.maxlen:
                raise RuntimeError(f'companion message queue full (kind={kind}, queue_depth={len(self.messages)})')
            self.pending[message_id] = (receipt, result)
            self.messages.append(message)
            queue_depth = len(self.messages)
        try:
            waited = receipt.wait(timeout)
            elapsed_ms = round(max(0.0, self.monotonic() - started) * 1000)
            displayed = result[0] if result else None
            disposition = result[1] if len(result) > 1 else None
            accepted = (
                waited and (
                    displayed is True
                    or (kind == 'explanation' and disposition in {'deduplicated', 'suppressed'} and self.visible())
                )
            )
            if not accepted:
                age_ms = self._last_seen_age_ms()
                detail = (
                    f'receipt_timeout (timeout_s={timeout})'
                    if not waited
                    else f'displayed={displayed}' + (f', disposition={disposition}' if disposition else '')
                )
                raise RuntimeError(
                    f'companion did not display/execute operation: {detail} '
                    f'(kind={kind}, elapsed_ms={elapsed_ms}, queue_depth={queue_depth}, '
                    f'visible={self.visible()}, stopped={self.stopped}, last_seen_age_ms={age_ms})'
                )
            with self.lock_guard:
                self.last_notice_latency_ms = elapsed_ms
                self.last_notice_disposition = disposition or ('displayed' if displayed else 'failed')
                self.notice_latencies_ms.append(elapsed_ms)
        finally:
            with self.lock_guard:
                self.pending.pop(message_id, None)
                self.messages = deque((m for m in self.messages if m['message_id'] != message_id), maxlen=100)

    def notice(self, decision):
        self.send('explanation', name=decision.name, reason=decision.reason, author=decision.author)

    def lock(self):
        self.send('native_lock')

    def acknowledge(self, value):
        with self.lock_guard:
            if pending := self.pending.get(str(value.message_id)):
                receipt, result = pending
                result[:] = [value.displayed, value.disposition]
                receipt.set()

    def stop(self):
        with self.lock_guard:
            self.stopped = True
            for receipt, _ in self.pending.values():
                receipt.set()


def create_ipc(bridge):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware('http')
    async def authenticate(request: Request, call_next):
        try:
            require_local_session(bridge.session, peer_host=request.client.host,
                host_header=request.headers.get('host'), origin=request.headers.get('origin'),
                authorization=request.headers.get('authorization'),
                session_id=UUID(request.headers.get('x-mmt-session-id', '')),
                windows_session_id=int(request.headers.get('x-mmt-windows-session-id', '-1')))
            if bridge.stopped:
                raise PermissionError('session stopped')
            if int(request.headers.get('content-length', '0')) > 16384:
                return Response(status_code=413)
        except (ValueError, PermissionError, AttributeError):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.post('/v1/tray/heartbeat')
    def heartbeat(body: Observation):
        return bridge.heartbeat(body)

    @app.get('/v1/tray/remaining-time', response_model=RemainingTime)
    def remaining():
        if bridge.remaining is None:
            raise HTTPException(503, 'Awaiting authenticated policy')
        return bridge.remaining

    @app.get('/v1/tray/block-explanation')
    def explanation():
        with bridge.lock_guard:
            return next((message['explanation'] for message in bridge.messages if 'explanation' in message), Response(status_code=204))

    @app.get('/v1/tray/operations')
    def operation():
        with bridge.lock_guard:
            return bridge.messages[0] if bridge.messages else Response(status_code=204)

    @app.get('/v1/tray/context')
    def context():
        return {
            'timezone': bridge.timezone,
            'child_dashboard_url': bridge.child_dashboard_url,
            'daily_limit_seconds': bridge.daily_limit_seconds,
        }

    @app.post('/v1/tray/display-receipt', status_code=204)
    def receipt(body: DisplayReceipt):
        bridge.acknowledge(body)

    @app.post('/v1/tray/appeals', response_model=AppealReceipt)
    def appeal(body: ChildAppeal):
        if body.session_id != bridge.session.session_id:
            raise HTTPException(403, 'Session mismatch')
        if bridge.appeal_sink is None:
            raise HTTPException(503, 'Appeal storage unavailable')
        from agent.local_cache import QueuePressure
        try:
            bridge.appeal_sink(body)
        except QueuePressure:
            raise HTTPException(503, 'Collection degraded; request not stored, please retry') from None
        return AppealReceipt(request_id=body.request_id)

    @app.get('/v1/tray/transparency/{kind}')
    def transparency(kind: str):
        if kind not in bridge.transparency:
            raise HTTPException(404, 'Unknown report')
        return bridge.transparency[kind]

    return app
