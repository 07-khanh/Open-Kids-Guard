"""Legacy web_tracking endpoints; HTTP/WebSocket contracts are unchanged."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from .. import database, schemas, security
from ..dependencies import client_device
from agent.web_policy import is_adult_host, normalize_host
from ..services.web_tracking import browser_web_policy
from ..services.alerts import log_adult_website_attempt
from ..services import web_tracking as web_tracking_service


router = APIRouter()


@router.get("/web-tracking/session")
def web_tracking_session(request: Request, db: Session = Depends(database.get_db)):
    device = client_device(request)
    return JSONResponse(
        {"token": security.web_tracking_token(device), **browser_web_policy(db, device)},
        headers={"Cache-Control": "no-store"},
    )



@router.get("/web-tracking/policy")
def web_tracking_policy(request: Request, db: Session = Depends(database.get_db)):
    return JSONResponse(
        browser_web_policy(db, client_device(request)),
        headers={"Cache-Control": "no-store"},
    )



@router.post('/web-tracking/usage', status_code=201)
def record_web_usage(data: schemas.WebUsageCreate, request: Request, db: Session=Depends(database.get_db)):
    return web_tracking_service.record_web_usage(data, request, db)


@router.post("/web-tracking/alert")
async def record_adult_website_attempt(data: schemas.WebHost, request: Request, db: Session = Depends(database.get_db)):
    host = normalize_host(data.host)
    if not host or not is_adult_host(host):
        raise HTTPException(422, "Tên miền chưa được bộ lọc nhận diện là 18+.")

    device = client_device(request)
    await log_adult_website_attempt(host, device, db)
    return {"status": "success"}
