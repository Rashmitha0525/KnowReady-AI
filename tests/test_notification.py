"""Tests for assessment summary emails and delivery providers. Synthetic data only;
no test sends a real email or contacts Microsoft Graph."""

from __future__ import annotations

import io
import json
import logging
import urllib.error

import pytest

from knowready.ai_models import HUMAN_DECISION_PENDING
from knowready.assessment import run_assessment
from knowready.llm_providers import LLMError, LLMProvider, MockProvider
from knowready.notification import (PLACEHOLDER_RECIPIENT, DeliveryStatus, GraphProvider, PreviewProvider,
                                    build_email, get_email_provider, load_assessments, notify_all)


class FailingProvider(LLMProvider):
    name, model = "fake", "fake-1"

    def complete(self, system, user, payload=None):
        raise LLMError("service unavailable")


@pytest.fixture
def assessments(tmp_path, synthetic_workbook):
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "reports", provider=MockProvider())
    return {a.response_id: a for a in out.assessments}


def _body(email):
    return email.body_text + email.body_html + email.subject


# ---- content ------------------------------------------------------------------ #
def test_email_contains_all_required_sections(assessments):
    e = build_email(assessments["SYN-008"])
    text = e.body_text
    for expected in ["Kestrel Recruitment Partners", "SYN-008", "Rule-based status:", "AI review status:",
                     "RULE-BASED FINDINGS", "AI-GENERATED OBSERVATIONS - ADVISORY ONLY",
                     "RECOMMENDED FOLLOW-UP QUESTIONS", "Human review required:    Yes",
                     f"Official decision:        {HUMAN_DECISION_PENDING}"]:
        assert expected in text
    assert "SYN-008" in e.subject and "READY FOR AI REVIEW" in e.subject
    assert "advisory only" in e.body_html.lower()


def test_complete_submission_email(assessments):
    text = build_email(assessments["SYN-001"]).body_text
    assert "All rule-based checks passed." in text
    assert "No observations." in text
    assert "Human review required:    No" in text
    assert HUMAN_DECISION_PENDING in text


def test_incomplete_submission_email(assessments):
    text = build_email(assessments["SYN-002"]).body_text
    assert "INCOMPLETE" in text and "Not run (submission incomplete)" in text
    assert "Please provide your answer for: Contact email (Q2)." in text
    assert "Please provide your answer for: Timeline (Q11)." in text


def test_ai_findings_are_labelled_advisory(assessments):
    text = build_email(assessments["SYN-005"]).body_text
    ai_section = text.split("2. AI-GENERATED OBSERVATIONS")[1].split("3. RECOMMENDED")[0]
    assert "ADVISORY ONLY" in text and "AI-1. Contradictory answers" in ai_section
    assert "[mock mode - not a language model]" in text


def test_ai_failure_email(tmp_path, synthetic_workbook):
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "r", provider=FailingProvider())
    a = next(x for x in out.assessments if x.response_id == "SYN-001")
    text = build_email(a).body_text
    assert "FAILED - manual review required" in text
    assert "could not be completed. Please review the answers manually." in text
    assert "Human review required:    Yes" in text


def test_missing_follow_up_information(assessments):
    # SYN-003 fails only the email-format rule: no AI questions and no missing answers to request.
    text = build_email(assessments["SYN-003"]).body_text
    assert "No follow-up questions were generated." in text


def test_official_decision_cannot_be_changed(assessments):
    a = assessments["SYN-008"].model_copy(update={"official_decision": "QUALIFIED"})
    e = build_email(a)
    assert "QUALIFIED" not in _body(e) and HUMAN_DECISION_PENDING in e.body_text


# ---- privacy -------------------------------------------------------------------- #
def test_no_contact_details_or_secrets_in_email(assessments):
    a = assessments["SYN-008"]
    leaky_review = a.ai_review.model_copy(deep=True)
    leaky_review.findings[0].evidence = "Email jane.doe@example.com or ring 07700 900123, key sk-ant-api03-abcdefghijklmnop"
    leaky_review.findings[0].explanation = "See https://linkedin.com/in/jane-doe, office CO4 3SQ"
    a = a.model_copy(update={"ai_review": leaky_review,
                             "follow_up_questions": ["Reply to jane.doe@example.com?"],
                             "suggested_next_step": "Call +44 (0)1206 873333"})
    body = _body(build_email(a))
    for secret in ["jane.doe@example.com", "07700 900123", "sk-ant-api03", "linkedin.com/in/jane-doe",
                   "CO4 3SQ", "873333"]:
        assert secret not in body
    assert "[REDACTED EMAIL]" in body and "[REDACTED SECRET]" in body


def test_previews_never_contain_organisation_contact_emails(tmp_path, assessments):
    results = notify_all(list(assessments.values()), PreviewProvider(tmp_path / "emails"))
    content = "".join((tmp_path / "emails" / f).read_text(errors="ignore") for f in
                      [p.name for p in (tmp_path / "emails").iterdir()])
    for address in ["ops.lead@example.org", "office@example.com", "clerk@example.org", "admin@example.com"]:
        assert address not in content
    assert all(r.status == DeliveryStatus.PREVIEW_SAVED and not r.was_sent for r in results)


def test_logs_contain_no_personal_data(tmp_path, assessments, caplog):
    with caplog.at_level(logging.INFO, logger="knowready.notification"):
        notify_all(list(assessments.values()), PreviewProvider(tmp_path / "e"))
    assert "@" not in caplog.text and "Kestrel" not in caplog.text and "SYN-008" in caplog.text


