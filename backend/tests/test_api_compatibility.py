"""Compatibility baselines captured before extracting the legacy backend."""

import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.routing import Mount

from app.main import app


FIXTURES = Path(__file__).parent / "fixtures"


def api_surface():
    def flatten(routes):
        # FastAPI versions may retain included routers rather than copying routes.
        for route in routes:
            if hasattr(route, "original_router"):
                yield from flatten(route.original_router.routes)
            else:
                yield route

    return {
        "routes": [
            {"path": route.path, "name": route.name,
             "methods": sorted(route.methods) if getattr(route, "methods", None) else None,
             "include_in_schema": getattr(route, "include_in_schema", None),
             "status_code": getattr(route, "status_code", None)}
            for route in flatten(app.routes) if route.path not in {'/api/v1', '/kids'}
        ],
        "middleware": [
            {"class": middleware.cls.__name__, "dispatch": getattr(middleware.kwargs.get("dispatch"), "__name__", None)}
            for middleware in app.user_middleware
        ],
        "mounts": [
            {"path": route.path, "name": route.name, "html": route.app.html}
            for route in app.routes if isinstance(route, Mount) and route.path not in {'/api/v1', '/kids'}
        ],
    }


def portal_responses():
    # Tests and baseline capture use isolated SQLite databases.
    with_password = {"MMT_PARENT_PASSWORD": "compatibility-only-password"}
    from unittest.mock import patch
    with patch.dict("os.environ", with_password), TestClient(app) as client:
        html = client.get("/", headers={"Accept": "text/html"})
        data = client.get("/", headers={"Accept": "application/json"})
    return {"html_sha256": hashlib.sha256(html.content).hexdigest(),
            "html_content_type": html.headers["content-type"], "json": data.json()}


def test_route_order_methods_mounts_and_middleware_are_unchanged():
    # The new API and LAN child setup page are intentional independent mounts; keep
    # the legacy baseline byte-for-byte and assert approved additions explicitly.
    v1_mount = next(route for route in app.routes if getattr(route, 'path', None) == '/api/v1')
    assert v1_mount.name == 'server-core-v1'
    kids_mount = next(route for route in app.routes if getattr(route, 'path', None) == '/kids')
    assert kids_mount.name == 'lan-kids-setup'
    assert api_surface() == json.loads((FIXTURES / "api_surface.json").read_text(encoding="utf-8"))


def test_openapi_is_unchanged():
    assert app.openapi() == json.loads((FIXTURES / "openapi.json").read_text(encoding="utf-8"))


def test_portal_content_negotiation_is_unchanged():
    assert portal_responses() == json.loads((FIXTURES / "portal.json").read_text(encoding="utf-8"))
