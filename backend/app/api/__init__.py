"""API router package."""

from app.api.agent import router as agent_router
from app.api.calendar import router as calendar_router
from app.api.dashboard import router as dashboard_router
from app.api.health import router as health_router
from app.api.recruitments import router as recruitments_router
from app.api.students import router as students_router
from app.api.tasks import router as tasks_router

__all__ = [
    "agent_router",
    "calendar_router",
    "dashboard_router",
    "health_router",
    "recruitments_router",
    "students_router",
    "tasks_router",
]
