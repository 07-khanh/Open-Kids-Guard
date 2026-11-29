"""Legacy onboarding endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import onboarding as onboarding_service


router = APIRouter()


@router.get('/onboarding/config')
def get_onboarding_config(db: Session=Depends(database.get_db)):
    'Lấy cấu hình quy chuẩn gốc.'
    return onboarding_service.get_onboarding_config(db)


@router.post('/onboarding/setup')
async def save_onboarding_setup(config: schemas.OnboardingSetupRequest, db: Session=Depends(database.get_db)):
    'Lưu cấu hình quy chuẩn gốc từ Onboarding Setup Wizard.'
    return await onboarding_service.save_onboarding_setup(config, db)
