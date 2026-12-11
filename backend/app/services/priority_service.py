"""Deterministic, explainable Smart Recruitment Priority Engine."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Application, PreparationTask, Recruitment, Student
from app.schemas.priority import (
    EligibilityLabel,
    PriorityCategory,
    PriorityOverviewResponse,
    PriorityRecommendationRead,
)


class PriorityServiceError(Exception):
    """Raised when priority calculation cannot proceed."""

    def __init__(self, message: str, status_code: int = 404) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize naive SQLite datetimes to UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _normalize_eligibility(application: Application | None) -> EligibilityLabel:
    if application is None:
        return "unknown"
    raw = (application.eligibility_status or "").strip().lower()
    if raw == "eligible":
        return "eligible"
    if raw == "ineligible":
        return "ineligible"
    return "unknown"


def _eligibility_points(status: EligibilityLabel) -> int:
    if status == "eligible":
        return 40
    if status == "unknown":
        return 15
    return 0


def _deadline_points(days_remaining: int | None) -> int:
    if days_remaining is None:
        return 8
    if days_remaining <= 2:
        return 35
    if days_remaining <= 5:
        return 28
    if days_remaining <= 10:
        return 20
    if days_remaining <= 21:
        return 12
    return 5


def _preparation_points(total_tasks: int, remaining_tasks: int) -> int:
    if total_tasks == 0:
        return 15
    if remaining_tasks == 0:
        return 5
    if remaining_tasks == 1:
        return 9
    if remaining_tasks == 2:
        return 13
    if remaining_tasks == 3:
        return 17
    if remaining_tasks == 4:
        return 21
    return 25


class PriorityService:
    """Computes deterministic recruitment priority scores and explanations."""

    def evaluate_opportunity(
        self,
        *,
        student: Student,
        recruitment: Recruitment,
        application: Application | None,
        tasks: list[PreparationTask],
        now: datetime | None = None,
    ) -> PriorityRecommendationRead:
        """Compute priority score, category, reasons, and next action for one opportunity."""
        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        eligibility_status = _normalize_eligibility(application)
        deadline_utc = _ensure_utc(recruitment.application_deadline)

        # Filter strictly to tasks belonging to this student and recruitment.
        scoped_tasks = [
            t
            for t in tasks
            if t.student_id == student.id and t.recruitment_id == recruitment.id
        ]
        total_tasks = len(scoped_tasks)
        completed_tasks = sum(1 for t in scoped_tasks if t.status == "completed")
        remaining_tasks = total_tasks - completed_tasks
        completion_percentage = (
            round((completed_tasks / total_tasks) * 100.0, 1) if total_tasks > 0 else 0.0
        )

        reasons: list[str] = []
        missing_info: list[str] = []

        # Deadline evaluation (never substitutes interview_date for application_deadline).
        is_expired = False
        days_until_deadline: int | None = None

        if deadline_utc is None:
            missing_info.append("Application deadline is not specified.")
            deadline_pts = _deadline_points(None)
            deadline_reason = f"Missing application deadline (+{deadline_pts} pts)."
        elif deadline_utc < now_utc:
            is_expired = True
            days_until_deadline = (deadline_utc - now_utc).days
            deadline_pts = 0
            deadline_reason = "Application deadline has passed (Expired)."
        else:
            days_until_deadline = (deadline_utc - now_utc).days
            deadline_pts = _deadline_points(days_until_deadline)
            deadline_reason = (
                f"{days_until_deadline} day(s) until application deadline (+{deadline_pts} pts)."
            )

        elig_pts = _eligibility_points(eligibility_status)
        if eligibility_status == "eligible":
            elig_reason = f"Confirmed eligible (+{elig_pts} pts)."
        elif eligibility_status == "unknown":
            missing_info.append("Eligibility has not been evaluated yet.")
            elig_reason = f"Eligibility unknown (+{elig_pts} pts)."
        else:
            elig_reason = "Student is ineligible (0 pts)."

        prep_pts = _preparation_points(total_tasks, remaining_tasks)
        if total_tasks == 0:
            prep_reason = f"No preparation tasks created yet (+{prep_pts} pts)."
        elif remaining_tasks == 0:
            prep_reason = (
                f"All {total_tasks} preparation task(s) completed (+{prep_pts} pts)."
            )
        else:
            prep_reason = (
                f"{remaining_tasks} of {total_tasks} preparation task(s) remaining "
                f"(+{prep_pts} pts)."
            )

        # Apply priority category rules in strict order.
        category: PriorityCategory
        if is_expired:
            category = "Expired"
            score = 0
            is_actionable = False
            recommended_action = "Application deadline has passed."
            reasons.extend([deadline_reason, elig_reason, prep_reason])
        elif eligibility_status == "ineligible":
            category = "Ineligible"
            score = 0
            is_actionable = False
            recommended_action = "Review eligibility reasons; do not apply."
            reasons.extend([elig_reason, deadline_reason, prep_reason])
        elif eligibility_status == "unknown":
            category = "Needs Evaluation"
            score = elig_pts + deadline_pts + prep_pts
            is_actionable = False
            recommended_action = "Run Eligibility Analysis."
            reasons.extend([elig_reason, deadline_reason, prep_reason])
        else:
            score = elig_pts + deadline_pts + prep_pts
            is_actionable = True
            if score >= 70:
                category = "High"
            elif score >= 40:
                category = "Medium"
            else:
                category = "Low"

            if total_tasks == 0:
                recommended_action = "Generate a preparation plan."
            elif remaining_tasks > 0:
                recommended_action = "Complete remaining preparation tasks."
            else:
                recommended_action = "Review and submit application before the deadline."

            reasons.extend([elig_reason, deadline_reason, prep_reason])

        return PriorityRecommendationRead(
            recruitment_id=recruitment.id,
            company_name=recruitment.company_name,
            role=recruitment.role,
            location=recruitment.location,
            application_deadline=deadline_utc,
            days_until_deadline=days_until_deadline,
            eligibility_status=eligibility_status,
            priority_score=score,
            priority_category=category,
            is_actionable=is_actionable,
            total_tasks=total_tasks,
            completed_tasks=completed_tasks,
            remaining_tasks=remaining_tasks,
            completion_percentage=completion_percentage,
            reasons=reasons,
            missing_info=missing_info,
            recommended_action=recommended_action,
        )

    def get_recommendations_for_student(
        self,
        db: Session,
        student_id: int,
        *,
        now: datetime | None = None,
    ) -> PriorityOverviewResponse:
        """Compute and deterministically rank all opportunities for a student."""
        student = db.get(Student, student_id)
        if student is None:
            raise PriorityServiceError(f"Student {student_id} not found.", status_code=404)

        recruitments = list(
            db.execute(select(Recruitment).order_by(Recruitment.id.asc())).scalars().all()
        )
        applications = list(
            db.execute(select(Application).where(Application.student_id == student_id))
            .scalars()
            .all()
        )
        app_by_recruitment = {app.recruitment_id: app for app in applications}

        tasks = list(
            db.execute(select(PreparationTask).where(PreparationTask.student_id == student_id))
            .scalars()
            .all()
        )

        items = [
            self.evaluate_opportunity(
                student=student,
                recruitment=rec,
                application=app_by_recruitment.get(rec.id),
                tasks=tasks,
                now=now,
            )
            for rec in recruitments
        ]

        # Sort deterministically: actionable first, then Needs Evaluation, then Ineligible/Expired.
        category_rank = {
            "High": 0,
            "Medium": 0,
            "Low": 0,
            "Needs Evaluation": 1,
            "Ineligible": 2,
            "Expired": 3,
        }
        items.sort(
            key=lambda item: (
                category_rank[item.priority_category],
                -item.priority_score,
                item.days_until_deadline if item.days_until_deadline is not None else 10**9,
                item.recruitment_id,
            )
        )

        top_recommendation = next((item for item in items if item.is_actionable), None)
        return PriorityOverviewResponse(
            student_id=student.id,
            top_recommendation=top_recommendation,
            items=items,
        )
