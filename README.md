# KnowReady AI

**Organisational Knowledge and AI Readiness Assessment System** — prototype automated workflow that
screens organisations' questionnaire submissions before AI-assisted review.

> ⚠️ **The validation rules in this repository are illustrative examples written to develop and test the
> software. They are not official University of Essex or research-project qualification criteria.**
> The Project Lead's criteria replace them by editing `config/validation_rules.yaml` — no code changes needed.

## How it fits together

```
Microsoft Forms ──► Power Automate ──► Excel Online (ReadinessResponses.xlsx, table "Responses")
                                              │  export / download
                                              ▼
                     Python:  ingestion ──► rule-based validation ──► reports
                                                        │
                                       (Phase 2) AI/LLM review of READY submissions
                                                        │
                                       (Phase 3) Outlook summary email to the Project Lead
```

Implemented: ingestion, rule-based validation, **AI review (advisory)**, a combined per-organisation
assessment, and **summary emails for the Project Lead** (preview by default; nothing is sent automatically). See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## AI review (Phase 2)

```bash
python assess.py --input data/synthetic/synthetic_responses.xlsx --provider mock   # no key needed
python assess.py --provider anthropic     # real Claude API; key in .env as ANTHROPIC_API_KEY
```

* **What the AI looks for:** vague process descriptions, missing/insufficient documentation, contradictory
  answers, weak data-quality explanations, unclear AI usage/governance, and anything needing clarification.
* **Structured output (Pydantic):** each finding has a category, severity, quoted evidence, explanation,
  suggested follow-up question and a human-review flag.
* **Provider abstraction:** `auto` (default) uses Claude if `ANTHROPIC_API_KEY` is set, otherwise an
  **offline mock** that applies transparent heuristics and is clearly labelled "mock".
* **Privacy:** only questionnaire answers are sent. Organisation name, contact email, response ID and
  timestamp are never sent; emails (incl. "at/dot" forms), phone numbers, URLs, postcodes and the
  organisation's own name are redacted from free text first. Personal names are not detected - see
  ARCHITECTURE residual risks.
* **Safety:** API errors, timeouts and malformed JSON never crash a run — the AI review is marked
  `failed` and the submission is routed to manual review. Quoted evidence is checked against the real
  answers; unverifiable quotes are flagged.
* **Human control:** every assessment has `official_decision = "PENDING - decision reserved for the
  Project Lead"`. Rule-based findings and AI observations are reported in separate, labelled sections.
* INCOMPLETE submissions skip the AI step (nothing reliable to analyse).

Outputs: `reports/assessments.json`, `reports/assessment_findings.csv` (one row per finding, with a
`source` column: `RULE-BASED` or `AI-GENERATED (...)`), and `reports/assessments/<response_id>.md`.
Examples from synthetic data: [`docs/sample_assessments/`](docs/sample_assessments/).

## Summary emails (Phase 3)

```bash
python assess.py --input data/synthetic/synthetic_responses.xlsx --provider mock
python notify.py                         # PREVIEW (default): reports/emails/<id>.md + <id>.eml - nothing is sent
python notify.py --mode graph-draft      # creates drafts in your Outlook Drafts folder - nothing is sent
python notify.py --mode graph-send --approve-send   # sends; ALSO needs KNOWREADY_EMAIL_SEND_ENABLED=true
```

Each email gives the organisation name, submission ID, rule-based status, AI review status, key rule
findings, AI observations (labelled **advisory**), recommended follow-up questions, whether human review is
needed and **Official decision: PENDING - decision reserved for the Project Lead** (fixed text that no
assessment or AI output can change). Contact emails, phone numbers, URLs, postcodes and anything that looks
like an API key are removed; logs record only the response ID and delivery status.

`.eml` previews open in Outlook as **unsent drafts** (`X-Unsent: 1`), so they can be checked and sent by hand.
The tool reports "Emails actually sent: N" and never describes a preview or draft as sent.

**Microsoft Graph (optional):** needs a delegated access token in `KNOWREADY_GRAPH_ACCESS_TOKEN` with
`Mail.ReadWrite` (drafts) or `Mail.Send`. University of Essex accounts may not let students grant these
permissions or register an app; if so, use preview mode and send the `.eml` drafts from Outlook manually.
Authentication errors (401/403), network failures and timeouts are reported as `FAILED (not sent)`.

Examples from synthetic data: [`docs/sample_emails/`](docs/sample_emails/).

## Project structure

