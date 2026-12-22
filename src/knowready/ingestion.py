"""Excel ingestion: read the Power Automate `Responses` table into clean records.

Design notes
------------
* The workbook is opened read-only in the sense that it is never saved: this
  module only reads it, so the original export is never overwritten.
* Excel silently turns some answer options into dates. "10-49" (Organisation
  size) becomes 1 October 1949 and displays as "Oct-49"; "1-9" can become
  9 January or 1 September depending on locale. `repair_excel_date` rebuilds
  the original text and only accepts the result when it matches a known
  answer option, so a genuine date is never mistaken for a category.
* Every cell value is normalised by column type (id / datetime / text /
  integer). Problems are recorded as `IngestionIssue`s rather than raising,
  so one bad row does not stop the whole batch. Only structural problems
  (missing table or required columns) raise `SchemaError`.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils import range_boundaries

from .config import ColumnConfig, load_column_config
from .models import IngestionIssue, IngestionResult, IssueLevel, Submission

EXCEL_EPOCH = dt.datetime(1899, 12, 30)


class SchemaError(ValueError):
    """The workbook does not have the expected table or columns."""


# --------------------------------------------------------------------------- #
# Cell normalisation helpers
# --------------------------------------------------------------------------- #
def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _clean_text(value: Any) -> str | None:
    if _is_blank(value):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())  # trim and collapse internal whitespace


def _serial_to_datetime(serial: float) -> dt.datetime:
    return EXCEL_EPOCH + dt.timedelta(days=float(serial))


def repair_excel_date(value: Any, number_format: str | None, known_values: Iterable[str]) -> str | None:
    """Rebuild a category label that Excel converted into a date.

    Returns the original label (e.g. "10-49") if one of the plausible
    reconstructions is a known answer option, otherwise None.
    """
    known = set(known_values)
    if not known:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Serial number without date formatting (e.g. 18172 == 1 Oct 1949).
        if not 1 <= value <= 2958465:  # Excel's valid date range
            return None
        value = _serial_to_datetime(value)
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        value = dt.datetime(value.year, value.month, value.day)
    if not isinstance(value, dt.datetime):
        return None
    candidates = [
        f"{value.month}-{value.year % 100}",  # month-year, e.g. 10-49 -> Oct 1949
        f"{value.month}-{value.day}",          # month-day (US locale), e.g. 1-9 -> 9 Jan
        f"{value.day}-{value.month}",          # day-month (UK locale), e.g. 1-9 -> 1 Sep
    ]
    matches = [c for c in candidates if c in known]
    return matches[0] if matches else None


def _to_response_id(value: Any) -> str | None:
    if _is_blank(value):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _to_datetime(value: Any) -> dt.datetime | None:
    if _is_blank(value):
        return None
    if isinstance(value, dt.datetime):
        return value
    if isinstance(value, dt.date):
        return dt.datetime(value.year, value.month, value.day)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _serial_to_datetime(value)
    parsed = pd.to_datetime(str(value), errors="coerce", utc=False)
    if pd.isna(parsed):
        raise ValueError(f"not a recognisable date/time: {value!r}")
    return parsed.to_pydatetime().replace(tzinfo=None) if parsed.tzinfo else parsed.to_pydatetime()


def _to_int(value: Any) -> int | None:
    if _is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"boolean is not a valid number: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise ValueError(f"expected a whole number, got {value!r}")
    text = str(value).strip()
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"expected a whole number, got {value!r}") from exc
    if not number.is_integer():
        raise ValueError(f"expected a whole number, got {value!r}")
    return int(number)


# --------------------------------------------------------------------------- #
# Workbook reading
# --------------------------------------------------------------------------- #
def _find_table(wb, table_name: str):
    for ws in wb.worksheets:
        if table_name in ws.tables:
            return ws, ws.tables[table_name]
    available = [name for ws in wb.worksheets for name in ws.tables.keys()]
    raise SchemaError(
        f"Excel table '{table_name}' not found. Tables in workbook: {available or 'none'}"
    )


def read_table_cells(path: str | Path, table_name: str) -> tuple[list[str], list[tuple[int, list[Any], list[str]]]]:
    """Return (headers, rows) where each row is (excel_row_number, values, number_formats)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Workbook not found: {path}")
    # data_only=True returns cached values instead of formulas; the workbook is never saved.
    wb = load_workbook(path, data_only=True)
    try:
        ws, table = _find_table(wb, table_name)
        min_col, min_row, max_col, max_row = range_boundaries(table.ref)
        headers = [
            _clean_text(ws.cell(row=min_row, column=c).value) or "" for c in range(min_col, max_col + 1)
        ]
        rows = []
        for r in range(min_row + 1, max_row + 1):
            cells = [ws.cell(row=r, column=c) for c in range(min_col, max_col + 1)]
            rows.append((r, [c.value for c in cells], [c.number_format for c in cells]))
        return headers, rows
    finally:
        wb.close()


