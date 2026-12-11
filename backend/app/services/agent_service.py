"""Controlled autonomous recruitment agent orchestrator and explicit tool registry."""

import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import (
    AgentExecution,
    Application,
    Approval,
    PreparationTask,
    Recruitment,
    Student,
)
from app.schemas.agent import (
    AgentRunResponse,
    EligibilityResult,
    PreparationPlanSchema,
)
from app.schemas.entities import (
    AgentExecutionRead,
    ApprovalRead,
    PreparationTaskRead,
    RecruitmentRead,
    StudentRead,
)
from app.services.eligibility_service import EligibilityService
from app.services.gemini_service import GeminiService, GeminiServiceError


class AgentExecutionError(Exception):
    """Raised when a controlled agent workflow step fails."""

    def __init__(self, message: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class ToolRegistry:
    """Explicit whitelist of backend tools callable only by the orchestrator."""

    def __init__(self) -> None:
        self._tools: dict[str, Callable[..., Any]] = {}

    def register(self, name: str, fn: Callable[..., Any]) -> None:
        """Register a named backend tool."""
        self._tools[name] = fn

    def list_tools(self) -> list[str]:
        """Return registered tool names."""
        return sorted(self._tools.keys())

    def invoke(self, name: str, *args: Any, **kwargs: Any) -> Any:
        """Invoke an explicitly registered tool; reject unknown names."""
        if name not in self._tools:
            raise AgentExecutionError(f"Tool '{name}' is not registered.", status_code=400)
        return self._tools[name](*args, **kwargs)


def _compute_task_due_date(
    recruitment: Recruitment,
    days_before_deadline: int | None,
    task_index: int,
    total_tasks: int,
    now: datetime,
) -> datetime:
    """Compute a sensible due_date based on recruitment timeline, clamped to >= now."""
    candidates: list[datetime] = []
    for dt in (recruitment.application_deadline, recruitment.interview_date):
        if dt is not None:
            normalized = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            if normalized > now:
                candidates.append(normalized)

    target_date = min(candidates) if candidates else (now + timedelta(days=7))

    if days_before_deadline is not None:
        computed = target_date - timedelta(days=days_before_deadline)
    else:
        total_seconds = max((target_date - now).total_seconds(), 86400.0)
        fraction = (task_index + 1) / max(total_tasks, 1)
        computed = now + timedelta(seconds=total_seconds * fraction)

    if computed < now:
        return now + timedelta(days=1)
    if computed > target_date:
        return target_date
    return computed


class RecruitmentAgentOrchestrator:
    """Controlled orchestrator coordinating eligibility checks and Gemini preparation plans."""

    TASK_NAME = "recruitment_eligibility_and_prep"

    def __init__(
        self,
        gemini_service: GeminiService | None = None,
        eligibility_service: EligibilityService | None = None,
    ) -> None:
        self._gemini = gemini_service or GeminiService()
        self._eligibility = eligibility_service or EligibilityService()
        self.tools = ToolRegistry()
        self._register_default_tools()

    def _register_default_tools(self) -> None:
        self.tools.register("get_student_profile", self._tool_get_student)
        self.tools.register("get_recruitment_opportunity", self._tool_get_recruitment)
        self.tools.register("evaluate_eligibility", self._tool_evaluate_eligibility)
        self.tools.register("generate_preparation_plan", self._tool_generate_plan)
        self.tools.register("create_preparation_tasks", self._tool_create_tasks)
        self.tools.register("create_approval_request", self._tool_create_approval)

    @staticmethod
    def _tool_get_student(db: Session, student_id: int) -> Student:
        student = db.get(Student, student_id)
        if student is None:
            raise AgentExecutionError(f"Student {student_id} not found.", status_code=404)
        return student

    @staticmethod
    def _tool_get_recruitment(db: Session, recruitment_id: int) -> Recruitment:
        recruitment = db.get(Recruitment, recruitment_id)
        if recruitment is None:
            raise AgentExecutionError(f"Recruitment {recruitment_id} not found.", status_code=404)
        return recruitment

    def _tool_evaluate_eligibility(
        self,
        student: Student,
        recruitment: Recruitment,
    ) -> EligibilityResult:
        return self._eligibility.evaluate(student, recruitment)

    def _tool_generate_plan(
        self,
        student: Student,
        recruitment: Recruitment,
        eligibility: EligibilityResult,
    ) -> PreparationPlanSchema:
        student_ctx = {
            "name": student.name,
            "batch": student.batch,
            "cgpa": student.cgpa,
            "skills": student.skills,
        }
        recruitment_ctx = {
            "company_name": recruitment.company_name,
            "role": recruitment.role,
            "eligible_batch": recruitment.eligible_batch,
            "minimum_cgpa": recruitment.minimum_cgpa,
            "required_skills": recruitment.required_skills,
            "application_deadline": recruitment.application_deadline,
            "interview_date": recruitment.interview_date,
            "job_description": recruitment.job_description,
            "selection_process": recruitment.selection_process,
        }
        eligibility_ctx = {
            "matched_skills": eligibility.matched_skills,
            "missing_skills": eligibility.missing_skills,
            "reasons": eligibility.reasons,
        }
        raw_plan = self._gemini.generate_preparation_plan(
            student_context=student_ctx,
            recruitment_context=recruitment_ctx,
            eligibility_context=eligibility_ctx,
        )
        return PreparationPlanSchema.model_validate(raw_plan)

    @staticmethod
    def _tool_create_tasks(
        db: Session,
        student: Student,
        recruitment: Recruitment,
        plan: PreparationPlanSchema,
    ) -> list[PreparationTask]:
        now = datetime.now(timezone.utc)
        created: list[PreparationTask] = []
        total = len(plan.tasks)
        for idx, item in enumerate(plan.tasks):
            due_date = _compute_task_due_date(
                recruitment=recruitment,
                days_before_deadline=item.days_before_deadline,
                task_index=idx,
                total_tasks=total,
                now=now,
            )
            task = PreparationTask(
                recruitment_id=recruitment.id,
                student_id=student.id,
                title=item.title,
                description=item.description,
                due_date=due_date,
                status="pending",
            )
            db.add(task)
            created.append(task)
        db.flush()
        return created

    @staticmethod
    def _tool_create_approval(
        db: Session,
        student: Student,
        recruitment: Recruitment,
    ) -> Approval:
        description = (
            f"Approve future application submission for {student.name} "
            f"(student_id={student.id}) to {recruitment.company_name} — "
            f"{recruitment.role} (recruitment_id={recruitment.id})."
        )
        existing = db.execute(
            select(Approval).where(
                Approval.action_type == "application_submission_approval",
                Approval.action_description == description,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        approval = Approval(
            student_id=student.id,
            action_type="application_submission_approval",
            action_description=description,
            status="pending",
        )
        db.add(approval)
        db.flush()
        return approval

    @staticmethod
    def _upsert_application(
        db: Session,
        student: Student,
        recruitment: Recruitment,
        eligibility_status: str,
    ) -> None:
        existing = db.execute(
            select(Application).where(
                Application.student_id == student.id,
                Application.recruitment_id == recruitment.id,
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                Application(
                    student_id=student.id,
                    recruitment_id=recruitment.id,
                    status="pending",
                    eligibility_status=eligibility_status,
                )
            )
        else:
            existing.eligibility_status = eligibility_status

    def run(self, db: Session, student_id: int, recruitment_id: int) -> AgentRunResponse:
        """Execute the controlled eligibility & preparation-plan workflow."""
        student: Student = self.tools.invoke("get_student_profile", db, student_id)
        recruitment: Recruitment = self.tools.invoke(
            "get_recruitment_opportunity", db, recruitment_id
        )

        input_summary = json.dumps(
            {
                "student_id": student.id,
                "student_name": student.name,
                "recruitment_id": recruitment.id,
                "company_name": recruitment.company_name,
                "role": recruitment.role,
            }
        )

        eligibility: EligibilityResult = self.tools.invoke(
            "evaluate_eligibility", student, recruitment
        )
        self._upsert_application(db, student, recruitment, eligibility.status)

        # Prevent duplicate task creation if tasks already exist for this student & recruitment.
        existing_tasks = list(
            db.execute(
                select(PreparationTask)
                .where(
                    PreparationTask.recruitment_id == recruitment.id,
                    PreparationTask.student_id == student.id,
                )
                .order_by(PreparationTask.id.asc())
            )
            .scalars()
            .all()
        )
        if existing_tasks:
            approval = self.tools.invoke("create_approval_request", db, student, recruitment)
            execution = AgentExecution(
                student_id=student.id,
                task_name=self.TASK_NAME,
                status="completed",
                input_summary=input_summary,
                output_summary=json.dumps(
                    {
                        "eligibility_status": eligibility.status,
                        "duplicate_prevented": True,
                        "existing_tasks_count": len(existing_tasks),
                    }
                ),
            )
            db.add(execution)
            db.commit()
            db.refresh(execution)

            return AgentRunResponse(
                execution_id=execution.id,
                duplicate_prevented=True,
                student=StudentRead.model_validate(student),
                recruitment=RecruitmentRead.model_validate(recruitment),
                eligibility=eligibility,
                preparation_plan=None,
                created_tasks=[PreparationTaskRead.model_validate(t) for t in existing_tasks],
                approval=ApprovalRead.model_validate(approval),
                execution=AgentExecutionRead.model_validate(execution),
            )

        if not eligibility.is_eligible:
            execution = AgentExecution(
                student_id=student.id,
                task_name=self.TASK_NAME,
                status="completed",
                input_summary=input_summary,
                output_summary=json.dumps(
                    {
                        "eligibility_status": eligibility.status,
                        "reasons": eligibility.reasons,
                        "tasks_created": 0,
                    }
                ),
            )
            db.add(execution)
            db.commit()
            db.refresh(execution)

            return AgentRunResponse(
                execution_id=execution.id,
                duplicate_prevented=False,
                student=StudentRead.model_validate(student),
                recruitment=RecruitmentRead.model_validate(recruitment),
                eligibility=eligibility,
                preparation_plan=None,
                created_tasks=[],
                approval=None,
                execution=AgentExecutionRead.model_validate(execution),
            )

        # Eligible: generate preparation plan via Gemini and validate before DB writes.
        try:
            plan: PreparationPlanSchema = self.tools.invoke(
                "generate_preparation_plan", student, recruitment, eligibility
            )
        except GeminiServiceError as exc:
            execution = AgentExecution(
                student_id=student.id,
                task_name=self.TASK_NAME,
                status="failed",
                input_summary=input_summary,
                output_summary=json.dumps(
                    {
                        "eligibility_status": eligibility.status,
                        "error": exc.message,
                    }
                ),
            )
            db.add(execution)
            db.commit()
            raise AgentExecutionError(exc.message, status_code=exc.status_code) from exc
        except ValidationError as exc:
            error_msg = f"Generated preparation plan failed validation: {exc.errors()}"
            execution = AgentExecution(
                student_id=student.id,
                task_name=self.TASK_NAME,
                status="failed",
                input_summary=input_summary,
                output_summary=json.dumps(
                    {
                        "eligibility_status": eligibility.status,
                        "error": error_msg,
                    }
                ),
            )
            db.add(execution)
            db.commit()
            raise AgentExecutionError(error_msg, status_code=422) from exc

        created_tasks: list[PreparationTask] = self.tools.invoke(
            "create_preparation_tasks", db, student, recruitment, plan
        )
        approval: Approval = self.tools.invoke(
            "create_approval_request", db, student, recruitment
        )

        execution = AgentExecution(
            student_id=student.id,
            task_name=self.TASK_NAME,
            status="completed",
            input_summary=input_summary,
            output_summary=json.dumps(
                {
                    "eligibility_status": eligibility.status,
                    "plan_summary": plan.summary,
                    "tasks_created": len(created_tasks),
                    "approval_id": approval.id,
                }
            ),
        )
        db.add(execution)
        db.commit()
        db.refresh(execution)
        for task in created_tasks:
            db.refresh(task)
        db.refresh(approval)

        return AgentRunResponse(
            execution_id=execution.id,
            duplicate_prevented=False,
            student=StudentRead.model_validate(student),
            recruitment=RecruitmentRead.model_validate(recruitment),
            eligibility=eligibility,
            preparation_plan=plan,
            created_tasks=[PreparationTaskRead.model_validate(t) for t in created_tasks],
            approval=ApprovalRead.model_validate(approval),
            execution=AgentExecutionRead.model_validate(execution),
        )
