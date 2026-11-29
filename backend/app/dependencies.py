"""Request state populated by authentication middleware."""

from fastapi import Request


def client_device(request: Request):
    return getattr(request.state, "device", None)

