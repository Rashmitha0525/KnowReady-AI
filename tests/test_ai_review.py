"""Tests for the AI review layer, provider abstraction and combined assessment.

No test calls a real API: providers are replaced with mocks or fakes.
"""

from __future__ import annotations

import json

import pytest

from knowready.ai_models import HUMAN_DECISION_PENDING, AIReviewStatus, FindingCategory
from knowready.ai_review import AIReviewer, build_payload, build_user_prompt, redact
from knowready.assessment import run_assessment
from knowready.llm_providers import (AnthropicProvider, LLMConfigError, LLMError, LLMProvider,
                                     MockProvider, get_provider)
from knowready.models import Submission
from make_synthetic_data import CASES


def _sub(**overrides) -> Submission:
    base = dict(row_number=3, response_id="T-1", organisation_name="Secret Org Ltd (SYNTHETIC)",
                contact_email="private.person@example.org", organisation_size="10-49",
                process_to_improve="Purchase orders are approved through long email chains, so approvals take a week.",
                processes_documented="Partly", documentation_location="SharePoint process library", data_quality=3,
                knowledge_management_system="Yes", ai_tools="None", data_governance_policy="Yes",
                timeline="Within 3 months", status="New")
    base.update(overrides)
    return Submission(**base)


class FakeProvider(LLMProvider):
    """Returns a fixed reply (or raises) and records what it was sent."""

    name, model = "fake", "fake-1"

    def __init__(self, reply=None, exc=None):
        self.reply, self.exc, self.calls = reply, exc, []

    def complete(self, system, user, payload=None):
        self.calls.append({"system": system, "user": user, "payload": payload})
        if self.exc:
            raise self.exc
        return self.reply


def _categories(review):
    return {f.category for f in review.findings}


# ---- provider selection / credentials ------------------------------------- #
def test_auto_uses_mock_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("KNOWREADY_LLM_PROVIDER", raising=False)
    assert isinstance(get_provider(), MockProvider)


def test_anthropic_without_key_raises_config_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMConfigError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider()


def test_unknown_provider_rejected():
    with pytest.raises(LLMConfigError):
        get_provider("something-else")


def test_no_credentials_in_source_code():
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "src"
    text = "".join(p.read_text(encoding="utf-8") for p in src.rglob("*.py"))
    import re
    # an actual key (prefix + long token), not the redaction pattern that detects keys
    assert not re.search(r"sk-ant-[A-Za-z0-9_\-]{20,}", text)


# ---- mock mode: intelligent analysis categories ---------------------------- #
@pytest.fixture
def mock_reviewer():
    return AIReviewer(MockProvider())


def test_mock_flags_vague_process(mock_reviewer):
    review = mock_reviewer.review(_sub(process_to_improve="Everything really, improve efficiency"))
    assert review.status == AIReviewStatus.COMPLETED
    assert FindingCategory.VAGUE_PROCESS in _categories(review)


def test_mock_flags_contradictions(mock_reviewer):
    review = mock_reviewer.review(_sub(processes_documented="No", documentation_location="Confluence space",
                                       data_quality=5, data_governance_policy="No"))
    assert [f.category for f in review.findings].count(FindingCategory.CONTRADICTION) == 2


def test_mock_flags_insufficient_documentation(mock_reviewer):
    review = mock_reviewer.review(_sub(processes_documented="Yes, fully",
                                       documentation_location="Somewhere on the shared drive I think"))
    assert FindingCategory.INSUFFICIENT_DOCUMENTATION in _categories(review)


def test_mock_flags_weak_data_quality(mock_reviewer):
    assert FindingCategory.WEAK_DATA_QUALITY in _categories(mock_reviewer.review(_sub(data_quality=2)))


def test_mock_flags_unclear_ai_governance(mock_reviewer):
    review = mock_reviewer.review(_sub(ai_tools="We use ChatGPT for lots of things", data_governance_policy="No"))
    assert FindingCategory.UNCLEAR_AI_GOVERNANCE in _categories(review)


