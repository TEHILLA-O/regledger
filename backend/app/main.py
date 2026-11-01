"""RegLedger HTTP application."""

import logging
import uuid
from decimal import Decimal

import fastapi.encoders
import fastapi.routing
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.config import get_settings

_original_encoder = fastapi.encoders.jsonable_encoder


def _exact_encoder(obj, **kwargs):
    custom = dict(kwargs.pop("custom_encoder", None) or {})
    custom.setdefault(Decimal, lambda value: format(value, "f"))
    return _original_encoder(obj, custom_encoder=custom, **kwargs)


fastapi.encoders.jsonable_encoder = _exact_encoder
fastapi.routing.jsonable_encoder = _exact_encoder

logging.basicConfig(level=logging.INFO, format='{"level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}')
logger = logging.getLogger("regledger")

settings = get_settings()
app = FastAPI(
    title="RegLedger",
    version="1.0.0",
    description=(
        "Financial reconciliation and regulatory-preparation API. "
        "The shipped environment uses synthetic demonstration data. "
        "Report outputs are internal templates, not certified regulatory submissions."
    ),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request.state.request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request_failed request_id=%s path=%s", request.state.request_id, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": {"code": "internal_error", "message": "The request failed", "request_id": request.state.request_id}},
        )
    response.headers["x-request-id"] = request.state.request_id
    return response
