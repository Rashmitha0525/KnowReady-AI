"""Pydantic models for AI-generated observations and combined assessments.

AI output is always labelled as AI-generated and is advisory only. It never
sets an official qualification decision - that field is reserved for the
Project Lead (a human).
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator

AI_DISCLAIMER = (
    "AI-generated observations are advisory only. They may be wrong and must be checked by a person. "
    "They do not constitute an official University of Essex or research-project qualification decision."
)
HUMAN_DECISION_PENDING = "PENDING - decision reserved for the Project Lead"


class FindingCategory(str, Enum):
    VAGUE_PROCESS = "vague_process_description"
    INSUFFICIENT_DOCUMENTATION = "missing_or_insufficient_documentation"
    CONTRADICTION = "contradictory_answers"
    WEAK_DATA_QUALITY = "weak_data_quality_explanation"
    UNCLEAR_AI_GOVERNANCE = "unclear_ai_usage_or_governance"
    NEEDS_CLARIFICATION = "needs_clarification"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AIFinding(BaseModel):
    """One AI-generated observation about a submission (the LLM's JSON must match this)."""

    category: FindingCategory
    severity: Severity
    evidence: str = Field(min_length=1, description="Quoted text from the response that supports the finding")
    explanation: str = Field(min_length=1)
    follow_up_question: str = Field(min_length=1, description="Question to send to the organisation")
    requires_human_review: bool = True
    # Filled in by our code, not trusted from the model:
    source: str = "AI-generated"
    evidence_verified: Optional[bool] = Field(
        None, description="True if the quoted evidence was found in the submission's answers")

    @field_validator("evidence", "explanation", "follow_up_question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class AIReviewStatus(str, Enum):
    COMPLETED = "completed"
    FAILED = "failed"        # API error or unusable output -> manual review
    SKIPPED = "skipped"      # e.g. submission INCOMPLETE under the rules


class AIReview(BaseModel):
    response_id: str
    status: AIReviewStatus
    provider: str
    model: str
    findings: list[AIFinding] = Field(default_factory=list)
    summary: str = ""
    error: Optional[str] = None
    notes: list[str] = Field(default_factory=list)
    reviewed_at: datetime = Field(default_factory=datetime.now)
    disclaimer: str = AI_DISCLAIMER


class LLMOutput(BaseModel):
    """Schema the LLM is asked to return."""

    summary: str = ""
    findings: list[dict] = Field(default_factory=list)


class OrganisationAssessment(BaseModel):
    """Combined rule-based + AI assessment for one submission. Advisory only."""

    response_id: str
    organisation_name: Optional[str]
    submitted_at: Optional[datetime]
    rule_status: str
    rule_failures: list[dict]
    rules_version: str
    ai_review: AIReview
    suggested_next_step: str
    follow_up_questions: list[str]
    requires_human_review: bool
    official_decision: str = HUMAN_DECISION_PENDING
    disclaimer: str