def ingest_workbook(
    path: str | Path,
    column_config: ColumnConfig | None = None,
    known_categories: Mapping[str, Iterable[str]] | None = None,
) -> IngestionResult:
    """Read and clean the Responses table.

    Parameters
    ----------
    path:
        Excel workbook exported from OneDrive. It is only read, never written.
    column_config:
        Column mapping; defaults to config/columns.yaml.
    known_categories:
        Allowed answer options per field (from the validation rules). Used
        only to repair values Excel turned into dates.
    """
    column_config = column_config or load_column_config()
    known_categories = {k: list(v) for k, v in (known_categories or {}).items()}
    headers, raw_rows = read_table_cells(path, column_config.table_name)

    # ---- schema check ----------------------------------------------------- #
    issues: list[IngestionIssue] = []
    missing = [h for h in column_config.excel_headers if h not in headers]
    if missing:
        raise SchemaError(f"Required column(s) missing from table '{column_config.table_name}': {missing}")
    duplicates_in_header = [h for h, n in Counter(headers).items() if n > 1 and h]
    if duplicates_in_header:
        raise SchemaError(f"Duplicate column heading(s): {duplicates_in_header}")
    for extra in [h for h in headers if h not in column_config.excel_headers]:
        issues.append(IngestionIssue(level=IssueLevel.WARNING, code="extra_column",
                                     message=f"Unexpected column '{extra}' ignored."))

    specs = column_config.by_excel()
    index = {h: i for i, h in enumerate(headers)}

    submissions: list[Submission] = []
    empty_rows = 0
    for row_number, values, formats in raw_rows:
        if all(_is_blank(v) for v in values):
            empty_rows += 1
            issues.append(IngestionIssue(row_number=row_number, level=IssueLevel.INFO,
                                         code="empty_row", message="Empty row skipped."))
            continue

        record: dict[str, Any] = {"row_number": row_number}
        notes: list[str] = []
        for header, spec in specs.items():
            raw = values[index[header]]
            fmt = formats[index[header]]
            try:
                if spec.type == "id":
                    record[spec.field] = _to_response_id(raw)
                elif spec.type == "datetime":
                    record[spec.field] = _to_datetime(raw)
                elif spec.type == "integer":
                    record[spec.field] = _to_int(raw)
                else:  # text
                    if isinstance(raw, (dt.date, dt.datetime)) or (
                        isinstance(raw, (int, float)) and spec.field in known_categories
                    ):
                        repaired = repair_excel_date(raw, fmt, known_categories.get(spec.field, []))
                        if repaired is not None:
                            record[spec.field] = repaired
                            shown = raw.date().isoformat() if isinstance(raw, dt.datetime) else raw
                            msg = (f"{spec.excel}: Excel had converted '{repaired}' into a date "
                                   f"({shown}); original text restored.")
                            notes.append(msg)
                            issues.append(IngestionIssue(row_number=row_number, field=spec.field,
                                                         level=IssueLevel.WARNING,
                                                         code="excel_date_repaired", message=msg))
                            continue
                        if isinstance(raw, (dt.date, dt.datetime)):
                            record[spec.field] = raw.isoformat()
                            msg = (f"{spec.excel}: text answer was stored as a date ({raw!r}) and "
                                   f"could not be matched to a known option.")
                            notes.append(msg)
                            issues.append(IngestionIssue(row_number=row_number, field=spec.field,
                                                         level=IssueLevel.WARNING,
                                                         code="unexpected_date_in_text", message=msg))
                            continue
                    record[spec.field] = _clean_text(raw)
            except ValueError as exc:
                record[spec.field] = None
                msg = f"{spec.excel}: invalid value ignored ({exc})."
                notes.append(msg)
                issues.append(IngestionIssue(row_number=row_number, field=spec.field,
                                             level=IssueLevel.WARNING, code="invalid_type", message=msg))

        if not record.get("response_id"):
            record["response_id"] = f"ROW-{row_number}"
            msg = "Response ID missing; temporary ID assigned from the Excel row number."
            notes.append(msg)
            issues.append(IngestionIssue(row_number=row_number, field="response_id",
                                         level=IssueLevel.WARNING, code="missing_response_id", message=msg))

        record["ingestion_notes"] = notes
        submissions.append(Submission(**record))

    # ---- duplicate Response IDs ------------------------------------------ #
    counts = Counter(s.response_id for s in submissions)
    for s in submissions:
        if counts[s.response_id] > 1:
            s.duplicate_response_id = True
            issues.append(IngestionIssue(row_number=s.row_number, response_id=s.response_id,
                                         field="response_id", level=IssueLevel.ERROR,
                                         code="duplicate_response_id",
                                         message=f"Response ID {s.response_id} appears {counts[s.response_id]} times."))

    for issue in issues:
        if issue.response_id is None and issue.row_number is not None:
            match = next((s for s in submissions if s.row_number == issue.row_number), None)
            if match:
                issue.response_id = match.response_id

    return IngestionResult(
        source_file=str(Path(path).name),
        table_name=column_config.table_name,
        rows_in_table=len(raw_rows),
        empty_rows_skipped=empty_rows,
        submissions=submissions,
        issues=issues,
    )


def to_dataframe(result: IngestionResult) -> pd.DataFrame:
    """Clean, structured dataset. Text columns stay text (object/string dtype), so '10-49' is never a date."""
    rows = [s.model_dump() for s in result.submissions]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["ingestion_notes"] = df["ingestion_notes"].apply(lambda n: " | ".join(n))
    df["data_quality"] = df["data_quality"].astype("Int64")
    return df
