"""Backend composition entry point. Launch with backend.app.main:app."""

import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from .bootstrap import initialize_backend
from .lifespan import lifespan
from .middleware.auth import authorize_request
from .middleware.cache import add_no_cache_headers
from .settings import ASSETS_DIR, PARENT_APP_DIR, CHILD_APP_DIR, cors_allowed_origins

# Preserve initialization timing: legacy DB setup/discovery precede app creation.
initialize_backend()

from .routers import (
    portal, dashboard_ws, control, devices, relay, onboarding, web_tracking,
    telemetry, access, requests, rules, resets, reports, curfew, children, alerts,
)

app = FastAPI(title="Parental Control Backend", version="1.3.0", lifespan=lifespan)

# Last registered is outermost: cache -> authorization -> CORS -> routing.
app.add_middleware(
    CORSMiddleware, allow_origins=cors_allowed_origins(), allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization", "X-CSRF-Token"],
)
app.middleware("http")(authorize_request)
app.middleware("http")(add_no_cache_headers)

app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="dashboard-assets")
if os.path.exists(PARENT_APP_DIR):
    app.mount("/parent", StaticFiles(directory=PARENT_APP_DIR, html=True), name="parent-app")
if os.path.exists(CHILD_APP_DIR):
    app.mount("/child", StaticFiles(directory=CHILD_APP_DIR, html=True), name="child-app")

# Preserve the original route order, including WebSocket and existing routers.
for module in (
    portal, dashboard_ws, control, devices, relay, onboarding, web_tracking,
    telemetry, access, requests, rules, resets, reports, curfew, children, alerts,
):
    app.include_router(module.router)

from .core_app import app as core_app
app.mount('/api/v1', core_app, name='server-core-v1')

from .kids_app import app as kids_app
app.mount('/kids', kids_app, name='lan-kids-setup')
