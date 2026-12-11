"""Pydantic schemas for Milestone 5: Smart Recruitment Priority Engine."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PriorityCategory = Literal[
    "High",
    "Medium",
    "Low",
    "Needs Evaluation",
    "Ineligible",
    "Expired",
]

EligibilityLabel = Literal["eligible", "ineligible", "unknown"]


class PriorityRecommendationRead(BaseModel):
    """Explainable priority evaluation for a single recruitment opportunity."""

    recruitment_id: int
    company_name: str
    role: str
    location: str | None = None
    application_deadline: datetime | None = None
    days_until_deadline: int | None = None
    eligibility_status: EligibilityLabel
    priority_score: int = Field(..., ge=0, le=100)
    priority_category: PriorityCategory
    is_actionable: bool
    total_tasks: int = Field(..., ge=0)
    completed_tasks: int = Field(..., ge=0)
    remaining_tasks: int = Field(..., ge=0)
    completion_percentage: float = Field(..., ge=0.0, le=100.0)
    reasons: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    recommended_action: str


class PriorityOverviewResponse(BaseModel):
    """Ranked recruitment priority recommendations for a student."""

    student_id: int
    top_recommendation: PriorityRecommendationRead | None = None
    items: list[PriorityRecommendationRead] = Field(default_factory=list)
