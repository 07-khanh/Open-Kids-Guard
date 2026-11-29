"""Legacy resets endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from .. import database
from ..services import resets as resets_service


router = APIRouter()


@router.post('/reset/daily', include_in_schema=False)
async def reset_daily(db: Session=Depends(database.get_db)):
    return await resets_service.reset_daily(db)


@router.post('/reset/usage')
async def reset_usage_time(db: Session=Depends(database.get_db)):
    'Reset toàn bộ thời gian sử dụng hôm nay về 0 (Thủ công từ Phụ huynh).'
    return await resets_service.reset_usage_time(db)


@router.post('/reset/rules')
async def reset_rules(db: Session=Depends(database.get_db)):
    'Reset các quy tắc Web & App về mặc định ban đầu.'
    return await resets_service.reset_rules(db)


@router.post('/reset/requests')
async def reset_requests(db: Session=Depends(database.get_db)):
    'Xóa sạch lịch sử yêu cầu của con.'
    return await resets_service.reset_requests(db)


@router.post('/reset/all')
async def reset_all_system(db: Session=Depends(database.get_db)):
    'Khôi phục cài đặt gốc toàn diện cho hệ thống.'
    return await resets_service.reset_all_system(db)
