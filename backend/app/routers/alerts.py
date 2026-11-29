"""Legacy alerts endpoints; HTTP/WebSocket contracts are unchanged."""

from typing import List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import alerts as alerts_service


router = APIRouter()


@router.get('/alerts/', response_model=List[schemas.AlertLogResponse])
def get_alerts(db: Session=Depends(database.get_db)):
    'Lấy danh sách các cảnh báo truy cập gần đây.'
    return alerts_service.get_alerts(db)


@router.post('/alerts/', response_model=schemas.AlertLogResponse)
async def create_alert(alert: schemas.AlertLogCreate, request: Request, db: Session=Depends(database.get_db)):
    'Ghi nhận cảnh báo khi trẻ cố tình truy cập web lạ hoặc ứng dụng bị cấm.'
    return await alerts_service.create_alert(alert, request, db)


@router.delete('/alerts/{alert_id}')
def delete_alert(alert_id: int, db: Session=Depends(database.get_db)):
    'Xóa một thông báo cảnh báo.'
    return alerts_service.delete_alert(alert_id, db)


@router.delete('/alerts/')
def clear_all_alerts(db: Session=Depends(database.get_db)):
    'Xóa tất cả thông báo cảnh báo.'
    return alerts_service.clear_all_alerts(db)
