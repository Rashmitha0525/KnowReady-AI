"""AI review engine: sends the questionnaire answers (never contact details) to an
LLM provider and turns the reply into validated `AIFinding` objects.

Safety properties
-----------------
* Privacy: only answer fields are sent. The organisation name, contact email,
  response ID and timestamp are never included, and email addresses / phone
  numbers inside free-text answers are redacted before sending.
* Robustness: provider errors, timeouts and malformed JSON never crash the
  batch - the review is marked FAILED and routed to manual review.
* Grounding: each finding's quoted evidence is checked against the actual
  answers; unverifiable evidence is flagged and forces human review.
* Advisory only: the prompt tells the model not to make qualification
  decisions, and nothing it returns can set the official decision.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from .ai_models import AIFinding, AIReview, AIReviewStatus, LLMOutput
from .llm_providers import LLMError, LLMProvider
from .models import Submission

# Only these fields are ever sent to an AI provider.
AI_FIELDS: dict[str, str] = {
    "organisation_size": "Q3 Organisation size (employees)",
    "process_to_improve": "Q4 Which business process would you most like to improve, and why?",
    "processes_documented": "Q5 Are your business processes documented?",
    "documentation_location": "Q6 Where is your process documentation stored?",
    "data_quality": "Q7 How would you rate the quality of your organisation's data? (1-5)",
    "knowledge_management_system": "Q8 Does your organisation have a central knowledge management system?",
    "ai_tools": "Q9 Is your organisation currently using any AI tools? If yes, which ones and for what?",
    "data_governance_policy": "Q10 Do you have a documented data governance policy?",
    "timeline": "Q11 When would you like to start improving your processes?",
}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# Obfuscated addresses: "jane dot smith at example dot com", "jane [at] example [dot] com"
_OBFUSCATED_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+\-]+(?:\s*(?:\[|\()?\s*dot\s*(?:\]|\))?\s*[A-Za-z0-9_%+\-]+)*"
    r"\s*(?:\[|\()\s*at\s*(?:\]|\))\s*|"
    r"[A-Za-z0-9._%+\-]+(?:\s+dot\s+[A-Za-z0-9_%+\-]+)*\s+at\s+(?=[A-Za-z0-9\-]+\s*(?:\[|\()?\s*dot\b)",
    re.IGNORECASE)
_OBFUSCATED_TAIL_RE = re.compile(
    r"\[REDACTED EMAIL\]\s*[A-Za-z0-9\-]+(?:\s*(?:\[|\()?\s*dot\s*(?:\]|\))?\s*[A-Za-z]{2,})+", re.IGNORECASE)
# Phone numbers: 9+ digits with spaces, dashes, dots or brackets, optional +country code.
_PHONE_RE = re.compile(r"(?<![\w])(?:\+?\d[\d\s\-().]{7,}\d)(?![\w])")
_URL_RE = re.compile(r"\b(?:https?://|www\.)[^\s<>\"']+", re.IGNORECASE)
# UK postcodes (contact address), e.g. "CO4 3SQ", "SW1A 1AA".
_POSTCODE_RE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.IGNORECASE)

SYSTEM_PROMPT = """You are assisting a university research team that screens organisations' answers to an
"Organisational Knowledge and AI Readiness" questionnaire. You review the answers and point out
information that is vague, missing, insufficient, contradictory or unclear, so a researcher can ask
follow-up questions.

Rules:
- You do NOT decide whether the organisation qualifies. Never state or imply a qualification decision.
- Only use the answers provided. Do not invent facts about the organisation.
- "evidence" must quote the relevant answer text exactly (or "Qn: <answer>" for short options).
- Use only these categories: vague_process_description, missing_or_insufficient_documentation,
  contradictory_answers, weak_data_quality_explanation, unclear_ai_usage_or_governance, needs_clarification.
- severity is one of: low, medium, high.
- Each finding needs a short explanation and one polite follow-up question for the organisation.
- If nothing needs follow-up, return an empty findings list.