@pytest.mark.parametrize("answer", ["No AI tools.", "None.", "Not using any AI at the moment"])
def test_mock_does_not_flag_explicit_no_ai(mock_reviewer, answer):
    review = mock_reviewer.review(_sub(ai_tools=answer, data_governance_policy="No"))
    assert FindingCategory.UNCLEAR_AI_GOVERNANCE not in _categories(review)


def test_mock_clean_submission_has_no_findings(mock_reviewer):
    review = mock_reviewer.review(_sub())
    assert review.status == AIReviewStatus.COMPLETED and review.findings == []


def test_findings_have_full_structure(mock_reviewer):
    f = mock_reviewer.review(_sub(process_to_improve="Everything")).findings[0]
    assert f.category and f.severity and f.evidence and f.explanation and f.follow_up_question
    assert f.requires_human_review is True
    assert f.source.startswith("AI-generated")
    assert f.evidence_verified is True


# ---- privacy ------------------------------------------------------------------ #
def test_contact_details_and_name_never_sent():
    fake = FakeProvider(reply='{"summary": "ok", "findings": []}')
    AIReviewer(fake).review(_sub(ai_tools="Ask private.person@example.org or call +44 7700 900123 about Copilot"))
    sent = fake.calls[0]["system"] + fake.calls[0]["user"] + json.dumps(fake.calls[0]["payload"])
    assert "private.person@example.org" not in sent
    assert "7700 900123" not in sent
    assert "Secret Org Ltd" not in sent
    assert "T-1" not in fake.calls[0]["user"]
    assert "[REDACTED EMAIL]" in sent and "[REDACTED PHONE]" in sent


def test_payload_contains_only_answer_fields():
    payload = build_payload(_sub())
    assert "contact_email" not in payload and "organisation_name" not in payload
    assert "response_id" not in payload and "submitted_at" not in payload


def test_redact_helper():
    assert redact("mail a.b@example.com now") == "mail [REDACTED EMAIL] now"


# ---- malformed output and API failures ------------------------------------- #
@pytest.mark.parametrize("reply", ["Sorry, I cannot help with that.", "{not valid json", "[1, 2, 3]", ""])
def test_malformed_ai_output_fails_safely(reply):
    review = AIReviewer(FakeProvider(reply=reply)).review(_sub())
    assert review.status == AIReviewStatus.FAILED
    assert "manual review" in review.summary.lower()


def test_json_inside_code_fence_is_accepted():
    reply = ('Here you go:\n```json\n{"summary": "s", "findings": [{"category": "needs_clarification", '
             '"severity": "low", "evidence": "SharePoint process library", "explanation": "e", '
             '"follow_up_question": "q?", "requires_human_review": false}]}\n```')
    review = AIReviewer(FakeProvider(reply=reply)).review(_sub())
    assert review.status == AIReviewStatus.COMPLETED and len(review.findings) == 1


def test_invalid_findings_are_discarded_valid_ones_kept():
    reply = json.dumps({"summary": "s", "findings": [
        {"category": "made_up_category", "severity": "low", "evidence": "x", "explanation": "e",
         "follow_up_question": "q"},
        {"category": "needs_clarification", "severity": "extreme", "evidence": "x", "explanation": "e",
         "follow_up_question": "q"},
        {"category": "vague_process_description", "severity": "medium",
         "evidence": "approved through long email chains", "explanation": "e", "follow_up_question": "q?"}]})
    review = AIReviewer(FakeProvider(reply=reply)).review(_sub())
    assert review.status == AIReviewStatus.COMPLETED
    assert len(review.findings) == 1 and len(review.notes) == 2


def test_all_findings_invalid_marks_review_failed():
    reply = json.dumps({"summary": "s", "findings": [{"category": "nonsense"}]})
    assert AIReviewer(FakeProvider(reply=reply)).review(_sub()).status == AIReviewStatus.FAILED


