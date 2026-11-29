"""Legacy children endpoints; HTTP/WebSocket contracts are unchanged."""

from typing import List, Optional
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import children as children_service


router = APIRouter()


@router.get('/children/', response_model=List[schemas.ChildProfileResponse])
def get_children(db: Session=Depends(database.get_db)):
    return children_service.get_children(db)


@router.post('/children/', status_code=201, response_model=schemas.ChildProfileResponse)
async def create_child(child: schemas.ChildProfileCreate, db: Session=Depends(database.get_db)):
    return await children_service.create_child(child, db)


@router.post('/children/{child_id}/pairing', response_model=schemas.DeviceResponse)
async def renew_child_pairing(child_id: int, db: Session=Depends(database.get_db)):
    return await children_service.renew_child_pairing(child_id, db)


@router.delete('/children/{child_id}')
async def delete_child(child_id: int, db: Session=Depends(database.get_db)):
    return await children_service.delete_child(child_id, db)


@router.get('/children/assigned', response_model=schemas.ChildProfileResponse)
def get_assigned_child(request: Request, db: Session=Depends(database.get_db)):
    return children_service.get_assigned_child(request, db)


@router.post('/children/login')
async def login_child(req: schemas.ChildLoginRequest, request: Request, db: Session=Depends(database.get_db)):
    return await children_service.login_child(req, request, db)


@router.get('/children/active', response_model=Optional[schemas.ChildProfileResponse])
def get_active_child(request: Request, db: Session=Depends(database.get_db)):
    return children_service.get_active_child(request, db)
