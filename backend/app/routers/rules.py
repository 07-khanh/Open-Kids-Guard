"""Legacy rules endpoints; HTTP/WebSocket contracts are unchanged."""

from typing import List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import rules as rules_service


router = APIRouter()


@router.get('/rules/', response_model=List[schemas.AppWebRuleResponse])
def get_rules(request: Request, db: Session=Depends(database.get_db)):
    'Lấy danh sách các trang web / ứng dụng kèm thời gian giới hạn và thời gian còn lại.'
    return rules_service.get_rules(request, db)


@router.post('/rules/', status_code=201, response_model=schemas.AppWebRuleResponse)
async def create_rule(rule_data: schemas.AppWebRuleCreate, db: Session=Depends(database.get_db)):
    'Phụ huynh thêm quy tắc và cài đặt giới hạn thời gian.'
    return await rules_service.create_rule(rule_data, db)


@router.patch('/rules/{rule_id}/limit')
async def update_rule_limit(rule_id: str, limit_data: schemas.SetLimitRequest, db: Session=Depends(database.get_db)):
    'Phụ huynh điều chỉnh giới hạn thời gian cho một quy tắc cụ thể.'
    return await rules_service.update_rule_limit(rule_id, limit_data, db)


@router.delete('/rules/{rule_id}')
async def delete_rule(rule_id: str, db: Session=Depends(database.get_db)):
    'Xóa / thu hồi quy tắc.'
    return await rules_service.delete_rule(rule_id, db)