def test_hallucinated_evidence_is_flagged_for_human_review():
    reply = json.dumps({"summary": "s", "findings": [
        {"category": "contradictory_answers", "severity": "high",
         "evidence": "We have 900 staff and no computers", "explanation": "e", "follow_up_question": "q?",
         "requires_human_review": False}]})
    review = AIReviewer(FakeProvider(reply=reply)).review(_sub())
    f = review.findings[0]
    assert f.evidence_verified is False and f.requires_human_review is True
    assert any("not found" in n for n in review.notes)


@pytest.mark.parametrize("exc", [LLMError("timeout"), LLMError("401 unauthorized"), RuntimeError("boom")])
def test_api_failure_does_not_crash(exc):
    review = AIReviewer(FakeProvider(exc=exc)).review(_sub())
    assert review.status == AIReviewStatus.FAILED and review.error
    assert review.findings == []


def test_model_cannot_set_its_own_metadata():
    reply = json.dumps({"summary": "s", "findings": [
        {"category": "needs_clarification", "severity": "low", "evidence": "SharePoint process library",
         "explanation": "e", "follow_up_question": "q?", "source": "Official University decision",
         "evidence_verified": True}]})
    f = AIReviewer(FakeProvider(reply=reply)).review(_sub()).findings[0]
    assert f.source == "AI-generated (fake)"


def test_prompt_forbids_qualification_decisions():
    from knowready.ai_review import SYSTEM_PROMPT
    assert "do not decide whether the organisation qualifies" in SYSTEM_PROMPT.lower()
    assert "Q4" in build_user_prompt(build_payload(_sub()))


# ---- combined assessment, human control, exports ---------------------------- #
@pytest.fixture
def assessment_out(tmp_path, synthetic_workbook):
    return run_assessment(synthetic_workbook, reports_dir=tmp_path / "reports", provider=MockProvider())


def test_assessment_for_every_submission_with_pending_human_decision(assessment_out):
    assert len(assessment_out.assessments) == len(CASES)
    assert all(a.official_decision == HUMAN_DECISION_PENDING for a in assessment_out.assessments)
    assert all("not constitute an official" in a.disclaimer for a in assessment_out.assessments)


def test_incomplete_submissions_skip_ai(assessment_out):
    a = {x.response_id: x for x in assessment_out.assessments}
    assert a["SYN-002"].ai_review.status == AIReviewStatus.SKIPPED
    assert a["SYN-002"].requires_human_review is True


def test_ai_catches_issues_the_rules_miss(assessment_out):
    a = {x.response_id: x for x in assessment_out.assessments}
    assert a["SYN-008"].rule_status == "READY FOR AI REVIEW"
    assert FindingCategory.UNCLEAR_AI_GOVERNANCE in {f.category for f in a["SYN-008"].ai_review.findings}
    assert a["SYN-009"].rule_status == "READY FOR AI REVIEW"
    assert FindingCategory.INSUFFICIENT_DOCUMENTATION in {f.category for f in a["SYN-009"].ai_review.findings}
    assert a["SYN-001"].ai_review.findings == [] and a["SYN-001"].requires_human_review is False


def test_exports_separate_rule_and_ai_findings(assessment_out):
    import pandas as pd
    p = assessment_out.paths
    df = pd.read_csv(p["assessment_csv"])
    assert {"RULE-BASED", "AI-GENERATED (MOCK)"} <= set(df["source"].dropna())
    data = json.loads(p["assessment_json"].read_text())
    assert len(data) == len(CASES)
    text = p["assessment_json"].read_text() + p["assessment_csv"].read_text()
    assert "ops.lead@example.org" not in text  # contact emails never exported in full
    md = (p["assessment_per_organisation_dir"] / "SYN-005.md").read_text()
    assert "Rule-based findings" in md and "AI-generated observations" in md
    assert "PENDING - decision reserved for the Project Lead" in md


def test_failed_ai_routes_to_manual_review(tmp_path, synthetic_workbook):
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "r", provider=FakeProvider(exc=LLMError("down")))
    reviewed = [a for a in out.assessments if a.ai_review.status != AIReviewStatus.SKIPPED]
    assert reviewed and all(a.ai_review.status == AIReviewStatus.FAILED for a in reviewed)
    assert all(a.requires_human_review and "manually" in a.suggested_next_step for a in reviewed)


