"""Legacy curfew endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from .. import database, schemas
from ..services import curfew as curfew_service
from ..services.realtime import manager



router = APIRouter()


@router.get("/curfew/", response_model=schemas.CurfewResponse)
def get_curfew(db: Session = Depends(database.get_db)):
    return curfew_service.current_curfew(db)



@router.post("/curfew/", response_model=schemas.CurfewResponse)
async def update_curfew(req: schemas.CurfewUpdateRequest, db: Session = Depends(database.get_db)):
    curfew_service.store_curfew(db, req.bedtime, req.wakeup_time, req.timezone)
    db.commit()

    curfew = curfew_service.current_curfew(db)
    await manager.broadcast_json({"type": "CURFEW_UPDATED", **curfew.model_dump(mode="json")})
    return curfew
