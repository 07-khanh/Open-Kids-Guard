"""Extraction-sensitive startup, shutdown and shared-state regression tests."""

import asyncio
from contextlib import contextmanager
import importlib
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from app import bootstrap
from app.routers import control, dashboard_ws, relay
from app.services import alerts, children, requests, resets
from app.services.realtime import manager


def test_bootstrap_preserves_db_then_migration_then_discovery_order(monkeypatch):
    calls = []
    monkeypatch.setattr(bootstrap.models.Base.metadata, "create_all", lambda **kw: calls.append("tables"))
    monkeypatch.setattr(bootstrap, "auto_migrate_db", lambda: calls.append("legacy_setup"))
    discovery = SimpleNamespace(start_discovery_responder=lambda **kw: calls.append(("discovery", kw)))
    monkeypatch.setitem(bootstrap.sys.modules, "lan_discovery", discovery)

    bootstrap.initialize_backend()

    assert calls == ["tables", "legacy_setup", ("discovery", {"http_port": 8008})]


def test_discovery_failure_remains_best_effort(monkeypatch):
    monkeypatch.setattr(bootstrap.models.Base.metadata, "create_all", lambda **kw: None)
    monkeypatch.setattr(bootstrap, "auto_migrate_db", lambda: None)

    def unavailable(**kwargs):
        raise OSError("discovery port unavailable")

    monkeypatch.setitem(bootstrap.sys.modules, "lan_discovery", SimpleNamespace(start_discovery_responder=unavailable))
    assert bootstrap.initialize_backend() is None


def test_lifespan_performs_initial_reset_and_awaits_worker_cancellation(monkeypatch):
    lifecycle = importlib.import_module("app.lifespan")
    monkeypatch.setattr(lifecycle.security, 'core_provisioned', lambda: False)
    database_session = object()
    initial_resets = []

    @contextmanager
    def session():
        yield database_session

    monkeypatch.setattr(lifecycle.database, "SessionLocal", session)
    monkeypatch.setattr(resets, "perform_daily_reset", lambda db, **kw: initial_resets.append((db, kw)))

    async def scenario():
        started, stopped = asyncio.Event(), asyncio.Event()

        async def worker():
            try:
                started.set()
                await asyncio.Event().wait()
            finally:
                stopped.set()

        monkeypatch.setattr(lifecycle, "daily_rollover_worker", worker)
        async with lifecycle.lifespan(None):
            await asyncio.wait_for(started.wait(), timeout=1)
            assert initial_resets == [(database_session, {"automatic": True})]
        assert stopped.is_set()

    asyncio.run(scenario())


def test_retention_worker_waits_for_in_flight_cleanup_before_shutdown(monkeypatch):
    import threading
    from app.services import retention

    entered, release, finished = threading.Event(), threading.Event(), threading.Event()

    def slow_cleanup():
        entered.set()
        assert release.wait(2)
        finished.set()

    monkeypatch.setattr(retention, "run_once", slow_cleanup)

    async def scenario():
        task = asyncio.create_task(retention.worker())
        assert await asyncio.to_thread(entered.wait, 1)
        task.cancel()
        await asyncio.sleep(0.01)
        assert not task.done()
        release.set()
        try:
            await asyncio.wait_for(task, timeout=1)
        except asyncio.CancelledError:
            pass
        assert finished.is_set()

    asyncio.run(scenario())


def test_routers_and_services_share_the_same_connection_manager():
    for module in (control, dashboard_ws, relay, alerts, children, requests, resets):
        assert module.manager is manager


def test_public_launch_target_initializes_a_temporary_database(tmp_path):
    repository = Path(__file__).resolve().parents[2]
    code = """
from pathlib import Path
from backend.app.main import app
from backend.app import database
from backend.app.routers import control
from backend.app.services.realtime import manager
assert Path(database.DB_PATH).is_file()
assert '/devices/pair' in app.openapi()['paths']
assert control.manager is manager
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=repository,
        env={**os.environ, "MMT_DB_PATH": str(tmp_path / "launch.db")},
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
