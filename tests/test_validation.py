"""Tests for the rule-based validation engine (illustrative rules)."""

from __future__ import annotations

import copy

import pytest

from conftest import good_row, make_workbook
from knowready.ingestion import ingest_workbook
from knowready.models import CheckOutcome, Submission
from knowready.pipeline import run_pipeline
from knowready.validation import Validator, known_categories_from_rules
from make_synthetic_data import CASES

READY, FOLLOW_UP, INCOMPLETE = "READY FOR AI REVIEW", "NEEDS FOLLOW-UP", "INCOMPLETE"


def _sub(**overrides) -> Submission:
    base = dict(row_number=3, response_id="T-1", organisation_name="Test Org (SYNTHETIC)",
                contact_email="someone@example.org", organisation_size="10-49",
                process_to_improve="Purchase orders are approved through long email chains, so approvals take a week.",
                processes_documented="Partly", documentation_location="SharePoint", data_quality=3,
                knowledge_management_system="Yes", ai_tools="None", data_governance_policy="Yes",
                timeline="Within 3 months", status="New")
    base.update(overrides)
    return Submission(**base)


def _failed_ids(result):
    return {c.check_id for c in result.failed}


# ---- the six required synthetic scenarios (+ Excel artefact) ------------ #
@pytest.fixture
def synthetic_results(synthetic_workbook, rules, columns):
    ingestion = ingest_workbook(synthetic_workbook, columns, known_categories_from_rules(rules))
    return {r.response_id: r for r in Validator(rules).validate_all(ingestion.submissions)}


@pytest.mark.parametrize("label, expected, values", CASES, ids=[c[0] for c in CASES])
def test_synthetic_cases_get_expected_status(synthetic_results, label, expected, values):
    assert synthetic_results[values[0]].status == expected


def test_case_specific_failures(synthetic_results):
    assert _failed_ids(synthetic_results["SYN-001"]) == set()
    assert {"M-contact_email", "M-data_quality", "M-timeline"} <= _failed_ids(synthetic_results["SYN-002"])
    assert _failed_ids(synthetic_results["SYN-003"]) == {"E1"}
    assert _failed_ids(synthetic_results["SYN-004"]) == {"P1"}
    assert _failed_ids(synthetic_results["SYN-005"]) == {"C2", "C3"}
    assert _failed_ids(synthetic_results["SYN-006"]) == {"V-organisation_size"}
    assert _failed_ids(synthetic_results["SYN-007"]) == set()
    assert _failed_ids(synthetic_results["SYN-008"]) == set()   # only the AI layer should flag these
    assert _failed_ids(synthetic_results["SYN-009"]) == set()


# ---- individual rules ------------------------------------------------------ #
def test_complete_submission_is_ready(rules):
    assert Validator(rules).validate(_sub()).status == READY


@pytest.mark.parametrize("email", ["no-at-sign.example.org", "a@b", "two@@example.org", "space in@example.org"])
def test_invalid_emails_need_follow_up(rules, email):
    result = Validator(rules).validate(_sub(contact_email=email))
    assert result.status == FOLLOW_UP and "E1" in _failed_ids(result)


def test_missing_mandatory_answer_is_incomplete_even_with_other_problems(rules):
    result = Validator(rules).validate(_sub(timeline=None, contact_email="bad-email"))
    assert result.status == INCOMPLETE  # INCOMPLETE outranks NEEDS FOLLOW-UP
    assert {"M-timeline", "E1"} <= _failed_ids(result)


@pytest.mark.parametrize("field, bad", [("organisation_size", "100-500"), ("timeline", "Next year"),
                                        ("processes_documented", "Maybe"),
                                        ("knowledge_management_system", "Sometimes")])
def test_invalid_category_values(rules, field, bad):
    result = Validator(rules).validate(_sub(**{field: bad}))
    assert result.status == FOLLOW_UP and f"V-{field}" in _failed_ids(result)


@pytest.mark.parametrize("rating, ok", [(1, True), (5, True), (0, False), (6, False), (-2, False)])
def test_data_quality_range(rules, rating, ok):
    result = Validator(rules).validate(_sub(data_quality=rating, data_governance_policy="Yes"))
    assert ("Q1" not in _failed_ids(result)) is ok


@pytest.mark.parametrize("text", ["Everything", "not sure", "improve efficiency", "Make things better generally"])
def test_vague_process_descriptions(rules, text):
    assert "P1" in _failed_ids(Validator(rules).validate(_sub(process_to_improve=text)))


def test_long_specific_description_with_trigger_word_passes(rules):
    text = ("Everything in our invoice approval process is manual: invoices are printed, signed by two managers, "
            "scanned and re-keyed into Sage, which takes about ten days per invoice.")
    assert "P1" not in _failed_ids(Validator(rules).validate(_sub(process_to_improve=text)))


def test_documented_but_no_location_is_inconsistent(rules):
    result = Validator(rules).validate(_sub(processes_documented="Yes, fully", documentation_location=None))
    assert "C1" in _failed_ids(result) and result.status == FOLLOW_UP


def test_not_documented_with_none_location_is_consistent(rules):
    result = Validator(rules).validate(_sub(processes_documented="No", documentation_location="None"))
    assert "C2" not in _failed_ids(result)


def test_duplicate_id_needs_follow_up(rules):
    result = Validator(rules).validate(_sub(duplicate_response_id=True))
    assert "D1" in _failed_ids(result) and result.status == FOLLOW_UP


def test_every_result_lists_passed_and_failed_checks(rules):
    result = Validator(rules).validate(_sub(contact_email="bad"))
    outcomes = {c.outcome for c in result.checks}
    assert CheckOutcome.PASS in outcomes and CheckOutcome.FAIL in outcomes
    assert result.rules_version == rules["rules_version"]


# ---- configuration ----------------------------------------------------------- #
def test_rules_are_labelled_illustrative(rules):
    assert "illustrative" in rules["disclaimer"].lower()
    assert "not official" in rules["disclaimer"].lower()


def test_rules_are_configurable_without_code_changes(rules):
    custom = copy.deepcopy(rules)
    custom["process_description"]["min_words"] = 50
    result = Validator(custom).validate(_sub())
    assert "P1" in _failed_ids(result)


# ---- end to end -------------------------------------------------------------- #
def test_pipeline_writes_reports(tmp_path, synthetic_workbook):
    out = run_pipeline(synthetic_workbook, reports_dir=tmp_path / "reports", processed_dir=tmp_path / "processed")
    md = out.report_paths["markdown"].read_text(encoding="utf-8")
    assert "Illustrative example rules" in md
    assert "o***@example.org" in md and "ops.lead@example.org" not in md  # emails masked
    assert "info.brightpath-at-example.com" not in md  # malformed emails masked too
    assert out.clean_csv.exists() and out.report_paths["csv"].exists() and out.report_paths["json"].exists()
    assert len(out.results) == len(CASES)
