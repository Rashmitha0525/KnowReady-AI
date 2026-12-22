"""KnowReady AI - full assessment: rule-based validation + AI review (advisory).

Examples
--------
    python assess.py --input data/synthetic/synthetic_responses.xlsx            # auto: mock if no API key
    python assess.py --input data/synthetic/synthetic_responses.xlsx --provider mock
    python assess.py --provider anthropic        # needs ANTHROPIC_API_KEY in .env

Outputs (git-ignored): reports/assessments.json, reports/assessment_findings.csv,
reports/assessments/<response_id>.md, plus the Phase 1 validation reports.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

from knowready.assessment import run_assessment  # noqa: E402
from knowready.config import env_path  # noqa: E402
from knowready.ingestion import SchemaError  # noqa: E402
from knowready.llm_providers import LLMConfigError, get_provider  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    p = argparse.ArgumentParser(description="Rule-based + AI-assisted assessment (advisory only).")
    p.add_argument("--input", type=Path, default=env_path("KNOWREADY_INPUT", "data/raw/ReadinessResponses.xlsx"))
    p.add_argument("--rules", type=Path, default=env_path("KNOWREADY_RULES", "config/validation_rules.yaml"))
    p.add_argument("--reports", type=Path, default=env_path("KNOWREADY_REPORTS_DIR", "reports"))
    p.add_argument("--provider", choices=["auto", "mock", "anthropic"], default=None,
                   help="LLM provider (default: KNOWREADY_LLM_PROVIDER or auto)")
    args = p.parse_args(argv)

    try:
        provider = get_provider(args.provider)
        out = run_assessment(args.input, args.rules, args.reports, provider)
    except (FileNotFoundError, SchemaError, LLMConfigError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print("KnowReady AI - assessment (illustrative rules + AI observations; advisory only, "
          "official decisions remain with the Project Lead)")
    print(f"AI provider: {provider.name} / {provider.model}"
          + ("   [MOCK MODE - no API key used, heuristic observations]" if provider.name == "mock" else ""))
    for a in out.assessments:
        r = a.ai_review
        print(f"  {a.response_id:<9} {str(a.organisation_name or '-')[:34]:<34} rules: {a.rule_status:<20} "
              f"AI: {r.status.value:<9} AI findings: {len(r.findings)}  human review: "
              f"{'yes' if a.requires_human_review else 'no'}")
    print("Rule status totals:", dict(Counter(a.rule_status for a in out.assessments)))
    print("AI review totals:  ", dict(Counter(a.ai_review.status.value for a in out.assessments)))
    for k, v in out.paths.items():
        print(f"Output ({k}): {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
