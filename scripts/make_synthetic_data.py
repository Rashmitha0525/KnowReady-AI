"""Generate data/synthetic/synthetic_responses.xlsx.

All organisations, people and email addresses are fictional (emails use the
reserved example.org / example.com domains). The workbook has the same
structure as the real Power Automate export: sheet 'Responses', Excel table
'Responses', 14 columns, plus an empty first data row - so the ingestion code
is tested against realistic input.

Run:  python scripts/make_synthetic_data.py
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from openpyxl import Workbook
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "synthetic" / "synthetic_responses.xlsx"

HEADERS = ["Response ID", "Submitted at", "Organisation name", "Contact email", "Organisation size",
           "Process to improve", "Processes documented", "Documentation location", "Data quality",
           "Knowledge management system", "AI tools", "Data governance policy", "Timeline", "Status"]

T0 = dt.datetime(2027, 1, 11, 9, 30)

# (case label, expected status, row values). Expected statuses are what the
# illustrative rules SHOULD produce; tests compare against them.
CASES = [
    ("1 Complete response", "READY FOR AI REVIEW",
     ["SYN-001", T0, "Harbour Lane Housing Association (SYNTHETIC)", "ops.lead@example.org", "50-249",
      "Tenant repair requests: tickets arrive by phone, email and paper, are re-typed into a spreadsheet and often duplicated, so repairs are delayed.",
      "Partly", "SharePoint site with process maps for about half of our services", 3, "Yes",
      "Microsoft Copilot pilot in the finance team for summarising reports.", "Yes", "Within 3 months", "New"]),
    ("2 Missing mandatory answers", "INCOMPLETE",
     ["SYN-002", T0 + dt.timedelta(hours=1), "Greenfield Food Bank (SYNTHETIC)", None, "10-49",
      "Volunteer shift scheduling is done by phone and a whiteboard, which causes gaps and double bookings every week.",
      "No", None, None, "No", None, "Not sure", None, "New"]),
    ("3 Invalid email", "NEEDS FOLLOW-UP",
     ["SYN-003", T0 + dt.timedelta(hours=2), "Brightpath Training Ltd (SYNTHETIC)", "info.brightpath-at-example.com", "1-9",
      "Client onboarding: course bookings, invoices and certificates are tracked in three separate spreadsheets that rarely match.",
      "Yes, fully", "Google Drive folder of standard operating procedures", 4, "Yes",
      "None at the moment.", "Yes", "3-6 months", "New"]),
    ("4 Vague process description", "NEEDS FOLLOW-UP",
     ["SYN-004", T0 + dt.timedelta(hours=3), "Northgate Logistics (SYNTHETIC)", "j.smith@example.com", "250+",
      "Everything really, improve efficiency", "Partly", "Shared network drive", 3, "Not sure",
      "Some staff use ChatGPT.", "Not sure", "Within 3 months", "New"]),
    ("5 Contradictory answers", "NEEDS FOLLOW-UP",
     ["SYN-005", T0 + dt.timedelta(hours=4), "Riverbend Dental Group (SYNTHETIC)", "practice.manager@example.org", "10-49",
      "Patient recall letters are written manually from the appointment system each month, which takes two staff days and misses patients.",
      "No", "Confluence space with detailed procedure pages", 5, "No",
      "No AI tools.", "No", "6+ months", "New"]),
    ("6 Invalid organisation-size value", "NEEDS FOLLOW-UP",
     ["SYN-006", T0 + dt.timedelta(hours=5), "Oakridge Community Library (SYNTHETIC)", "manager@example.org", "100-500",
      "Book reservation requests come in by email and phone and are recorded on paper slips that are often lost before the book returns.",
      "Partly", "Printed binder at the front desk", 2, "No",
      "None.", "No", "3-6 months", "New"]),
    ("7 Excel date artefact (10-49 stored as Oct-49)", "READY FOR AI REVIEW",
     ["SYN-007", T0 + dt.timedelta(hours=6), "Westfield Arts Centre (SYNTHETIC)", "admin@example.com", dt.datetime(1949, 10, 1),
      "Event ticket refunds are handled by email and a paper log, so finance cannot reconcile refunds with card payments each month.",
      "Partly", "OneDrive folder with refund procedure document", 3, "No",
      "None yet.", "Not sure", "Within 3 months", "New"]),
    # Cases 8-9 pass every rule but contain issues only a reading of the text reveals (AI review).
    ("8 Unclear AI usage and governance (passes rules)", "READY FOR AI REVIEW",
     ["SYN-008", T0 + dt.timedelta(hours=7), "Kestrel Recruitment Partners (SYNTHETIC)", "office@example.com", "10-49",
      "Candidate screening: recruiters read every CV by hand and copy details into our CRM, which takes about three hours per vacancy.",
      "Partly", "SharePoint intranet page with step-by-step screening guides", 3, "Yes",
      "We use ChatGPT and Copilot for lots of things, including summarising candidate CVs.", "No",
      "Within 3 months", "New"]),
    ("9 Uncertain documentation location (passes rules)", "READY FOR AI REVIEW",
     ["SYN-009", T0 + dt.timedelta(hours=8), "Millbrook Parish Council (SYNTHETIC)", "clerk@example.org", "1-9",
      "Allotment applications and payments are tracked in a paper ledger and a spreadsheet that the clerk updates by hand.",
      "Yes, fully", "Somewhere on the shared drive I think", 3, "Not sure",
      "None.", "Yes", "3-6 months", "New"]),
]


def build(path: Path = OUT) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Responses"
    ws.append(HEADERS)
    ws.append([None] * len(HEADERS))  # empty first data row, as in the real workbook
    for _, _, values in CASES:
        ws.append(values)
    last = ws.max_row
    for r in range(3, last + 1):
        ws[f"B{r}"].number_format = "m/d/yyyy h:mm"
    ws[f"E{last}"].number_format = "mmm-yy"  # reproduces the 'Oct-49' problem
    table = Table(displayName="Responses", ref=f"A1:N{last}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(table)
    for i in range(1, 15):
        ws.column_dimensions[chr(64 + i)].width = 22
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


if __name__ == "__main__":
    print(f"Synthetic workbook written: {build()}")
    for label, expected, values in CASES:
        print(f"  {values[0]}  {label:<48} expected: {expected}")
