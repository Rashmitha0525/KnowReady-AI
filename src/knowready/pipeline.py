"""End-to-end Phase 1 pipeline: ingest -> validate -> report."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import load_column_config, load_rules
from .ingestion import ingest_workbook, to_dataframe
from .models import IngestionResult, ValidationResult
from .reporting import write_reports
from .validation import Validator, known_categories_from_rules


@dataclass
class PipelineOutput:
    ingestion: IngestionResult
    results: list[ValidationResult]
    report_paths: dict[str, Path]
    clean_csv: Path | None


def run_pipeline(input_path: str | Path, rules_path: str | Path | None = None,
                 reports_dir: str | Path = "reports", processed_dir: str | Path | None = "data/processed",
                 columns_path: str | Path | None = None) -> PipelineOutput:
    rules = load_rules(rules_path)
    columns = load_column_config(columns_path)
    ingestion = ingest_workbook(input_path, columns, known_categories_from_rules(rules))
    results = Validator(rules).validate_all(ingestion.submissions)
    report_paths = write_reports(ingestion, results, reports_dir, rules)

    clean_csv = None
    if processed_dir is not None:
        processed_dir = Path(processed_dir)
        processed_dir.mkdir(parents=True, exist_ok=True)
        clean_csv = processed_dir / "clean_responses.csv"
        to_dataframe(ingestion).to_csv(clean_csv, index=False)
    return PipelineOutput(ingestion, results, report_paths, clean_csv)
