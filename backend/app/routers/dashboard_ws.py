"""Legacy dashboard_ws endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from .. import security
from ..services.realtime import manager



router = APIRouter()


@router.websocket("/ws/agent/{device_id}")
async def websocket_endpoint(websocket: WebSocket, device_id: str):
    if not security.same_origin(websocket):
        await websocket.close(code=1008)
        return
    if device_id == "parent_dashboard" and security.parent_session(websocket):
        channel = "parent_dashboard"
    elif device_id == "child_pc_01" and (device := security.resolve_device(websocket, child_only=True)):
        channel = device.device_hwid
    else:
        await websocket.close(code=1008)
        return
    await manager.connect(channel, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)
