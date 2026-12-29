"""Secure server API mounted by the established backend entry point."""
import os
from fastapi import FastAPI
from .middleware.cache import add_api_no_store_headers
from .routers.core import router

_enable_docs = os.getenv('MMT_ENABLE_API_DOCS') == '1'
app = FastAPI(
    title='MMT server core v1',
    version='1.0.0',
    docs_url='/docs' if _enable_docs else None,
    redoc_url='/redoc' if _enable_docs else None,
    openapi_url='/openapi.json' if _enable_docs else None,
)
app.middleware('http')(add_api_no_store_headers)
app.include_router(router)
