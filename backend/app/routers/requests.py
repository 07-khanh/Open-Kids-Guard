"""Legacy requests endpoints; HTTP/WebSocket contracts are unchanged."""

from typing import List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import requests as requests_service


router = APIRouter()


@router.post('/requests/', status_code=201, response_model=schemas.ChildRequestResponse)
async def create_child_request(req: schemas.ChildRequestCreate, request: Request, db: Session=Depends(database.get_db)):
    'Gửi yêu cầu xin phép mở Web/Phần mềm hoặc xin thêm giờ.'
    return await requests_service.create_child_request(req, request, db)


@router.get('/requests/', response_model=List[schemas.ChildRequestResponse])
def get_child_requests(request: Request, db: Session=Depends(database.get_db)):
    'Xem lại toàn bộ lịch sử yêu cầu và phản hồi.'
    return requests_service.get_child_requests(request, db)


@router.patch('/requests/{request_id}', response_model=schemas.ChildRequestResponse)
async def update_child_request(request_id: int, action: schemas.RequestActionUpdate, db: Session=Depends(database.get_db)):
    'Phụ huynh phê duyệt/từ chối yêu cầu và gửi lời phản hồi cho con (NT5).'
    return await requests_service.update_child_request(request_id, action, db)
