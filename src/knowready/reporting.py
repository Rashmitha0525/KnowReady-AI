"""Validation reports (Markdown for people, CSV/JSON for machines).

Reports mask contact emails so they can be shared within the project team
without exposing personal contact details. The `reports/` folder is
git-ignored because reports still contain organisation names.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import pandas as pd

from .models import CheckOutcome, IngestionResult, ValidationResult


def mask_email(email: str | None) -> str:
    if not email:
        return ""
    if "@" not in email:  # still personal data even when malformed
        return f"{email[:1]}*** (invalid format)"
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


def results_dataframe(results: list[ValidationResult]) -> pd.DataFrame:
    rows = []
    for r in results:
        for c in r.checks:
            rows.append({
                "response_id": r.response_id,
                "row_number": r.row_number,
                "organisation_name": r.organisation_name,
                "status": r.status,
                "check_id": c.check_id,
                "check": c.name,
                "outcome": c.outcome.value,
                "severity_if_failed": c.severity,
                "message": c.message,
            })
    return pd.DataFrame(rows)


def write_reports(ingestion: IngestionResult, results: list[ValidationResult], out_dir: str | Path,
                  rules: dict, title: str = "KnowReady AI - Validation Report") -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    emails = {s.response_id: s.contact_email for s in ingestion.submissions}

    csv_path = out_dir / "validation_results.csv"
    results_dataframe(results).to_csv(csv_path, index=False)

    json_path = out_dir / "validation_results.json"
    json_path.write_text(json.dumps([r.model_dump(mode="json") for r in results], indent=2), encoding="utf-8")

    status_counts = Counter(r.status for r in results)
    lines = [
        f"# {title}",
        "",
        f"> **{rules.get('disclaimer', '').strip()}**",
        "",
        f"- Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- Source: `{ingestion.source_file}` (table `{ingestion.table_name}`)",
        f"- Rules version: `{rules.get('rules_version', 'n/a')}`",
        f"- Rows in table: {ingestion.rows_in_table} | empty rows skipped: {ingestion.empty_rows_skipped} "
        f"| submissions checked: {len(results)}",
        "",
        "## Summary",
        "",
        "| Status | Submissions |",
        "|---|---|",
    ]
    for status in rules["statuses"].values():
        lines.append(f"| {status} | {status_counts.get(status, 0)} |")
    lines += ["", "| Response ID | Organisation | Contact | Status | Checks passed | Checks failed |",
              "|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.response_id} | {r.organisation_name or '-'} | {mask_email(emails.get(r.response_id))} "
                     f"| **{r.status}** | {len(r.passed)} | {len(r.failed)} |")

    if ingestion.issues:
        lines += ["", "## Data ingestion notes", "", "| Row | Response ID | Level | Issue |", "|---|---|---|---|"]
        for i in ingestion.issues:
            lines.append(f"| {i.row_number or '-'} | {i.response_id or '-'} | {i.level.value} | {i.message} |")

    lines += ["", "## Check details per submission", ""]
    symbol = {CheckOutcome.PASS: "PASS", CheckOutcome.FAIL: "FAIL", CheckOutcome.SKIPPED: "skipped"}
    for r in results:
        lines += [f"### {r.response_id} - {r.organisation_name or '(no name)'} -> {r.status}", "",
                  "| Check | Result | Detail |", "|---|---|---|"]
        for c in r.checks:
            lines.append(f"| {c.check_id} {c.name} | {symbol[c.outcome]} | {c.message} |")
        lines.append("")

    md_path = out_dir / "validation_report.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return {"markdown": md_path, "csv": csv_path, "json": json_path}
