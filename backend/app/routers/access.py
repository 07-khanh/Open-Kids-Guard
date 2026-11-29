"""Legacy access endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import permissions as permissions_service


router = APIRouter()


@router.post('/check-permission/')
async def check_permission(payload: schemas.CheckPermissionRequest, request: Request, db: Session=Depends(database.get_db)):
    'Kiểm tra một web/app có được phép hay không, đồng thời phân loại và trả về hạn mức.'
    return await permissions_service.check_permission(payload, request, db)


@router.post('/classify/')
def api_classify(payload: schemas.CheckPermissionRequest):
    'Assign a reporting category from the hostname or application name.'
    return permissions_service.api_classify(payload)