```
KnowReady-AI/
├── main.py                     # Phase 1: rule-based validation only
├── assess.py                   # Phase 2: rules + AI review -> assessments
├── notify.py                   # Phase 3: summary emails (preview / Outlook draft / approved send)
├── config/
│   ├── columns.yaml            # Excel column  ->  Python field mapping
│   └── validation_rules.yaml   # ILLUSTRATIVE rules (statuses, allowed values, checks)
├── src/knowready/
│   ├── config.py               # loads YAML config and .env settings
│   ├── models.py               # Pydantic models: Submission, CheckResult, ValidationResult ...
│   ├── ingestion.py            # reads the Excel table, cleans and type-checks every value
│   ├── validation.py           # rule engine -> READY FOR AI REVIEW / NEEDS FOLLOW-UP / INCOMPLETE
│   ├── reporting.py            # Markdown / CSV / JSON reports (emails masked)
│   ├── pipeline.py             # ingest -> validate -> report
│   ├── ai_models.py            # Pydantic: AIFinding, AIReview, OrganisationAssessment
│   ├── llm_providers.py        # provider abstraction: Anthropic (env key) + offline mock
│   ├── ai_review.py            # privacy-safe prompt, safe parsing, evidence checks
│   ├── assessment.py           # rules + AI -> per-organisation assessment, JSON/CSV/MD export
│   └── notification.py         # email generation + delivery providers (preview, Microsoft Graph)
├── scripts/make_synthetic_data.py   # builds the synthetic test workbook
├── data/
│   ├── raw/          # real exports go here  (git-ignored)
│   ├── processed/    # cleaned dataset       (git-ignored)
│   └── synthetic/    # fictional test workbook (safe to commit)
├── reports/          # generated reports      (git-ignored)
├── tests/            # pytest suite
└── docs/             # architecture + sample report (synthetic data)
```

## Setup (macOS, Python 3.10+)

```bash
cd KnowReady-AI
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # optional: change input path / rules file
```

In VS Code: **File → Open Folder… → KnowReady-AI**, then **Cmd+Shift+P → Python: Select Interpreter →
`.venv`**. The included `.vscode/settings.json` turns on the pytest Test Explorer.

## Usage

```bash
# 1. Run on the synthetic test data (safe, fictional)
python scripts/make_synthetic_data.py
python main.py --input data/synthetic/synthetic_responses.xlsx

# 2. Run on the real responses
#    Download ReadinessResponses.xlsx from OneDrive into data/raw/  (git-ignored), then:
python main.py

# 3. Full assessment with AI review (mock mode needs no key)
python assess.py --input data/synthetic/synthetic_responses.xlsx --provider mock

# 4. Summary emails (preview only - nothing is sent)
python notify.py

# 5. Run the tests
pytest
```

Outputs:

| File | Contents |
|---|---|
| `reports/validation_report.md` | Summary by status + every check (pass/fail) per submission; emails masked |
| `reports/validation_results.csv` / `.json` | Same results, machine-readable |
| `data/processed/clean_responses.csv` | Cleaned, typed dataset (one row per submission) |

The original workbook is only read, never written.

## Statuses (illustrative rules)

| Status | Meaning |
|---|---|
| **INCOMPLETE** | A mandatory answer is missing |
| **NEEDS FOLLOW-UP** | Answers present but invalid (email, option, rating), vague, inconsistent, or duplicated ID |
| **READY FOR AI REVIEW** | Every check passed |

A submission receives the most serious status triggered by any failed check.

## Data protection

* Real submissions contain organisation names and contact emails. `data/raw/`, `data/processed/`,
  `reports/` and every `.xlsx` outside `data/synthetic/` are git-ignored.
* Reports mask contact emails (`o***@example.org`).
* Secrets live only in `.env` (git-ignored). `.env.example` contains placeholders only.
* Synthetic data uses the reserved `example.org` / `example.com` domains.

## Known data issue fixed in ingestion: "Oct-49"

Excel converts some answer options into dates when Power Automate writes them: **"10-49" becomes
1 October 1949 and is displayed as "Oct-49"**, and "1-9" can become 9 January or 1 September.
`ingestion.repair_excel_date` rebuilds the original label and accepts it only if it matches a known
answer option, and logs a warning. The workbook itself should also store these columns as Text — see
`docs/ARCHITECTURE.md` §5.

## Status

* Phase 1 complete: ingestion, rule-based validation, reports.
* Phase 2 complete: AI review (mock + Claude), combined assessments, JSON/CSV/Markdown exports.
* Phase 3 complete: summary emails (preview, Outlook draft, approved send) with privacy filtering.
* 149 automated tests (no test calls a real API or sends an email).
* Next: test with a real API key and real Outlook access (if permitted); swap in the Project Lead's official criteria.
