"""Secure server API mounted by the established backend entry point."""
import os
from fastapi import FastAPI
from .routers.core import router

_enable_docs = os.getenv('MMT_ENABLE_API_DOCS') == '1'
app = FastAPI(
    title='MMT server core v1',
    version='1.0.0',
    docs_url='/docs' if _enable_docs else None,
    redoc_url='/redoc' if _enable_docs else None,
    openapi_url='/openapi.json' if _enable_docs else None,
)
app.include_router(router)
