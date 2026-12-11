"""FastAPI application entrypoint for CampusDrive AI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    admin_router,
    agent_router,
    auth_router,
    calendar_router,
    dashboard_router,
    health_router,
    priority_router,
    recruitments_router,
    students_router,
    tasks_router,
)
from app.core.config import get_settings
from app.database import init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize database tables on application startup."""
    init_db()
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Autonomous Campus Recruitment Workflow Agent — Foundation API",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "error": str(exc)},
        )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(admin_router)
    application.include_router(recruitments_router)
    application.include_router(students_router)
    application.include_router(tasks_router)
    application.include_router(agent_router)
    application.include_router(dashboard_router)
    application.include_router(calendar_router)
    application.include_router(priority_router)
    return application


app = create_app()
