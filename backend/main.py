"""Urban Eye FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.api import analysis, auth, dashboard, departments, detections, gps, issues, map as map_api, reports, videos
from backend.config import settings
from backend.database.connection import init_db
from backend.services.ai_service import (
    get_ai_config,
    get_detector,
    get_model_status,
    recover_interrupted_analyses,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("urbaneye")


@asynccontextmanager
async def lifespan(_: FastAPI):
    for directory in (
        settings.videos_dir,
        settings.frames_dir,
        settings.gps_dir,
        settings.reports_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    try:
        init_db()
        recover_interrupted_analyses()
        logger.info("MySQL schema ready at %s", settings.DATABASE_URL.rsplit("@", 1)[-1])
    except Exception as exc:  # Keep the API up so /api/health can report the DB problem.
        logger.error("Database initialisation failed: %s", exc)

    try:
        detector = get_detector()
        logger.info(
            "Trained YOLO model loaded from %s (classes: %s)",
            detector.model_path,
            ", ".join(detector.supported_classes),
        )
    except Exception as exc:
        logger.error("AI model is not ready: %s", exc)

    logger.info("Backend URL: %s", settings.PUBLIC_BACKEND_URL)
    logger.info("Backend API docs: %s/docs", settings.PUBLIC_BACKEND_URL)
    logger.info("Backend health check: %s/api/health", settings.PUBLIC_BACKEND_URL)
    logger.info("Frontend URL: %s", settings.FRONTEND_URL)
    yield


app = FastAPI(
    title="Urban Eye API",
    description=(
        "Smart Urban Road & Traffic Intelligence System. Road-defect detections come from the "
        "trained RDD2022 YOLOv8 weights in ai_module/models; severity is assigned by a separate "
        "rule-based module; map markers require real GPX-backed coordinates."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.mount("/uploads", StaticFiles(directory=str(settings.upload_root), check_dir=False), name="uploads")

API_PREFIX = "/api"
app.include_router(auth.router, prefix=f"{API_PREFIX}/auth", tags=["auth"])
app.include_router(videos.router, prefix=f"{API_PREFIX}/videos", tags=["videos"])
app.include_router(analysis.router, prefix=f"{API_PREFIX}/analysis", tags=["analysis"])
app.include_router(detections.router, prefix=f"{API_PREFIX}/detections", tags=["detections"])
app.include_router(map_api.router, prefix=f"{API_PREFIX}/map", tags=["map"])
app.include_router(dashboard.router, prefix=f"{API_PREFIX}/dashboard", tags=["dashboard"])
app.include_router(issues.router, prefix=f"{API_PREFIX}/issues", tags=["issues"])
app.include_router(gps.router, prefix=f"{API_PREFIX}/gps", tags=["gps"])
app.include_router(reports.router, prefix=f"{API_PREFIX}/reports", tags=["reports"])
app.include_router(departments.router, prefix=f"{API_PREFIX}/departments", tags=["departments"])


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    problems = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", []) if part not in {"body", "query", "path"})
        message = error.get("msg", "Invalid value")
        problems.append(f"{location}: {message}" if location else message)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Validation failed. " + "; ".join(problems)},
    )


@app.exception_handler(OperationalError)
async def database_operational_handler(_: Request, exc: OperationalError) -> JSONResponse:
    logger.error("Database connection error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": (
                "The MySQL database is unavailable. Check DATABASE_URL and make sure the MySQL "
                "server is running."
            )
        },
    )


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("Database error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "A database error occurred while processing the request."},
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An unexpected server error occurred. Please check the backend logs."},
    )


@app.get("/", tags=["system"])
def root():
    return {
        "service": "Urban Eye API",
        "status": "running",
        "frontend_url": settings.FRONTEND_URL,
        "docs_url": "/docs",
        "health_url": "/api/health",
        "model_info_url": "/api/model/info",
    }


@app.get("/api/health", tags=["system"])
def health():
    from sqlalchemy import text

    from backend.database.connection import engine

    db_ok = False
    db_error: str | None = None
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        db_error = f"{type(exc).__name__}: {exc}"

    model = get_model_status(load=False)
    return {
        "status": "ok" if db_ok and model["ready"] else "degraded",
        "database": {"connected": db_ok, "error": db_error},
        "model": model,
    }


@app.get("/api/model/info", tags=["system"])
def model_info():
    """Public metadata about the trained model, loaded classes and unavailable categories."""

    config = get_ai_config()
    detector = None
    try:
        detector = get_detector()
    except Exception:
        detector = None
    return {
        "ready": detector is not None,
        "path": str(config.model_path),
        "supported_classes": [
            {
                "name": name,
                "display_name": config.classes[name].display_name,
                "category": config.classes[name].category,
                "base_severity": config.classes[name].base_severity,
                "color": config.classes[name].color,
                "description": config.classes[name].description,
            }
            for name in (detector.supported_classes if detector else [])
        ],
        "configured_classes": [
            {
                "name": name,
                "display_name": spec.display_name,
                "category": spec.category,
                "base_severity": spec.base_severity,
                "color": spec.color,
                "description": spec.description,
            }
            for name, spec in config.classes.items()
        ],
        "unsupported_categories": [
            {"key": item.key, "label": item.label, "supported": False}
            for item in config.unsupported_categories
        ],
        "severity_module": {
            "type": "rule_based",
            "levels": list(config.severity.levels),
            "confidence_boost_threshold": config.severity.confidence_boost_threshold,
            "large_bbox_ratio": config.severity.large_bbox_ratio,
            "base_levels": dict(config.severity.base_levels),
        },
        "pipeline": {
            "frame_interval": config.frame_interval,
            "max_frames": config.max_frames,
            "confidence_threshold": config.confidence_threshold,
            "device": config.device,
            "gps_max_interpolation_gap_seconds": config.gps_max_interpolation_gap_seconds,
            "gps_max_snap_seconds": config.gps_max_snap_seconds,
        },
    }
