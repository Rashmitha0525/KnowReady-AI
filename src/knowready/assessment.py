"""Combine rule-based validation and AI observations into one advisory assessment
per organisation, and export the results (JSON, CSV, one Markdown file each).

The official qualification decision is never made here: every assessment
carries `official_decision = "PENDING - decision reserved for the Project Lead"`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .ai_models import AI_DISCLAIMER, AIReviewStatus, OrganisationAssessment
from .ai_review import AIReviewer
from .config import load_column_config, load_rules
from .ingestion import ingest_workbook
from .llm_providers import LLMProvider, get_provider
from .models import IngestionResult, Submission, ValidationResult
from .reporting import mask_email, write_reports
from .validation import Validator, known_categories_from_rules


def _next_step(rule_status: str, statuses: dict, ai_status: AIReviewStatus, n_ai: int) -> str:
    if rule_status == statuses["incomplete"]:
        return "Ask the organisation to complete the missing mandatory answers before any assessment."
    if ai_status == AIReviewStatus.FAILED:
        return "AI review failed - Project Lead to review the answers manually."
    if rule_status == statuses["follow_up"] or n_ai:
        return "Send the follow-up questions below, then the Project Lead reviews the updated answers."
    return "No issues flagged by rules or AI - ready for the Project Lead's review."


def assess(submission: Submission, validation: ValidationResult, reviewer: AIReviewer,
           rules: dict, review_incomplete: bool = False) -> OrganisationAssessment:
    statuses = rules["statuses"]
    failed = validation.failed
    if validation.status == statuses["incomplete"] and not review_incomplete:
        review = reviewer.skipped(submission, "AI review skipped: submission is INCOMPLETE under the rules.")
    else:
        review = reviewer.review(submission, [f"{c.check_id}: {c.message or c.name}" for c in failed])

    questions = []
    for f in review.findings:
        if f.follow_up_question not in questions:
            questions.append(f.follow_up_question)
    rule_failures = [{"check_id": c.check_id, "check": c.name, "message": c.message, "source": "rule-based"}
                     for c in failed]
    # Any AI observation is advisory and must be checked by a person before it is acted on.
    needs_human = bool(failed) or review.status != AIReviewStatus.COMPLETED or bool(review.findings)
    disclaimer = f"{rules.get('disclaimer', '').strip()} {AI_DISCLAIMER}"
    return OrganisationAssessment(
        response_id=submission.response_id, organisation_name=submission.organisation_name,
        submitted_at=submission.submitted_at, rule_status=validation.status, rule_failures=rule_failures,
        rules_version=validation.rules_version, ai_review=review,
        suggested_next_step=_next_step(validation.status, statuses, review.status, len(review.findings)),
        follow_up_questions=questions, requires_human_review=needs_human, disclaimer=disclaimer,
    )


# --------------------------------------------------------------------------- #
def export_assessments(assessments: list[OrganisationAssessment], ingestion: IngestionResult,
                       out_dir: str | Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    per_org = out_dir / "assessments"
    per_org.mkdir(parents=True, exist_ok=True)
    emails = {s.response_id: s.contact_email for s in ingestion.submissions}

    json_path = out_dir / "assessments.json"
    data = [a.model_dump(mode="json") for a in assessments]
    for d in data:  # contact emails are never exported in full
        d["contact_email_masked"] = mask_email(emails.get(d["response_id"]))
    json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    rows = []
    for a in assessments:
        common = {"response_id": a.response_id, "organisation_name": a.organisation_name,
                  "rule_status": a.rule_status, "ai_review_status": a.ai_review.status.value,
                  "ai_provider": f"{a.ai_review.provider}/{a.ai_review.model}",
                  "requires_human_review": a.requires_human_review, "official_decision": a.official_decision}
        for r in a.rule_failures:
            rows.append({**common, "source": "RULE-BASED", "category": r["check_id"], "severity": "",
                         "evidence": "", "explanation": r["message"] or r["check"], "follow_up_question": "",
                         "evidence_verified": ""})
        for f in a.ai_review.findings:
            rows.append({**common, "source": f.source.upper(), "category": f.category.value,
                         "severity": f.severity.value, "evidence": f.evidence, "explanation": f.explanation,
                         "follow_up_question": f.follow_up_question, "evidence_verified": f.evidence_verified})
        if not a.rule_failures and not a.ai_review.findings:
            rows.append({**common, "source": "", "category": "no findings", "severity": "", "evidence": "",
                         "explanation": a.ai_review.error or a.ai_review.summary, "follow_up_question": "",
                         "evidence_verified": ""})
    csv_path = out_dir / "assessment_findings.csv"
    pd.DataFrame(rows).to_csv(csv_path, index=False)

    for a in assessments:
        (per_org / f"{a.response_id}.md").write_text(render_markdown(a, mask_email(emails.get(a.response_id))),
                                                     encoding="utf-8")
    return {"json": json_path, "csv": csv_path, "per_organisation_dir": per_org}


CATEGORY_LABELS = {
    "vague_process_description": "Vague process description",
    "missing_or_insufficient_documentation": "Missing or insufficient documentation",
    "contradictory_answers": "Contradictory answers",
    "weak_data_quality_explanation": "Weak data-quality explanation",
    "unclear_ai_usage_or_governance": "Unclear AI usage or governance",
    "needs_clarification": "Needs clarification",
}


def render_markdown(a: OrganisationAssessment, masked_email: str) -> str:
    r = a.ai_review
    lines = [
        f"# Organisational assessment - {a.organisation_name or a.response_id}",
        "", f"> {a.disclaimer}", "",
        "| | |", "|---|---|",
        f"| Response ID | {a.response_id} |",
        f"| Submitted | {a.submitted_at or '-'} |",
        f"| Contact | {masked_email or '-'} |",
        f"| Rule-based status | **{a.rule_status}** (rules {a.rules_version}) |",
        f"| AI review | {r.status.value} - {r.provider}/{r.model} |",
        f"| Human review required | {'Yes' if a.requires_human_review else 'No'} |",
        f"| **Official decision** | **{a.official_decision}** |",
        "", f"**Suggested next step:** {a.suggested_next_step}", "",
        "## 1. Rule-based findings (deterministic checks)", "",
    ]
    if a.rule_failures:
        lines += [f"- **{f['check_id']}** {f['check']}: {f['message']}" for f in a.rule_failures]
    else:
        lines.append("- All rule-based checks passed.")
    lines += ["", "## 2. AI-generated observations (advisory - verify before use)", "",
              f"_{r.summary}_" if r.summary else ""]
    if r.error:
        lines.append(f"\n**AI review problem:** {r.error}")
    for i, f in enumerate(r.findings, 1):
        verified = {True: "found in answers", False: "NOT found in answers - check", None: "n/a"}[f.evidence_verified]
        lines += ["", f"### AI-{i}. {CATEGORY_LABELS.get(f.category.value, f.category.value)} ({f.severity.value})",
                  f"- **Evidence** ({verified}): \"{f.evidence}\"",
                  f"- **Why it matters:** {f.explanation}",
                  f"- **Suggested follow-up question:** {f.follow_up_question}",
                  f"- **Human review:** {'required' if f.requires_human_review else 'optional'}"]
    if r.notes:
        lines += ["", "AI processing notes:"] + [f"- {n}" for n in r.notes]
    if a.follow_up_questions:
        lines += ["", "## 3. Draft follow-up questions for the organisation", ""]
        lines += [f"{i}. {q}" for i, q in enumerate(a.follow_up_questions, 1)]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
@dataclass
class AssessmentOutput:
    ingestion: IngestionResult
    validations: list[ValidationResult]
    assessments: list[OrganisationAssessment]
    paths: dict[str, Path]


def run_assessment(input_path: str | Path, rules_path: str | Path | None = None,
                   reports_dir: str | Path = "reports", provider: LLMProvider | None = None,
                   columns_path: str | Path | None = None) -> AssessmentOutput:
    """Full pipeline: ingest -> rule validation -> AI review -> combined assessment -> exports."""
    rules = load_rules(rules_path)
    ingestion = ingest_workbook(input_path, load_column_config(columns_path), known_categories_from_rules(rules))
    validations = Validator(rules).validate_all(ingestion.submissions)
    reviewer = AIReviewer(provider or get_provider())
    by_id = {v.row_number: v for v in validations}
    assessments = [assess(s, by_id[s.row_number], reviewer, rules) for s in ingestion.submissions]
    paths = write_reports(ingestion, validations, reports_dir, rules)
    paths = {f"validation_{k}": v for k, v in paths.items()}
    paths.update({f"assessment_{k}": v for k, v in export_assessments(assessments, ingestion, reports_dir).items()})
    return AssessmentOutput(ingestion, validations, assessments, paths)
