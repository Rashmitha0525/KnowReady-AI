"""KnowReady AI - command-line entry point (Phase 1: ingestion + rule-based validation).

Examples
--------
    python main.py                                   # uses .env / defaults
    python main.py --input data/synthetic/synthetic_responses.xlsx
    python main.py --input data/raw/ReadinessResponses.xlsx --reports reports
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

from knowready.config import env_path  # noqa: E402
from knowready.ingestion import SchemaError  # noqa: E402
from knowready.pipeline import run_pipeline  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_dotenv(PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Validate KnowReady questionnaire submissions.")
    parser.add_argument("--input", type=Path, default=env_path("KNOWREADY_INPUT", "data/raw/ReadinessResponses.xlsx"),
                        help="Excel workbook exported from OneDrive (read only, never modified).")
    parser.add_argument("--rules", type=Path, default=env_path("KNOWREADY_RULES", "config/validation_rules.yaml"))
    parser.add_argument("--reports", type=Path, default=env_path("KNOWREADY_REPORTS_DIR", "reports"))
    parser.add_argument("--processed", type=Path, default=PROJECT_ROOT / "data" / "processed")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        out = run_pipeline(args.input, args.rules, args.reports, args.processed)
    except (FileNotFoundError, SchemaError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print("KnowReady AI - Phase 1 validation (ILLUSTRATIVE example rules, not official criteria)")
    print(f"Input: {args.input.name} | rows: {out.ingestion.rows_in_table} | "
          f"empty skipped: {out.ingestion.empty_rows_skipped} | submissions: {len(out.results)}")
    for r in out.results:
        print(f"  {r.response_id:<12} {str(r.organisation_name or '-')[:40]:<40} {r.status:<20} "
              f"failed checks: {', '.join(c.check_id for c in r.failed) or 'none'}")
    print("Status totals:", dict(Counter(r.status for r in out.results)))
    for kind, path in out.report_paths.items():
        print(f"Report ({kind}): {path}")
    if out.clean_csv:
        print(f"Clean dataset: {out.clean_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