def test_default_recipient_is_placeholder(monkeypatch, assessments):
    monkeypatch.delenv("KNOWREADY_PROJECT_LEAD_EMAIL", raising=False)
    assert build_email(assessments["SYN-001"]).to == [PLACEHOLDER_RECIPIENT]
    monkeypatch.setenv("KNOWREADY_PROJECT_LEAD_EMAIL", "lead@example.org")
    assert build_email(assessments["SYN-001"]).to == ["lead@example.org"]


# ---- preview provider -------------------------------------------------------------- #
def test_preview_writes_markdown_and_unsent_eml(tmp_path, assessments):
    import email as email_lib
    r = PreviewProvider(tmp_path).deliver(build_email(assessments["SYN-005"]))
    assert r.status == DeliveryStatus.PREVIEW_SAVED and "Not sent" in r.detail
    md, eml = (tmp_path / "SYN-005.md"), (tmp_path / "SYN-005.eml")
    assert md.read_text().startswith("**PREVIEW ONLY - NOT SENT**")
    msg = email_lib.message_from_bytes(eml.read_bytes())
    assert msg["X-Unsent"] == "1"
    assert {p.get_content_type() for p in msg.walk()} >= {"text/plain", "text/html"}


def test_assessments_json_round_trip(tmp_path, synthetic_workbook):
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "r", provider=MockProvider())
    loaded = load_assessments(out.paths["assessment_json"])
    assert [a.response_id for a in loaded] == [a.response_id for a in out.assessments]


# ---- Microsoft Graph provider (network mocked) ------------------------------------- #
@pytest.fixture
def draft(assessments):
    return build_email(assessments["SYN-008"])


def test_graph_without_token_fails_safely(monkeypatch, draft):
    monkeypatch.delenv("KNOWREADY_GRAPH_ACCESS_TOKEN", raising=False)
    r = GraphProvider().deliver(draft)
    assert r.status == DeliveryStatus.FAILED and "token" in r.detail.lower()


@pytest.mark.parametrize("enabled, approved", [("false", False), ("false", True), ("true", False)])
def test_sending_blocked_without_config_and_approval(monkeypatch, draft, enabled, approved):
    monkeypatch.setenv("KNOWREADY_EMAIL_SEND_ENABLED", enabled)
    provider = GraphProvider(send=True, approved=approved, token="fake-token")
    provider._request = lambda *a, **k: pytest.fail("must not contact Graph when sending is not approved")
    r = provider.deliver(draft)
    assert r.status == DeliveryStatus.BLOCKED and not r.was_sent


def test_sending_only_when_enabled_and_approved(monkeypatch, draft):
    monkeypatch.setenv("KNOWREADY_EMAIL_SEND_ENABLED", "true")
    calls = []
    provider = GraphProvider(send=True, approved=True, token="fake-token")
    provider._request = lambda method, path, body: calls.append(path) or {}
    assert provider.deliver(draft).status == DeliveryStatus.SENT and calls == ["/me/sendMail"]


def test_graph_draft_mode_creates_draft_not_send(draft):
    calls = []
    provider = GraphProvider(send=False, token="fake-token")
    provider._request = lambda method, path, body: calls.append((path, body)) or {"id": "x"}
    r = provider.deliver(draft)
    assert r.status == DeliveryStatus.DRAFT_CREATED and not r.was_sent and calls[0][0] == "/me/messages"
    assert calls[0][1]["body"]["contentType"] == "HTML"


@pytest.mark.parametrize("code", [401, 403])
def test_graph_auth_errors_handled(monkeypatch, draft, code):
    def boom(*a, **k):
        raise urllib.error.HTTPError("https://graph.microsoft.com", code, "denied", {}, io.BytesIO(b""))
    monkeypatch.setattr("urllib.request.urlopen", boom)
    r = GraphProvider(token="fake-token").deliver(draft)
    assert r.status == DeliveryStatus.FAILED and f"HTTP {code}" in r.detail and "fake-token" not in r.detail


@pytest.mark.parametrize("exc", [urllib.error.HTTPError("u", 500, "err", {}, io.BytesIO(b"")),
                                 urllib.error.URLError("network down"), TimeoutError("timed out")])
def test_graph_delivery_failures_handled(monkeypatch, draft, exc):
    def boom(*a, **k):
        raise exc
    monkeypatch.setattr("urllib.request.urlopen", boom)
    r = GraphProvider(token="fake-token").deliver(draft)
    assert r.status == DeliveryStatus.FAILED and not r.was_sent


def test_unknown_mode_rejected(tmp_path):
    with pytest.raises(ValueError):
        get_email_provider("smtp", tmp_path)


# ---- CLI ----------------------------------------------------------------------------- #
def test_cli_preview_reports_zero_sent(tmp_path, synthetic_workbook, capsys, monkeypatch):
    import notify
    monkeypatch.setattr(notify, "load_dotenv", lambda *a, **k: None)
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "r", provider=MockProvider())
    code = notify.main(["--assessments", str(out.paths["assessment_json"]), "--out", str(tmp_path / "emails")])
    printed = capsys.readouterr().out
    assert code == 0 and "Emails actually sent: 0" in printed and "NOT sent" in printed
    assert len(list((tmp_path / "emails").glob("*.eml"))) == len(out.assessments)


def test_cli_missing_assessments_file(tmp_path, capsys, monkeypatch):
    import notify
    monkeypatch.setattr(notify, "load_dotenv", lambda *a, **k: None)
    assert notify.main(["--assessments", str(tmp_path / "nope.json")]) == 2
    assert "Run assess.py first" in capsys.readouterr().err
