"""
Application factory.
====================
create_app() is used both by uvicorn and by the test suite so that each test
gets a fresh, independently configured app instance.
"""

from __future__ import annotations

import time
import uuid

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.routers.catalog import flavors_router, images_router
from app.routers.health import router as health_router
from app.routers.vms import router as vms_router
from app.utils.exceptions import VMAPIError
from app.utils.logging import configure_logging, get_logger

logger = get_logger(__name__)


# ── Exception Handlers ────────────────────────────────────────────────────────

async def _domain_exception_handler(request: Request, exc: VMAPIError) -> JSONResponse:
    """Convert our typed domain exceptions → consistent JSON error envelope."""
    logger.warning(
        "domain_error",
        code=exc.error_code,
        message=exc.message,
        path=str(request.url),
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.error_code,
                "message": exc.message,
                "detail": exc.detail,
            }
        },
    )


async def _validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Turn Pydantic validation errors into user-friendly 422 responses."""
    errors = [
        {
            "field": " → ".join(str(loc) for loc in err["loc"]),
            "message": err["msg"],
            "type": err["type"],
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request body failed validation",
                "detail": errors,
            }
        },
    )


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_error", path=str(request.url), error=str(exc))
    settings = get_settings()
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
                
                "detail": str(exc) if not settings.is_production else None,
            }
        },
    )


# ── Request ID Middleware ─────────────────────────────────────────────────────

async def _request_id_middleware(request: Request, call_next):
    """Attach a unique request ID to every request for tracing."""
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    start = time.perf_counter()

    # Bind to structlog context so every log line in this request carries it
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
    )

    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000

    logger.info("request_complete", status=response.status_code, elapsed_ms=round(elapsed_ms, 2))
    response.headers["X-Request-ID"] = request_id
    return response


# ── App Factory ───────────────────────────────────────────────────────────────

def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=__doc__,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # ── Middleware ────────────────────────────────────────────────────────────
    app.middleware("http")(_request_id_middleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if not settings.is_production else [],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Exception handlers ────────────────────────────────────────────────────
    app.add_exception_handler(VMAPIError, _domain_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)

    # ── Routers ───────────────────────────────────────────────────────────────
    API_PREFIX = "/api/v1"
    app.include_router(health_router)                          # /health (no prefix)
    app.include_router(vms_router,     prefix=API_PREFIX)      # /api/v1/vms
    app.include_router(flavors_router, prefix=API_PREFIX)      # /api/v1/flavors
    app.include_router(images_router,  prefix=API_PREFIX)      # /api/v1/images

    @app.on_event("startup")
    async def startup_event():
        settings = get_settings()
        if settings.use_mock:
            from app.db import init_db
            init_db()
            logger.info("mock_mode_enabled", message="Using SQLite mock backend")
        logger.info(
            "application_started",
            name=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
            mock_mode=settings.use_mock,
    )

    return app


app = create_app()