Reply with JSON only, no other text, in exactly this shape:
{"summary": "<one or two sentences>",
 "findings": [{"category": "...", "severity": "...", "evidence": "...", "explanation": "...",
               "follow_up_question": "...", "requires_human_review": true}]}"""


def _is_phone(match: re.Match) -> bool:
    digits = re.sub(r"\D", "", match.group(0))
    return 9 <= len(digits) <= 15  # avoids short numbers like "10-49" or "3-6"


def redact(text: str | None, extra_terms: list[str] | None = None) -> str | None:
    """Remove contact details from free text before it leaves the system.

    Covers email addresses (plain and obfuscated), phone numbers, URLs, UK
    postcodes and any `extra_terms` (e.g. the organisation's own name).
    Personal names in free text cannot be detected reliably by rules - see
    docs/ARCHITECTURE.md (residual risk).
    """
    if text is None:
        return None
    text = _EMAIL_RE.sub("[REDACTED EMAIL]", text)
    text = _URL_RE.sub("[REDACTED URL]", text)
    text = _OBFUSCATED_EMAIL_RE.sub("[REDACTED EMAIL] ", text)
    text = _OBFUSCATED_TAIL_RE.sub("[REDACTED EMAIL]", text)
    text = _PHONE_RE.sub(lambda m: "[REDACTED PHONE]" if _is_phone(m) else m.group(0), text)
    text = _POSTCODE_RE.sub("[REDACTED POSTCODE]", text)
    for term in extra_terms or []:
        if term and len(term.strip()) >= 3:
            text = re.sub(re.escape(term.strip()), "[ORGANISATION]", text, flags=re.IGNORECASE)
    return " ".join(text.split())


def _org_name_variants(name: str | None) -> list[str]:
    if not name:
        return []
    base = re.sub(r"\s*\((?:SYNTHETIC|TEST)\)\s*$", "", name, flags=re.IGNORECASE).strip()
    return sorted({name.strip(), base}, key=len, reverse=True)


def build_payload(submission: Submission) -> dict[str, Any]:
    """Answer fields only, with contact details and the organisation's own name redacted."""
    extra = _org_name_variants(submission.organisation_name)
    payload: dict[str, Any] = {}
    for field in AI_FIELDS:
        value = getattr(submission, field)
        payload[field] = redact(value, extra) if isinstance(value, str) else value
    return payload


def build_user_prompt(payload: dict[str, Any], rule_findings: list[str] | None = None) -> str:
    lines = ["Questionnaire answers (organisation anonymised):", ""]
    for field, question in AI_FIELDS.items():
        value = payload.get(field)
        lines.append(f"{question}\nAnswer: {value if value not in (None, '') else '[no answer]'}\n")
    if rule_findings:
        lines.append("Automated rule-based checks already flagged (do not repeat unless you add detail):")
        lines += [f"- {f}" for f in rule_findings]
    return "\n".join(lines)


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    elif not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object found in AI response")
        text = text[start:end + 1]
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("AI response JSON is not an object")
    return data


def _normalise(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+ ]", " ", s.casefold()).split())


# Labels the model (or mock) may put before a quoted answer, e.g. "Q7: 5" or "Data quality: 5/5".
_LABEL_TO_FIELD: list[tuple[str, str]] = [
    # Most specific first: "Processes documented" must not match the Q4 "process" pattern.
    (r"^q5$|documented", "processes_documented"),
    (r"^q6$|documentation location|location|stored", "documentation_location"),
    (r"^q3$|organisation size|size", "organisation_size"),
    (r"^q4$|process to improve|business process|^process", "process_to_improve"),
    (r"^q7$|data quality|rating", "data_quality"),
    (r"^q8$|knowledge management", "knowledge_management_system"),
    (r"^q9$|ai tools|ai usage|ai use", "ai_tools"),
    (r"^q10$|governance", "data_governance_policy"),
    (r"^q11$|timeline|start", "timeline"),
]
_MIN_QUOTE_CHARS = 6
_DECISION_RE = re.compile(
    r"\b(?:qualif(?:y|ies|ied|ication)|(?:in)?eligib\w*|(?:does not |doesn't )?meets? the (?:\w+ )?criteria)\b",
    re.IGNORECASE)


def _field_for_label(label: str) -> str | None:
    label = _normalise(label)
    for pattern, field in _LABEL_TO_FIELD:
        if re.search(pattern, label):
            return field
    return None


def _evidence_found(evidence: str, payload: dict[str, Any]) -> bool:
    """True only if every part of the quoted evidence is really in the answers.

    * "Label: value" parts must match the answer of *that* question (exact for
      short options/ratings, substring for free text).
    * Unlabelled quotes must be a substring of one answer and long enough to be
      meaningful; one-word quotes like "No" cannot be verified.
    Parts are separated by " / " (spaces required, so "5/5" or "1-9" stay intact).
    """
    answers = {k: _normalise(str(v)) for k, v in payload.items() if v not in (None, "")}
    parts = [p.strip() for p in re.split(r"\s+/\s+", evidence) if p.strip()]
    if not parts:
        return False
    for part in parts:
        labelled = re.match(r"^\s*([A-Za-z][A-Za-z0-9 ()\-]{0,60}?)\s*:\s*(.+)$", part)
        field = _field_for_label(labelled.group(1)) if labelled else None
        if field:
            value = _normalise(re.sub(r"\s*/\s*5\s*$", "", labelled.group(2)))  # "5/5" -> "5"
            actual = answers.get(field)
            if not value or actual is None:
                return False
            if len(actual) > 40:  # free-text answer: allow a quoted fragment
                if len(value) < _MIN_QUOTE_CHARS or value not in actual:
                    return False
            elif value != actual:
                return False
        else:
            quote = _normalise(part.strip("\"'“”‘’"))
            if len(quote) < _MIN_QUOTE_CHARS or not any(quote in a for a in answers.values()):
                return False
    return True


class AIReviewer:
    def __init__(self, provider: LLMProvider):
        self.provider = provider

    def review(self, submission: Submission, rule_findings: list[str] | None = None) -> AIReview:
        payload = build_payload(submission)
        extra = _org_name_variants(submission.organisation_name)
        safe_rule_findings = [redact(f, extra) for f in (rule_findings or [])]
        base = dict(response_id=submission.response_id, provider=self.provider.name, model=self.provider.model)
        try:
            raw = self.provider.complete(SYSTEM_PROMPT, build_user_prompt(payload, safe_rule_findings), payload)
        except LLMError as exc:
            return AIReview(**base, status=AIReviewStatus.FAILED, error=f"AI provider error: {exc}",
                            summary="AI review unavailable - manual review required.")
        except Exception as exc:  # unexpected provider bug: still never crash the batch
            return AIReview(**base, status=AIReviewStatus.FAILED, error=f"Unexpected error: {type(exc).__name__}: {exc}",
                            summary="AI review unavailable - manual review required.")

        try:
            output = LLMOutput.model_validate(_extract_json(raw))
        except (ValueError, ValidationError) as exc:
            return AIReview(**base, status=AIReviewStatus.FAILED,
                            error=f"Malformed AI output: {str(exc)[:300]}",
                            summary="AI output could not be read - manual review required.")

        findings, notes = [], []
        for i, item in enumerate(output.findings):
            try:
                finding = AIFinding.model_validate({k: v for k, v in item.items()
                                                    if k not in ("source", "evidence_verified")})
            except ValidationError as exc:
                notes.append(f"AI finding #{i + 1} discarded (invalid format): {exc.errors()[0]['msg']}")
                continue
            finding.source = f"AI-generated ({self.provider.name})"
            finding.evidence_verified = _evidence_found(finding.evidence, payload)
            if not finding.evidence_verified:
                finding.requires_human_review = True
                notes.append(f"AI finding #{i + 1}: quoted evidence not found in the answers - check manually.")
            findings.append(finding)

        # The model must not make (or appear to make) qualification decisions.
        decision_text = [output.summary] + [f.explanation for f in findings]
        if any(_DECISION_RE.search(t or "") for t in decision_text):
            notes.append("AI text mentions qualification/eligibility/approval. This is ignored: the official "
                         "decision is reserved for the Project Lead.")
            for f in findings:
                f.requires_human_review = True

        if output.findings and not findings:
            return AIReview(**base, status=AIReviewStatus.FAILED, notes=notes,
                            error="All AI findings were malformed.",
                            summary="AI output could not be used - manual review required.")
        return AIReview(**base, status=AIReviewStatus.COMPLETED, findings=findings,
                        summary=redact(output.summary) or "", notes=notes)

    def skipped(self, submission: Submission, reason: str) -> AIReview:
        return AIReview(response_id=submission.response_id, status=AIReviewStatus.SKIPPED,
                        provider=self.provider.name, model=self.provider.model, summary=reason)
