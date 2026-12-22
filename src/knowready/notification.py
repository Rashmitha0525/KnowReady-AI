"""Assessment summary emails for the Project Lead, and delivery providers.

Delivery modes (nothing is ever sent by default)
------------------------------------------------
* ``preview``      - write each email locally as Markdown + .eml (opens in Outlook
                     as an unsent draft). No network. **Default.**
* ``graph-draft``  - create a draft in the signed-in user's Outlook Drafts folder via
                     Microsoft Graph. Nothing is sent; a person reviews and sends it.
* ``graph-send``   - send via Microsoft Graph. Requires BOTH the environment setting
                     KNOWREADY_EMAIL_SEND_ENABLED=true AND an explicit approval flag
                     (``--approve-send``) on every run.

Privacy: the email never contains contact emails, phone numbers, URLs, postcodes
or API keys. All free text from the assessment is passed through the same
redaction used before AI calls, plus a secret scrub. Logs record only the
response ID and the delivery status.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from email.message import EmailMessage as MimeMessage
from enum import Enum
from html import escape
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from .ai_models import HUMAN_DECISION_PENDING, AIReviewStatus, OrganisationAssessment
from .ai_review import redact

log = logging.getLogger("knowready.notification")

PLACEHOLDER_RECIPIENT = "project.lead@example.org"
_SECRET_RE = re.compile(r"\b(?:sk-ant-[A-Za-z0-9\-_]{8,}|sk-[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-.]+)")
CATEGORY_LABELS = {
    "vague_process_description": "Vague process description",
    "missing_or_insufficient_documentation": "Missing or insufficient documentation",
    "contradictory_answers": "Contradictory answers",
    "weak_data_quality_explanation": "Weak data-quality explanation",
    "unclear_ai_usage_or_governance": "Unclear AI usage or governance",
    "needs_clarification": "Needs clarification",
}


def sanitise(text: Optional[str]) -> str:
    """Redact contact details and anything that looks like a credential."""
    if not text:
        return ""
    return _SECRET_RE.sub("[REDACTED SECRET]", redact(str(text)) or "")


# --------------------------------------------------------------------------- #
# Email model and generation
# --------------------------------------------------------------------------- #
class EmailDraft(BaseModel):
    response_id: str
    to: list[str]
    subject: str
    body_text: str
    body_html: str


def _follow_up_questions(a: OrganisationAssessment) -> list[str]:
    questions = [sanitise(q) for q in a.follow_up_questions]
    if not questions and a.rule_failures:
        # INCOMPLETE / rule-only cases: turn missing answers into simple requests.
        for r in a.rule_failures:
            if r["check_id"].startswith("M-"):
                label = r["check"].split(":", 1)[-1].strip()
                questions.append(f"Please provide your answer for: {label}.")
    return questions


def build_email(a: OrganisationAssessment, recipient: str | None = None) -> EmailDraft:
    org = sanitise(a.organisation_name) or "(organisation name not provided)"
    rid = sanitise(a.response_id)
    ai = a.ai_review
    ai_status = {AIReviewStatus.COMPLETED: f"Completed ({len(ai.findings)} observation(s))",
                 AIReviewStatus.FAILED: "FAILED - manual review required",
                 AIReviewStatus.SKIPPED: "Not run (submission incomplete)"}[ai.status]
    mock = ai.provider == "mock"
    questions = _follow_up_questions(a)
    # The decision line is fixed text: nothing from the assessment or the AI can change it.
    decision = HUMAN_DECISION_PENDING

    subject = f"[KnowReady AI] Assessment summary: {org} ({rid}) - {a.rule_status}"

    # ---------- plain text ----------
    t = [
        "Dear Project Lead,", "",
        "This is an automated first-check summary of a Knowledge-to-AI Readiness questionnaire submission.",
        "It is a prototype output for review, not an official assessment.", "",
        f"Organisation:             {org}",
        f"Submission ID:            {rid}",
        f"Submitted:                {a.submitted_at or '-'}",
        f"Rule-based status:        {a.rule_status}   (illustrative rules {a.rules_version})",
        f"AI review status:         {ai_status}" + ("   [mock mode - not a language model]" if mock else ""),
        f"Human review required:    {'Yes' if a.requires_human_review else 'No'}",
        f"Official decision:        {decision}", "",
        f"Suggested next step: {sanitise(a.suggested_next_step)}", "",
        "1. RULE-BASED FINDINGS (deterministic checks)",
    ]
    t += [f"   - {sanitise(r['message'] or r['check'])}" for r in a.rule_failures] or ["   - All rule-based checks passed."]
    t += ["", "2. AI-GENERATED OBSERVATIONS - ADVISORY ONLY, PLEASE VERIFY"]
    if ai.status == AIReviewStatus.FAILED:
        t.append("   - The AI review could not be completed. Please review the answers manually.")
    elif ai.status == AIReviewStatus.SKIPPED:
        t.append("   - Not run because mandatory answers are missing.")
    elif not ai.findings:
        t.append("   - No observations.")
    for i, f in enumerate(ai.findings, 1):
        verified = "" if f.evidence_verified else " (quote NOT found in the answers - check)"
        t += [f"   AI-{i}. {CATEGORY_LABELS.get(f.category.value, f.category.value)} - severity {f.severity.value}",
              f"         Evidence: \"{sanitise(f.evidence)}\"{verified}",
              f"         Why: {sanitise(f.explanation)}"]
    t += ["", "3. RECOMMENDED FOLLOW-UP QUESTIONS FOR THE ORGANISATION"]
    t += [f"   {i}. {q}" for i, q in enumerate(questions, 1)] or ["   - No follow-up questions were generated."]
    t += ["", "Notes:",
          "- The rules used are illustrative examples, not official University of Essex or project criteria.",
          "- AI observations may be wrong and must be checked by a person before use.",
          "- The organisation's contact details are deliberately not included in this email.",
          "", "KnowReady AI prototype (automated message)"]
    body_text = "\n".join(t)

    # ---------- HTML (Outlook) ----------
    def li(items):
        return "".join(f"<li>{escape(x)}</li>" for x in items)

    rule_items = [sanitise(r["message"] or r["check"]) for r in a.rule_failures] or ["All rule-based checks passed."]
    if ai.status == AIReviewStatus.FAILED:
        ai_html = "<p><b>The AI review could not be completed. Please review the answers manually.</b></p>"
    elif ai.status == AIReviewStatus.SKIPPED:
        ai_html = "<p>Not run because mandatory answers are missing.</p>"
    elif not ai.findings:
        ai_html = "<p>No observations.</p>"
    else:
        ai_html = "<ol>" + "".join(
            f"<li><b>{escape(CATEGORY_LABELS.get(f.category.value, f.category.value))}</b> "
            f"(severity {escape(f.severity.value)})<br>Evidence: &ldquo;{escape(sanitise(f.evidence))}&rdquo;"
            f"{'' if f.evidence_verified else ' <i>(quote not found in the answers - check)</i>'}"
            f"<br>Why: {escape(sanitise(f.explanation))}</li>" for f in ai.findings) + "</ol>"
    rows = [("Organisation", org), ("Submission ID", rid), ("Submitted", str(a.submitted_at or "-")),
            ("Rule-based status", f"{a.rule_status} (illustrative rules {a.rules_version})"),
            ("AI review status", ai_status + (" [mock mode - not a language model]" if mock else "")),
            ("Human review required", "Yes" if a.requires_human_review else "No"),
            ("Official decision", decision)]
    body_html = (
        "<div style=\"font-family:Calibri,Arial,sans-serif;font-size:11pt;color:#222\">"
        "<p>Dear Project Lead,</p><p>This is an automated first-check summary of a Knowledge-to-AI Readiness "
        "questionnaire submission. It is a prototype output for review, <b>not an official assessment</b>.</p>"
        "<table cellpadding=\"4\" style=\"border-collapse:collapse;border:1px solid #ccc\">"
        + "".join(f"<tr><td style=\"border:1px solid #ccc\"><b>{escape(k)}</b></td>"
                  f"<td style=\"border:1px solid #ccc\">{escape(v)}</td></tr>" for k, v in rows)
        + f"</table><p><b>Suggested next step:</b> {escape(sanitise(a.suggested_next_step))}</p>"
        f"<h3>1. Rule-based findings (deterministic checks)</h3><ul>{li(rule_items)}</ul>"
        "<h3>2. AI-generated observations &ndash; advisory only, please verify</h3>" + ai_html
        + "<h3>3. Recommended follow-up questions for the organisation</h3>"
        + (f"<ol>{li(questions)}</ol>" if questions else "<p>No follow-up questions were generated.</p>")
        + "<p style=\"font-size:9pt;color:#666\">The rules used are illustrative examples, not official University "
        "of Essex or project criteria. AI observations may be wrong and must be checked by a person. The "
        "organisation's contact details are deliberately not included.<br>KnowReady AI prototype (automated message)"
        "</p></div>")

    to = recipient or os.getenv("KNOWREADY_PROJECT_LEAD_EMAIL") or PLACEHOLDER_RECIPIENT
    return EmailDraft(response_id=a.response_id, to=[to], subject=subject, body_text=body_text, body_html=body_html)


# --------------------------------------------------------------------------- #
# Delivery
# --------------------------------------------------------------------------- #
class DeliveryStatus(str, Enum):
    PREVIEW_SAVED = "preview_saved"   # written to disk only - NOT sent
    DRAFT_CREATED = "draft_created"   # saved in Outlook Drafts - NOT sent
    SENT = "sent"
    BLOCKED = "blocked"               # sending not enabled / not approved
    FAILED = "failed"


class DeliveryResult(BaseModel):
    response_id: str
    status: DeliveryStatus
    detail: str = ""
    files: list[str] = Field(default_factory=list)

    @property
    def was_sent(self) -> bool:
        return self.status == DeliveryStatus.SENT


class EmailAuthError(RuntimeError):
    pass


class EmailProvider(ABC):
    name = "base"

    @abstractmethod
    def deliver(self, email: EmailDraft) -> DeliveryResult: ...


class PreviewProvider(EmailProvider):
    """Writes Markdown + .eml files. Never touches the network."""

    name = "preview"

    def __init__(self, out_dir: str | Path):
        self.out_dir = Path(out_dir)

    def deliver(self, email: EmailDraft) -> DeliveryResult:
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            safe_id = re.sub(r"[^A-Za-z0-9_\-]", "_", email.response_id)
            md = self.out_dir / f"{safe_id}.md"
            md.write_text(f"**PREVIEW ONLY - NOT SENT**\n\n**To:** {', '.join(email.to)}  \n"
                          f"**Subject:** {email.subject}\n\n---\n\n```text\n{email.body_text}\n```\n", encoding="utf-8")
            mime = MimeMessage()
            mime["To"], mime["Subject"] = ", ".join(email.to), email.subject
            mime["X-Unsent"] = "1"  # Outlook opens it as an editable, unsent draft
            mime.set_content(email.body_text)
            mime.add_alternative(email.body_html, subtype="html")
            eml = self.out_dir / f"{safe_id}.eml"
            eml.write_bytes(bytes(mime))
        except OSError as exc:
            return DeliveryResult(response_id=email.response_id, status=DeliveryStatus.FAILED,
                                  detail=f"Could not write preview: {exc}")
        return DeliveryResult(response_id=email.response_id, status=DeliveryStatus.PREVIEW_SAVED,
                              detail="Preview saved locally. Not sent.", files=[str(md), str(eml)])


class GraphProvider(EmailProvider):
    """Microsoft Graph (Outlook). Draft by default; sending needs config AND approval.

    Needs a delegated access token with Mail.ReadWrite (drafts) or Mail.Send in
    KNOWREADY_GRAPH_ACCESS_TOKEN. University tenants may not allow students to
    grant these permissions - see the README.
    """

    name = "graph"
    BASE = "https://graph.microsoft.com/v1.0"

    def __init__(self, send: bool = False, approved: bool = False, token: str | None = None, timeout: float = 30):
        self.token = token or os.getenv("KNOWREADY_GRAPH_ACCESS_TOKEN")
        self.send = send
        self.approved = approved
        self.send_enabled = os.getenv("KNOWREADY_EMAIL_SEND_ENABLED", "false").strip().lower() == "true"
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict) -> dict:
        req = urllib.request.Request(f"{self.BASE}{path}", method=method, data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise EmailAuthError(f"Microsoft Graph refused access (HTTP {exc.code}). The token is missing "
                                     "the required permission or has expired.") from None
            raise RuntimeError(f"Microsoft Graph error HTTP {exc.code}") from None

    def deliver(self, email: EmailDraft) -> DeliveryResult:
        rid = email.response_id
        if not self.token:
            return DeliveryResult(response_id=rid, status=DeliveryStatus.FAILED,
                                  detail="No Microsoft Graph token configured (KNOWREADY_GRAPH_ACCESS_TOKEN).")
        if self.send and not (self.send_enabled and self.approved):
            return DeliveryResult(response_id=rid, status=DeliveryStatus.BLOCKED,
                                  detail="Sending blocked: needs KNOWREADY_EMAIL_SEND_ENABLED=true AND --approve-send.")
        message = {"subject": email.subject, "body": {"contentType": "HTML", "content": email.body_html},
                   "toRecipients": [{"emailAddress": {"address": a}} for a in email.to]}
        try:
            if self.send:
                self._request("POST", "/me/sendMail", {"message": message, "saveToSentItems": True})
                return DeliveryResult(response_id=rid, status=DeliveryStatus.SENT, detail="Sent via Microsoft Graph.")
            self._request("POST", "/me/messages", message)
            return DeliveryResult(response_id=rid, status=DeliveryStatus.DRAFT_CREATED,
                                  detail="Draft created in Outlook Drafts. Not sent.")
        except EmailAuthError as exc:
            return DeliveryResult(response_id=rid, status=DeliveryStatus.FAILED, detail=str(exc))
        except Exception as exc:  # network, timeout, server error - never crash the batch
            return DeliveryResult(response_id=rid, status=DeliveryStatus.FAILED,
                                  detail=f"Delivery failed: {type(exc).__name__}")


def get_email_provider(mode: str, out_dir: str | Path, approve_send: bool = False) -> EmailProvider:
    if mode == "preview":
        return PreviewProvider(out_dir)
    if mode == "graph-draft":
        return GraphProvider(send=False)
    if mode == "graph-send":
        return GraphProvider(send=True, approved=approve_send)
    raise ValueError(f"Unknown email mode '{mode}'. Use preview, graph-draft or graph-send.")


def load_assessments(path: str | Path) -> list[OrganisationAssessment]:
    """Reuse the assessments written by assess.py (reports/assessments.json)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [OrganisationAssessment.model_validate({k: v for k, v in d.items() if k != "contact_email_masked"})
            for d in data]


def notify_all(assessments: list[OrganisationAssessment], provider: EmailProvider,
               recipient: str | None = None) -> list[DeliveryResult]:
    results = []
    for a in assessments:
        result = provider.deliver(build_email(a, recipient))
        log.info("email %s -> %s", a.response_id, result.status.value)  # no personal data in logs
        results.append(result)
    return results
