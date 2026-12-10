"""Deterministic eligibility evaluation service for campus recruitment drives."""

import json
import re
from datetime import datetime, timezone

from app.models.models import Recruitment, Student
from app.schemas.agent import EligibilityResult


def _parse_skill_list(raw_skills: str | None) -> list[str]:
    """Parse skills from JSON array string or comma-separated text."""
    if not raw_skills or not raw_skills.strip():
        return []
    stripped = raw_skills.strip()
    if stripped.startswith("["):
        try:
            loaded = json.loads(stripped)
            if isinstance(loaded, list):
                return [str(item).strip() for item in loaded if str(item).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in stripped.split(",") if part.strip()]


def _normalize_batch_tokens(batch_text: str) -> set[str]:
    """Extract normalized batch tokens (e.g. '2026', 'btech') for comparison."""
    tokens = re.split(r"[,/;&\s]+", batch_text.strip().lower())
    return {tok for tok in tokens if tok}


class EligibilityService:
    """Evaluates student eligibility using explicit, deterministic backend rules."""

    def evaluate(
        self,
        student: Student,
        recruitment: Recruitment,
        now: datetime | None = None,
    ) -> EligibilityResult:
        """Evaluate whether a student meets all explicit recruitment criteria."""
        current_time = now or datetime.now(timezone.utc)
        is_eligible = True
        reasons: list[str] = []
        missing_student_info: list[str] = []
        missing_recruitment_info: list[str] = []

        # 1. Eligible batch check
        student_batch = (student.batch or "").strip()
        if not student_batch:
            is_eligible = False
            missing_student_info.append("Student batch is missing.")
            reasons.append("Cannot verify batch eligibility because student batch is missing.")
        elif not recruitment.eligible_batch or not recruitment.eligible_batch.strip():
            missing_recruitment_info.append("Eligible batch is not specified in the recruitment opportunity.")
            reasons.append("Eligible batch not specified by recruitment; batch check skipped.")
        else:
            student_tokens = _normalize_batch_tokens(student_batch)
            allowed_tokens = _normalize_batch_tokens(recruitment.eligible_batch)
            batch_match = bool(student_tokens & allowed_tokens) or (
                student_batch.lower() in recruitment.eligible_batch.lower()
            )
            if batch_match:
                reasons.append(
                    f"Batch '{student_batch}' matches eligible batch '{recruitment.eligible_batch}'."
                )
            else:
                is_eligible = False
                reasons.append(
                    f"Student batch '{student_batch}' does not match eligible batch '{recruitment.eligible_batch}'."
                )

        # 2. Minimum CGPA check
        if student.cgpa is None:
            is_eligible = False
            missing_student_info.append("Student CGPA is missing.")
            reasons.append("Cannot verify CGPA eligibility because student CGPA is missing.")
        elif recruitment.minimum_cgpa is None:
            missing_recruitment_info.append("Minimum CGPA is not specified in the recruitment opportunity.")
            reasons.append("Minimum CGPA not specified by recruitment; CGPA check skipped.")
        else:
            if student.cgpa >= recruitment.minimum_cgpa:
                reasons.append(
                    f"CGPA {student.cgpa:.2f} meets minimum requirement {recruitment.minimum_cgpa:.2f}."
                )
            else:
                is_eligible = False
                reasons.append(
                    f"Student CGPA {student.cgpa:.2f} is below minimum required CGPA {recruitment.minimum_cgpa:.2f}."
                )

        # 3. Required skills check
        req_skills = _parse_skill_list(recruitment.required_skills)
        student_skills = _parse_skill_list(student.skills)
        student_skills_lower = {s.lower() for s in student_skills}

        matched_skills: list[str] = []
        missing_skills: list[str] = []

        if not req_skills:
            missing_recruitment_info.append("Required skills are not specified in the recruitment opportunity.")
            reasons.append("No required skills specified; skills check skipped.")
        elif not student_skills:
            missing_student_info.append("Student skills are not listed.")
            missing_skills = list(req_skills)
            reasons.append(
                "Student has no skills listed; required skills to prepare: "
                + ", ".join(req_skills)
                + "."
            )
        else:
            for skill in req_skills:
                if skill.lower() in student_skills_lower:
                    matched_skills.append(skill)
                else:
                    missing_skills.append(skill)

            if matched_skills:
                reasons.append("Matched skills: " + ", ".join(matched_skills) + ".")
            else:
                is_eligible = False
                reasons.append(
                    "Student skills do not match any of the required skills: "
                    + ", ".join(req_skills)
                    + "."
                )
            if missing_skills:
                reasons.append("Skill gaps to address: " + ", ".join(missing_skills) + ".")

        # 4. Application deadline check (if explicitly provided)
        if recruitment.application_deadline is not None:
            deadline = recruitment.application_deadline
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            if deadline < current_time:
                is_eligible = False
                reasons.append(
                    f"Application deadline ({deadline.date().isoformat()}) has already passed."
                )
            else:
                reasons.append(
                    f"Application deadline ({deadline.date().isoformat()}) is still open."
                )

        return EligibilityResult(
            is_eligible=is_eligible,
            status="eligible" if is_eligible else "ineligible",
            reasons=reasons,
            missing_student_info=missing_student_info,
            missing_recruitment_info=missing_recruitment_info,
            matched_skills=matched_skills,
            missing_skills=missing_skills,
        )