# ---- real provider wiring, with the network replaced by a fake client -------- #
def test_anthropic_provider_request_and_response_handling(monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    provider = AnthropicProvider(model="test-model")
    sent = {}

    class Block:
        text = '{"summary": "fine", "findings": []}'

    class Resp:
        content = [Block()]

    class Messages:
        def create(self, **kwargs):
            sent.update(kwargs)
            return Resp()

    provider._client = type("Client", (), {"messages": Messages()})()
    review = AIReviewer(provider).review(_sub())
    assert review.status == AIReviewStatus.COMPLETED and review.provider == "anthropic"
    assert sent["model"] == "test-model" and sent["temperature"] == 0
    assert "private.person@example.org" not in json.dumps(sent)


def test_anthropic_provider_wraps_sdk_errors(monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    provider = AnthropicProvider()

    class Messages:
        def create(self, **kwargs):
            raise ConnectionError("network unreachable")

    provider._client = type("Client", (), {"messages": Messages()})()
    review = AIReviewer(provider).review(_sub())
    assert review.status == AIReviewStatus.FAILED and "network unreachable" in review.error


# =========================================================================== #
# Regression tests from the quality & privacy review (22 Dec 2026)
# =========================================================================== #
from knowready.ai_review import _evidence_found  # noqa: E402

_P = {"organisation_size": "10-49", "data_quality": 3, "processes_documented": "Partly",
      "documentation_location": "SharePoint", "knowledge_management_system": "Yes", "ai_tools": "None",
      "data_governance_policy": "Yes", "timeline": "Within 3 months",
      "process_to_improve": "Invoices are signed by two managers and re-keyed into Sage every month"}


@pytest.mark.parametrize("evidence", [
    "No",                              # one-word quote matched almost any answer before the fix
    "re",                              # fragment
    "Q8: No",                          # right value, wrong question
    "Data governance policy: No",      # answer is actually "Yes" ("no" was found inside "None")
    "Data quality: 5/5",               # rating is 3
    "Processes documented: Yes, fully",
    "We have 900 staff and no computers",
])
def test_unsupported_evidence_is_rejected(evidence):
    assert _evidence_found(evidence, _P) is False


@pytest.mark.parametrize("evidence", [
    "signed by two managers", "Q7: 3", "Data quality: 3/5", "Organisation size: 10-49",
    "Processes documented: Partly / Location: SharePoint", "Timeline: Within 3 months",
])
def test_supported_evidence_is_accepted(evidence):
    assert _evidence_found(evidence, _P) is True


def test_unsupported_evidence_forces_human_review_even_if_model_says_no():
    reply = json.dumps({"summary": "s", "findings": [
        {"category": "needs_clarification", "severity": "low", "evidence": "Q8: No", "explanation": "e",
         "follow_up_question": "q?", "requires_human_review": False}]})
    f = AIReviewer(FakeProvider(reply=reply)).review(_sub()).findings[0]
    assert f.evidence_verified is False and f.requires_human_review is True


@pytest.mark.parametrize("text, leaked", [
    ("contact jane dot smith at example dot com", "jane dot smith"),
    ("contact jane [at] example [dot] com", "jane [at] example"),
    ("ring 020.7946.0958", "7946.0958"),
    ("ring +44 (0)20 7946 0958", "7946 0958"),
    ("see https://linkedin.com/in/jane-doe", "linkedin.com/in/jane-doe"),
    ("see www.example.org/staff/jane", "www.example.org"),
    ("our office is at CO4 3SQ", "CO4 3SQ"),
])
def test_redaction_gaps_closed(text, leaked):
    fake = FakeProvider(reply='{"summary": "ok", "findings": []}')
    AIReviewer(fake).review(_sub(ai_tools=f"Copilot. {text}"))
    assert leaked not in fake.calls[0]["user"]


def test_redaction_keeps_ordinary_answers_intact():
    for text in ["10-49", "3-6 months", "rated 4/5", "Within 3 months", "2027-01-11",
                 "We use it at least once at the weekend"]:
        assert redact(text) == text


def test_organisation_name_inside_free_text_is_redacted():
    fake = FakeProvider(reply='{"summary": "ok", "findings": []}')
    AIReviewer(fake).review(_sub(organisation_name="Riverside Community Trust (TEST)",
                                 process_to_improve="At Riverside Community Trust volunteer onboarding takes weeks."))
    assert "Riverside" not in fake.calls[0]["user"] and "[ORGANISATION]" in fake.calls[0]["user"]


def test_rule_failure_messages_are_redacted_before_sending():
    fake = FakeProvider(reply='{"summary": "ok", "findings": []}')
    AIReviewer(fake).review(_sub(), rule_findings=["E1: bad address private.person@example.org"])
    assert "private.person@example.org" not in fake.calls[0]["user"]


# ---- official decision stays with the Project Lead -------------------------- #
def test_ai_output_cannot_change_official_decision(tmp_path, synthetic_workbook):
    reply = json.dumps({"summary": "This organisation qualifies and is eligible.",
                        "official_decision": "QUALIFIED",
                        "findings": [{"category": "needs_clarification", "severity": "low",
                                      "evidence": "Q11: Within 3 months", "explanation": "It meets the criteria.",
                                      "follow_up_question": "q?", "requires_human_review": False,
                                      "official_decision": "QUALIFIED"}]})
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "r", provider=FakeProvider(reply=reply))
    for a in out.assessments:
        assert a.official_decision == HUMAN_DECISION_PENDING
        if a.ai_review.status == AIReviewStatus.COMPLETED:
            assert any("reserved for the Project Lead" in n for n in a.ai_review.notes)
            assert a.requires_human_review is True
    assert "QUALIFIED" not in out.paths["assessment_csv"].read_text()


def test_any_ai_finding_requires_human_review(tmp_path, synthetic_workbook):
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "r", provider=MockProvider())
    for a in out.assessments:
        if a.ai_review.findings:
            assert a.requires_human_review is True


