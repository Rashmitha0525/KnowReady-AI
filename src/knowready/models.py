"""Pydantic data models shared by ingestion, validation and reporting."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class IssueLevel(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class IngestionIssue(BaseModel):
    """Something noticed while reading the workbook (not a validation verdict)."""

    row_number: Optional[int] = Field(None, description="Excel row number, if row-specific")
    response_id: Optional[str] = None
    field: Optional[str] = None
    level: IssueLevel
    code: str
    message: str


class Submission(BaseModel):
    """One cleaned questionnaire submission (one row of the Responses table)."""

    model_config = ConfigDict(extra="forbid")

    row_number: int
    response_id: str
    submitted_at: Optional[datetime] = None
    organisation_name: Optional[str] = None
    contact_email: Optional[str] = None
    organisation_size: Optional[str] = None
    process_to_improve: Optional[str] = None
    processes_documented: Optional[str] = None
    documentation_location: Optional[str] = None
    data_quality: Optional[int] = None
    knowledge_management_system: Optional[str] = None
    ai_tools: Optional[str] = None
    data_governance_policy: Optional[str] = None
    timeline: Optional[str] = None
    status: Optional[str] = None

    duplicate_response_id: bool = False
    ingestion_notes: list[str] = Field(default_factory=list)


class IngestionResult(BaseModel):
    source_file: str
    table_name: str
    rows_in_table: int
    empty_rows_skipped: int
    submissions: list[Submission]
    issues: list[IngestionIssue]


class CheckOutcome(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    SKIPPED = "skipped"


class CheckResult(BaseModel):
    check_id: str
    name: str
    outcome: CheckOutcome
    severity: str = Field(description="Status a failure leads to: incomplete / follow_up / info")
    message: str = ""


class ValidationResult(BaseModel):
    response_id: str
    row_number: int
    organisation_name: Optional[str] = None
    status: str
    checks: list[CheckResult]
    rules_version: str

    @property
    def failed(self) -> list[CheckResult]:
        return [c for c in self.checks if c.outcome == CheckOutcome.FAIL]

    @property
    def passed(self) -> list[CheckResult]:
        return [c for c in self.checks if c.outcome == CheckOutcome.PASS]
