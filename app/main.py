"""FastAPI application entry point for Document Vault."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.config import BASE_DIR, get_settings
from app.database import check_db_connection, init_db
from app.routes.documents import router as documents_router
from app.schemas import HealthResponse
from app.services.s3_service import s3_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Run startup checks and automatically initialize database tables."""
    logger.info("Starting %s (%s mode)", settings.app_name, settings.app_env)
    try:
        init_db()
    except SQLAlchemyError as exc:
        logger.error(
            "Could not initialize database tables at startup (%s). "
            "Verify DATABASE_URL and that PostgreSQL is running.",
            exc.__class__.__name__,
        )
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    description=(
        "Cloud document management application backed by PostgreSQL (metadata) "
        "and private Amazon S3 storage (files)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Attach baseline defensive HTTP security headers."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(OperationalError)
async def handle_db_operational_error(_: Request, exc: OperationalError):
    """Return a clean 503 response without leaking connection strings or SQL."""
    logger.error("Database operational error: %s", exc.__class__.__name__)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": (
                "Database is currently unavailable. Check PostgreSQL status "
                "and DATABASE_URL."
            )
        },
    )


@app.exception_handler(SQLAlchemyError)
async def handle_sqlalchemy_error(_: Request, exc: SQLAlchemyError):
    """Return a safe 500 response for unexpected database errors."""
    logger.error("Unexpected SQLAlchemy error: %s", exc.__class__.__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "A database error occurred while processing the request."},
    )


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))

app.include_router(documents_router)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def dashboard(request: Request) -> HTMLResponse:
    """Serve the main Document Vault dashboard directly without authentication."""
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "app_name": settings.app_name,
            "max_upload_size_mb": settings.max_upload_size_mb,
            "allowed_extensions_display": settings.allowed_extensions_display,
            "allowed_extensions_accept": ",".join(sorted(settings.allowed_extensions)),
            "presigned_expiry_minutes": max(
                1, round(settings.presigned_url_expiry_seconds / 60)
            ),
        },
    )


@app.get(
    "/api/health",
    response_model=HealthResponse,
    tags=["Health"],
    summary="Check application, PostgreSQL, and Amazon S3 health",
)
def health_check() -> JSONResponse:
    """Verify live connectivity to PostgreSQL and the configured S3 bucket."""
    db_ok, db_status = check_db_connection()
    s3_ok, s3_status = s3_service.check_connection()

    overall_status = "healthy" if (db_ok and s3_ok) else "degraded"
    payload = HealthResponse(
        status=overall_status,
        app_name=settings.app_name,
        environment=settings.app_env,
        database=db_status,
        s3=s3_status,
        max_upload_size_mb=settings.max_upload_size_mb,
        details={
            "aws_region": settings.aws_default_region,
            "bucket_configured": "yes" if settings.s3_bucket_name.strip() else "no",
        },
    )
    http_status = (
        status.HTTP_200_OK if overall_status == "healthy" else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return JSONResponse(status_code=http_status, content=payload.model_dump())


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=settings.app_env == "development",
    )
