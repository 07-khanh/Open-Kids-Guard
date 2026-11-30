"""Startup rollover and cancellation of the recurring reset task."""

import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from . import database, security
from .services import resets


async def daily_rollover_worker():
    while True:
        await asyncio.sleep(15)
        try:
            with database.SessionLocal() as db:
                if resets.perform_daily_reset(db, automatic=True):
                    await resets.notify_daily_reset()
        except Exception:
            logging.exception("Daily reset failed; will retry")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .services.retention import worker
    retention_task = asyncio.create_task(worker())
    try:
        async with legacy_lifespan(app):
            yield
    finally:
        retention_task.cancel()
        try:
            await retention_task
        except asyncio.CancelledError:
            pass


@asynccontextmanager
async def legacy_lifespan(app: FastAPI):
    if security.core_provisioned():
        yield
        return
    with database.SessionLocal() as db:
        resets.perform_daily_reset(db, automatic=True)
    rollover_task = asyncio.create_task(daily_rollover_worker())
    try:
        yield
    finally:
        rollover_task.cancel()
        try:
            await rollover_task
        except asyncio.CancelledError:
            pass

