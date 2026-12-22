"""Tests for the Excel ingestion module."""

from __future__ import annotations

import datetime as dt
import hashlib

import pandas as pd
import pytest

from conftest import HEADERS, good_row, make_workbook
from knowready.ingestion import SchemaError, ingest_workbook, repair_excel_date, to_dataframe
from knowready.validation import known_categories_from_rules

SIZES = ["1-9", "10-49", "50-249", "250+"]


def _ingest(path, rules, columns):
    return ingest_workbook(path, columns, known_categories_from_rules(rules))


def test_reads_responses_table_and_skips_empty_rows(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [[None] * 14, good_row("A"), [None] * 14, good_row("B")])
    result = _ingest(path, rules, columns)
    assert result.rows_in_table == 4
    assert result.empty_rows_skipped == 2
    assert [s.response_id for s in result.submissions] == ["A", "B"]


def test_live_workbook_replica_oct49_is_repaired(tmp_path, rules, columns):
    """Mirror of the real OneDrive test row: Excel stored '10-49' as serial 18172 formatted mmm-yy."""
    row = good_row(1, **{"Organisation size": 18172, "Data quality": 2,
                         "Submitted at": 46378.874814814815})
    path = make_workbook(tmp_path / "live.xlsx", [[None] * 14, row],
                         formats={"E3": "mmm-yy", "B3": "m/d/yyyy h:mm"})
    sub = _ingest(path, rules, columns).submissions[0]
    assert sub.organisation_size == "10-49"
    assert sub.response_id == "1"
    assert sub.submitted_at == dt.datetime(2026, 12, 22, 20, 59, 44)
    assert any("Excel had converted '10-49'" in n for n in sub.ingestion_notes)


@pytest.mark.parametrize("stored, fmt, expected", [
    (dt.datetime(1949, 10, 1), "mmm-yy", "10-49"),   # '10-49' -> October 1949
    (18172, "mmm-yy", "10-49"),                       # same value as a raw serial
    (dt.datetime(2027, 1, 9), "d-mmm", "1-9"),        # '1-9' in a US-locale workbook
    (dt.datetime(2027, 9, 1), "d-mmm", "1-9"),        # '1-9' in a UK-locale workbook
])
def test_repair_excel_date_known_categories(stored, fmt, expected):
    assert repair_excel_date(stored, fmt, SIZES) == expected


def test_repair_excel_date_rejects_unknown_dates():
    assert repair_excel_date(dt.datetime(2020, 3, 15), "d-mmm", SIZES) is None


def test_text_values_stay_text_in_dataframe(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [good_row("A", **{"Organisation size": "10-49"}),
                                                good_row("B", **{"Organisation size": "1-9"})])
    df = to_dataframe(_ingest(path, rules, columns))
    assert df["organisation_size"].tolist() == ["10-49", "1-9"]
    # object (pandas 2) or the dedicated string dtype (pandas 3) - both mean text, never dates.
    assert pd.api.types.is_string_dtype(df["organisation_size"]) or df["organisation_size"].dtype == object
    assert not pd.api.types.is_datetime64_any_dtype(df["organisation_size"])


def test_missing_values_become_none(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [good_row("A", **{"Contact email": "   ", "AI tools": None})])
    sub = _ingest(path, rules, columns).submissions[0]
    assert sub.contact_email is None
    assert sub.ai_tools is None


def test_missing_required_column_raises(tmp_path, rules, columns):
    headers = [h for h in HEADERS if h != "Contact email"]
    path = make_workbook(tmp_path / "wb.xlsx", [["x"] * 13], headers=headers)
    with pytest.raises(SchemaError, match="Contact email"):
        _ingest(path, rules, columns)


def test_missing_table_raises(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [good_row()], table_name="SomethingElse")
    with pytest.raises(SchemaError, match="Responses"):
        _ingest(path, rules, columns)


def test_duplicate_response_ids_are_flagged(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [good_row("DUP"), good_row("DUP"), good_row("UNIQUE")])
    result = _ingest(path, rules, columns)
    flags = {s.row_number: s.duplicate_response_id for s in result.submissions}
    assert flags == {2: True, 3: True, 4: False}
    assert sum(i.code == "duplicate_response_id" for i in result.issues) == 2


def test_incorrect_data_types_are_recorded_not_fatal(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [good_row("A", **{"Data quality": "five",
                                                                 "Submitted at": "not a date"})])
    result = _ingest(path, rules, columns)
    sub = result.submissions[0]
    assert sub.data_quality is None and sub.submitted_at is None
    assert {i.field for i in result.issues if i.code == "invalid_type"} == {"data_quality", "submitted_at"}


def test_numeric_strings_and_float_ids_are_normalised(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [good_row(7.0, **{"Data quality": "4"})])
    sub = _ingest(path, rules, columns).submissions[0]
    assert sub.response_id == "7"
    assert sub.data_quality == 4


def test_missing_response_id_gets_row_based_id(tmp_path, rules, columns):
    path = make_workbook(tmp_path / "wb.xlsx", [good_row(None)])
    assert _ingest(path, rules, columns).submissions[0].response_id == "ROW-2"


def test_original_workbook_is_not_modified(tmp_path, rules, columns, synthetic_workbook):
    before = hashlib.sha256(synthetic_workbook.read_bytes()).hexdigest()
    _ingest(synthetic_workbook, rules, columns)
    assert hashlib.sha256(synthetic_workbook.read_bytes()).hexdigest() == before
