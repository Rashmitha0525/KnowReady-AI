"""KnowReady AI - assessment summary emails for the Project Lead.

Reuses the assessments written by assess.py. Nothing is sent by default.

Examples
--------
    python assess.py --input data/synthetic/synthetic_responses.xlsx --provider mock
    python notify.py                          # preview: writes reports/emails/*.md and *.eml (NOT sent)
    python notify.py --mode graph-draft       # Outlook draft via Microsoft Graph (NOT sent)
    python notify.py --mode graph-send --approve-send   # also needs KNOWREADY_EMAIL_SEND_ENABLED=true
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

from knowready.config import env_path  # noqa: E402
from knowready.notification import (DeliveryStatus, get_email_provider, load_assessments,  # noqa: E402
                                    notify_all)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    reports = env_path("KNOWREADY_REPORTS_DIR", "reports")
    p = argparse.ArgumentParser(description="Generate (and optionally deliver) assessment summary emails.")
    p.add_argument("--assessments", type=Path, default=reports / "assessments.json")
    p.add_argument("--mode", choices=["preview", "graph-draft", "graph-send"], default="preview")
    p.add_argument("--out", type=Path, default=reports / "emails", help="Folder for preview files")
    p.add_argument("--to", default=None, help="Recipient (default: KNOWREADY_PROJECT_LEAD_EMAIL or a placeholder)")
    p.add_argument("--approve-send", action="store_true", help="Explicit approval required for graph-send")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if not args.assessments.exists():
        print(f"ERROR: {args.assessments} not found. Run assess.py first.", file=sys.stderr)
        return 2
    provider = get_email_provider(args.mode, args.out, args.approve_send)
    results = notify_all(load_assessments(args.assessments), provider, args.to)

    labels = {DeliveryStatus.PREVIEW_SAVED: "preview saved (NOT sent)", DeliveryStatus.DRAFT_CREATED:
              "Outlook draft created (NOT sent)", DeliveryStatus.SENT: "SENT", DeliveryStatus.BLOCKED:
              "blocked (not sent)", DeliveryStatus.FAILED: "FAILED (not sent)"}
    print(f"Email mode: {args.mode}")
    for r in results:
        print(f"  {r.response_id:<10} {labels[r.status]:<34} {r.detail}")
    print("Totals:", dict(Counter(labels[r.status] for r in results)))
    if args.mode == "preview":
        print(f"Previews: {args.out}  (open the .eml files in Outlook as unsent drafts)")
    sent = sum(r.was_sent for r in results)
    print(f"Emails actually sent: {sent}")
    return 0 if all(r.status != DeliveryStatus.FAILED for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
