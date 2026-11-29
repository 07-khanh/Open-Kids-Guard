"""Legacy telemetry endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import usage as usage_service


router = APIRouter()


@router.post('/telemetry/', status_code=201)
def receive_telemetry(data: schemas.TelemetryCreate, request: Request, db: Session=Depends(database.get_db)):
    'Nhận siêu dữ liệu thời lượng hoạt động từ Agent hoặc Web tracker.'
    return usage_service.receive_telemetry(data, request, db)
