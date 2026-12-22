"""Shared pytest fixtures. All data here is synthetic."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook
from openpyxl.worksheet.table import Table

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

from knowready.config import load_column_config, load_rules  # noqa: E402

HEADERS = ["Response ID", "Submitted at", "Organisation name", "Contact email", "Organisation size",
           "Process to improve", "Processes documented", "Documentation location", "Data quality",
           "Knowledge management system", "AI tools", "Data governance policy", "Timeline", "Status"]


def make_workbook(path: Path, rows: list[list], headers: list[str] | None = None,
                  table_name: str = "Responses", formats: dict[str, str] | None = None) -> Path:
    """Write a workbook shaped like the Power Automate export."""
    headers = headers or HEADERS
    wb = Workbook()
    ws = wb.active
    ws.title = "Responses"
    ws.append(headers)
    for r in rows:
        ws.append(r)
    for coord, fmt in (formats or {}).items():
        ws[coord].number_format = fmt
    last_col = chr(64 + len(headers))
    ws.add_table(Table(displayName=table_name, ref=f"A1:{last_col}{max(ws.max_row, 2)}"))
    wb.save(path)
    return path


def good_row(response_id="T-1", **overrides) -> list:
    values = {
        "Response ID": response_id,
        "Submitted at": dt.datetime(2027, 1, 12, 10, 0),
        "Organisation name": "Test Org (SYNTHETIC)",
        "Contact email": "someone@example.org",
        "Organisation size": "10-49",
        "Process to improve": "Purchase orders are approved by email chains, so approvals take a week and get lost.",
        "Processes documented": "Partly",
        "Documentation location": "SharePoint",
        "Data quality": 3,
        "Knowledge management system": "Yes",
        "AI tools": "None",
        "Data governance policy": "Yes",
        "Timeline": "Within 3 months",
        "Status": "New",
    }
    values.update(overrides)
    return [values[h] for h in HEADERS]


@pytest.fixture
def rules():
    return load_rules()


@pytest.fixture
def columns():
    return load_column_config()


@pytest.fixture
def synthetic_workbook(tmp_path):
    from make_synthetic_data import build
    return build(tmp_path / "synthetic_responses.xlsx")