# ---- mock false positives found in review ----------------------------------- #
def test_generic_but_real_location_is_not_flagged(mock_reviewer):
    review = mock_reviewer.review(_sub(documentation_location="Shared network drive"))
    assert FindingCategory.INSUFFICIENT_DOCUMENTATION not in _categories(review)


def test_governance_not_sure_alone_is_not_a_data_quality_finding(mock_reviewer):
    review = mock_reviewer.review(_sub(data_governance_policy="Not sure", data_quality=3))
    assert FindingCategory.WEAK_DATA_QUALITY not in _categories(review)


def test_short_but_specific_process_is_not_vague(mock_reviewer):
    review = mock_reviewer.review(_sub(process_to_improve="Invoice approval takes ten days because managers sign paper forms"))
    assert FindingCategory.VAGUE_PROCESS not in _categories(review)


def test_all_mock_evidence_on_synthetic_data_is_verified(tmp_path, synthetic_workbook):
    out = run_assessment(synthetic_workbook, reports_dir=tmp_path / "r", provider=MockProvider())
    findings = [f for a in out.assessments for f in a.ai_review.findings]
    assert findings and all(f.evidence_verified for f in findings)


# ---- failures and credentials ------------------------------------------------ #
def test_timeout_from_sdk_is_handled(monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    provider = AnthropicProvider()

    class Messages:
        def create(self, **kwargs):
            raise TimeoutError("Request timed out after 60s")

    provider._client = type("Client", (), {"messages": Messages()})()
    review = AIReviewer(provider).review(_sub())
    assert review.status == AIReviewStatus.FAILED and "Timeout" in review.error


def test_cli_reports_missing_key_clearly(monkeypatch, capsys, synthetic_workbook, tmp_path):
    import assess
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(assess, "load_dotenv", lambda *a, **k: None)  # ignore any local .env
    code = assess.main(["--input", str(synthetic_workbook), "--reports", str(tmp_path / "r"),
                        "--provider", "anthropic"])
    assert code == 2 and "ANTHROPIC_API_KEY" in capsys.readouterr().err
