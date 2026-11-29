"""Legacy control endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter
from ..services.realtime import manager



router = APIRouter()


@router.post("/control/lock")
async def remote_lock():
    await manager.broadcast_json({
        "type": "LOCK_MACHINE",
        "sender": "parent_dashboard",
        "message": "🔒 Máy tính đã bị khóa bởi Phụ huynh!"
    })
    return {"status": "success", "message": "Đã gửi lệnh khóa máy!"}



@router.post("/control/unlock")
async def remote_unlock():
    await manager.broadcast_json({
        "type": "UNLOCK_MACHINE",
        "sender": "parent_dashboard",
        "message": "🔓 Máy tính đã được mở khóa bởi Phụ huynh!"
    })
    return {"status": "success", "message": "Đã gửi lệnh mở khóa máy!"}



@router.post("/control/message")
async def remote_message(payload: dict):
    msg = payload.get("message", "")
    await manager.broadcast_json({
        "type": "PARENT_MESSAGE",
        "sender": "parent_dashboard",
        "message": msg
    })
    return {"status": "success", "message": "Đã gửi thông điệp tới máy con!"}
