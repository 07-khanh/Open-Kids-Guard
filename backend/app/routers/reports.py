"""Legacy reports endpoints; HTTP/WebSocket contracts are unchanged."""

from typing import Optional
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import reports as reports_service


router = APIRouter()


@router.get('/usage-stats/', response_model=schemas.UsageStatsResponse)
def get_usage_stats(request: Request, child_id: Optional[int]=None, db: Session=Depends(database.get_db)):
    'Trả về thống kê thời gian sử dụng, thời gian giới hạn và thời gian còn lại.'
    return reports_service.get_usage_stats(request, child_id, db)
