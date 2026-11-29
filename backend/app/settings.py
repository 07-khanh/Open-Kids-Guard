"""Filesystem paths and existing CORS settings; no credential caching."""

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PARENT_APP_DIR = os.path.join(BASE_DIR, "parent-app")
CHILD_APP_DIR = os.path.join(BASE_DIR, "child-app")
AGENT_DIR = os.path.join(BASE_DIR, "agent")
ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")


def cors_allowed_origins():
    return [origin.strip() for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",") if origin.strip()]
