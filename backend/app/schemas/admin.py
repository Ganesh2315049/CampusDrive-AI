"""Pydantic schemas for Milestone 6 Stage 3 read-only admin endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AdminOverviewResponse(BaseModel):
    """Campus-wide aggregate statistics (no private student tokens or tasks)."""

    total_users: int
    active_users: int
    total_students: int
    linked_students: int
    unlinked_students: int
    total_recruitments: int
    total_applications: int
    eligible_applications: int
    total_preparation_tasks: int


class AdminUserRead(BaseModel):
    """Safe user summary for administrative user listing."""

    id: int
    email: str
    full_name: str
    role: Literal["ADMIN", "USER"]
    is_active: bool
    created_at: datetime
    last_login_at: datetime
    student_id: int | None = None


class AdminUserListResponse(BaseModel):
    """Paginated list of safe user summaries."""

    total: int
    limit: int
    offset: int
    items: list[AdminUserRead]
