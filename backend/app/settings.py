"""Filesystem paths and existing CORS settings; frozen-bundle safe, no credential caching."""

import os
import sys


def _resolve_base_dir() -> str:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return os.path.abspath(meipass)
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


BASE_DIR = _resolve_base_dir()
PARENT_APP_DIR = os.path.join(BASE_DIR, "parent-app")
CHILD_APP_DIR = os.path.join(BASE_DIR, "child-app")
AGENT_DIR = os.path.join(BASE_DIR, "agent")
ASSETS_DIR = (
    os.path.join(BASE_DIR, "backend", "app", "assets")
    if getattr(sys, "frozen", False)
    else os.path.join(os.path.dirname(__file__), "assets")
)


def cors_allowed_origins():
    return [origin.strip() for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",") if origin.strip()]
