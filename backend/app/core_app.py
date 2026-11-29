"""Secure server API mounted by the established backend entry point."""
from fastapi import FastAPI
from .routers.core import router

app = FastAPI(title='MMT server core v1', version='1.0.0')
app.include_router(router)
