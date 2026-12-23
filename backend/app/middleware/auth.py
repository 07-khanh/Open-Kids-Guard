"""Legacy HTTP credential/origin dispatch and parent cookie handling."""

import os
from fastapi import Request
from fastapi.responses import JSONResponse
from .. import security

DEVICE_API = {
    ("GET", "/children/active"), ("GET", "/usage-stats"), ("GET", "/rules"),
    ("GET", "/curfew"), ("GET", "/requests"), ("POST", "/requests"),
    ("POST", "/telemetry"), ("POST", "/check-permission"), ("POST", "/classify"),
    ("POST", "/alerts"),
}



async def authorize_request(request: Request, call_next):
    path = request.url.path.rstrip("/") or "/"
    method = request.method
    if path == '/api/v1' or path.startswith('/api/v1/'):
        return await call_next(request)
    if security.core_provisioned():
        if path in {'/', '/parent', '/child', '/kids'} or path.startswith(('/assets/', '/parent/', '/child/', '/kids/')):
            if method in {'GET', 'HEAD'}:
                return await call_next(request)
        return JSONResponse({'detail': 'Legacy API retired; use /api/v1'}, status_code=410)
    if method == "OPTIONS":
        return await call_next(request)
    if (method, path) in {
        ("GET", "/web-tracking/policy"), ("POST", "/web-tracking/usage"),
        ("POST", "/web-tracking/alert"),
    }:
        request.state.device = security.resolve_device(request, web_tracking=True)
        if request.state.device:
            return await call_next(request)
        return JSONResponse({"detail": "Phiên theo dõi web đã hết hạn."}, status_code=401)
    if (method, path) == ("GET", "/web-tracking/session"):
        request.state.device = security.resolve_device(request, child_only=True)
        if request.state.device and security.same_origin(request):
            return await call_next(request)
        return JSONResponse({"detail": "Cần đăng nhập hồ sơ trẻ."}, status_code=401)
    if method not in {"GET", "HEAD"} and not security.same_origin(request):
        return JSONResponse({"detail": "Nguồn yêu cầu không hợp lệ."}, status_code=403)
    if (method in {"GET", "HEAD"} and (
        path in {"/", "/favicon.ico", "/child", "/kids"} or
        path.startswith(("/child/", "/kids/", "/assets/"))
    )) or (method, path) == ("POST", "/devices/pair"):
        return await call_next(request)
    if (method, path) in {("GET", "/children/assigned"), ("POST", "/children/login")}:
        request.state.device = security.resolve_device(request, enrollment=True)
        if request.state.device:
            return await call_next(request)
        return JSONResponse({"detail": "Hãy mở dashboard từ Agent đã ghép nối."}, status_code=401)
    parent_console = request.headers.get("x-mmt-console") == "parent"
    if not parent_console and ((method, path) in DEVICE_API or (method == "GET" and path.startswith("/devices/") and path.endswith("/config"))):
        request.state.device = security.resolve_device(
            request, agent_only=path.endswith("/config")
        )
        if request.state.device:
            return await call_next(request)
    parent = security.parent_session(request)
    if not parent:
        if not os.getenv("MMT_PARENT_PASSWORD"):
            return JSONResponse({"detail": "Cần cấu hình MMT_PARENT_PASSWORD trên máy chủ."}, status_code=503)
        headers = {"WWW-Authenticate": 'Basic realm="MMT Parent"'} if path == "/parent" else {}
        return JSONResponse({"detail": "Cần xác thực phụ huynh."}, status_code=401, headers=headers)
    response = await call_next(request)
    if request.cookies.get(security.PARENT_COOKIE) != parent:
        response.set_cookie(
            security.PARENT_COOKIE, parent, httponly=True, samesite="strict",
            secure=request.url.scheme == "https", max_age=8 * 3600,
        )
    return response

