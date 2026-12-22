# KnowReady AI — Architecture (Phases 1–3)

## 1. Purpose

KnowReady AI is a prototype for the *Knowledge-to-AI Readiness Framework* project. When an organisation
submits the qualification questionnaire, the system checks the answers against defined criteria,
flags missing or unclear information, and (in later phases) uses an LLM to review written answers and
emails a summary to the Project Lead.

Phase 1 builds the deterministic foundation: **reliable ingestion and rule-based validation**. The AI is
added only after this layer is trusted, so the AI never decides qualification on its own.

## 2. End-to-end flow

```
┌────────────────┐   ┌──────────────────┐   ┌──────────────────────────────┐
│ Microsoft Forms│──►│ Power Automate   │──►│ Excel Online (OneDrive)      │
│ 11 questions   │   │ trigger + Get    │   │ ReadinessResponses.xlsx      │
│                │   │ response details │   │ table "Responses", 14 cols   │
└────────────────┘   │ + Add a row      │   └──────────────┬───────────────┘
                     └──────────────────┘                  │ export
                                                           ▼
┌──────────────────────── Python (this repository) ─────────────────────────┐
│ ingestion.py ──► validation.py ──► reporting.py                             │
│  read table       illustrative      Markdown / CSV / JSON                   │
│  clean & type     rules from YAML   (emails masked)                         │
│  repair Excel     per-check result                                          │
│  dates, flag      + overall status                                          │
│  duplicates                                                                 │
└─────────────────────────────────────────────────────────────────────────────┘
          Phase 2: LLM review of READY submissions (structured JSON flags)
          Phase 3: Outlook summary email; human review of NEEDS FOLLOW-UP
```

Power Automate's free (Standard) connectors cannot call Python directly (the HTTP action is Premium on
the University licence), so Excel is the hand-off point between the Microsoft 365 side and Python.

## 3. Modules

| Module | Responsibility | Key design choice |
|---|---|---|
| `config.py` | Load `columns.yaml`, `validation_rules.yaml`, `.env` | No criteria are hard-coded |
| `models.py` | Pydantic models (`Submission`, `IngestionIssue`, `CheckResult`, `ValidationResult`) | `extra="forbid"` catches mapping mistakes early |
| `ingestion.py` | Read the `Responses` table, normalise each value by column type | Problems become *issues*; only structural faults raise `SchemaError` |
| `validation.py` | Apply rules, produce per-check results and a status | Status = most serious failed check |
| `reporting.py` | Human and machine-readable reports | Contact emails masked |
| `pipeline.py` / `main.py` | Orchestration and CLI | Input file is never written |

## 4. Data model

The 14 Excel columns map to `Submission` fields (`config/columns.yaml`):

| Excel column | Field | Type | Source |
|---|---|---|---|
| Response ID | `response_id` | id (text) | Forms |
| Submitted at | `submitted_at` | datetime | Forms |
| Organisation name … Timeline | Q1–Q11 fields | text / integer (Q7) | Form answers |
| Status | `status` | text | Power Automate (`New`) |

## 5. Ingestion rules

* **Table discovery** – finds the Excel table named `Responses` on any sheet; missing table or required
  columns → `SchemaError` with a clear message.
* **Empty rows** – rows where every cell is blank are skipped and counted (the workbook keeps one empty
  first data row by design).
* **Missing values** – blank or whitespace-only cells become `None`; whitespace is normalised.
* **Types** – IDs are text (`1.0` → `"1"`); timestamps accept Excel datetimes, serial numbers or ISO
  strings; the Q7 rating must be a whole number. Invalid values become `None` plus an `invalid_type`
  issue instead of crashing.
* **Excel date artefacts** – Excel turns `10-49` into 1 Oct 1949 (`Oct-49`) and `1-9` into a day/month
  date. `repair_excel_date` tries month-year, month-day and day-month reconstructions and accepts one
  only if it is a known answer option. Unknown dates in text columns are kept as ISO text and flagged.
* **Duplicate Response IDs** – every occurrence is flagged (`duplicate_response_id`) and fails check D1.
* **Missing Response ID** – a traceable temporary ID `ROW-<n>` is assigned and logged.

**Preventing the artefact at source.** In the live workbook, answer columns should be formatted as
*Text* so Excel stores `10-49` as typed. The Python repair stays in place as a safety net.

## 6. Validation rules (ILLUSTRATIVE)

All rules live in `config/validation_rules.yaml` and are labelled as illustrative examples.

| ID | Check | Fails → |
|---|---|---|
| M-* | Mandatory answers present (Q1, Q2, Q3, Q4, Q5, Q7, Q8, Q11) | INCOMPLETE |
| E1 | Email format | NEEDS FOLLOW-UP |
| V-* | Answer is one of the form's options (size, documented, KMS, governance, timeline) | NEEDS FOLLOW-UP |
| Q1 | Data-quality rating 1–5 | NEEDS FOLLOW-UP |
| P1 | Process description ≥ 8 words and not vague (vague phrases count only in short answers) | NEEDS FOLLOW-UP |
| C1 | Says processes are documented but gives no location | NEEDS FOLLOW-UP |
| C2 | Says not documented but names a location | NEEDS FOLLOW-UP |
| C3 | Rates data quality 5/5 with no governance policy | NEEDS FOLLOW-UP |
| D1 | Response ID unique | NEEDS FOLLOW-UP |

Checks that cannot run because an answer is missing are reported as *skipped*, so the report always
shows which checks passed, failed or did not apply.

## 7. Testing

`pytest` runs 149 tests (51 Phase 1, 71 AI layer and review regressions, 27 notification):

* **Ingestion** – table discovery, empty rows, missing values, text preservation, `Oct-49` repair
  (including an exact replica of the live workbook's test row), US/UK `1-9` repairs, schema errors,
  duplicate IDs, invalid types, and a SHA-256 check that the input file is unchanged.
* **Validation** – the six required synthetic scenarios plus the Excel-artefact case, each rule
  in isolation, status precedence, and that rules are configurable without code changes.
* **End to end** – the pipeline writes all reports and masks emails.

Synthetic scenarios (`data/synthetic/synthetic_responses.xlsx`):

| ID | Scenario | Expected status | Failing checks |
|---|---|---|---|
| SYN-001 | Complete response | READY FOR AI REVIEW | — |
| SYN-002 | Missing mandatory answers | INCOMPLETE | M-contact_email, M-data_quality, M-timeline |
| SYN-003 | Invalid email | NEEDS FOLLOW-UP | E1 |
| SYN-004 | Vague process description | NEEDS FOLLOW-UP | P1 |
| SYN-005 | Contradictory answers | NEEDS FOLLOW-UP | C2, C3 |
| SYN-006 | Invalid organisation size | NEEDS FOLLOW-UP | V-organisation_size |
| SYN-007 | `10-49` stored by Excel as `Oct-49` | READY FOR AI REVIEW (repaired, warning logged) | — |

## 8. Limitations

* Rules are illustrative; the Project Lead's criteria are still to be supplied.
* The email check is a pragmatic pattern, not a test that the mailbox exists.
* Vagueness detection is keyword- and length-based; nuanced judgement is the planned role of the LLM.
* Python reads an exported copy of the workbook; live reading via Microsoft Graph would need an Azure
  app registration, which may not be permitted on a student account.
* The rule engine flags issues; it does not make final qualification decisions — those stay with a human.

## 9. Phase 2 — AI review (implemented)

```
Submission ──► build_payload()  answers only; name, email, ID, timestamp removed; emails/phones redacted
          ──► LLMProvider.complete(system prompt, answers, rule failures)
                 ├── AnthropicProvider  (ANTHROPIC_API_KEY from .env, temperature 0)
                 └── MockProvider       (offline heuristics, same JSON schema, labelled "mock")
          ──► _extract_json() ──► LLMOutput ──► AIFinding (Pydantic, per finding)
          ──► evidence check against the real answers
          ──► AIReview (completed | failed | skipped)
Validation + AIReview ──► OrganisationAssessment (official_decision = PENDING, human review flag)
```

| Concern | How it is handled |
|---|---|
| Personal data | Only answer fields leave the system. Free text is redacted for emails (incl. "at/dot" forms), phone numbers, URLs, UK postcodes and the organisation's own name; rule messages are redacted too; exports mask emails |
| Credentials | Read from environment / `.env` only; `.env` git-ignored; test scans source for keys |
| API failure, timeout, auth error | Caught; review `failed`; submission routed to manual review |
| Malformed output | JSON extracted from prose/code fences; invalid findings dropped with a note; nothing usable → `failed` |
| Hallucinated evidence | "Label: value" evidence must match *that* question's answer; unlabelled quotes must be ≥6 characters and appear in an answer; unverified → flagged, human review forced |
| Model overreach | Prompt forbids qualification decisions; model cannot set `source`, `evidence_verified` or the decision; text mentioning qualifying/eligibility/criteria is noted and forces human review; any AI finding requires human review |
| No key available | `auto` falls back to the mock so the pipeline is always demonstrable |

Finding categories: `vague_process_description`, `missing_or_insufficient_documentation`,
`contradictory_answers`, `weak_data_quality_explanation`, `unclear_ai_usage_or_governance`,
`needs_clarification`; severity `low | medium | high`.

**Mock provider limitations.** The mock is keyword- and rule-based, so it is useful for testing and
demonstration but is not a substitute for an LLM's reading of the text. Results labelled
`AI-GENERATED (MOCK)` were not produced by a language model.

### Quality and privacy review (22 Dec 2026) — issues found and fixed

1. Evidence verification was too lenient (accepted "No", wrong-question values, fragments) → per-question matching.
2. Redaction missed obfuscated emails, dotted phone numbers, URLs, postcodes, the organisation's name in
   free text, and rule messages inside the prompt → all covered, with tests.
3. Mock false positives: a real but generic location ("Shared network drive") flagged as missing
   documentation; governance "Not sure" reported as a data-quality issue; 8–11-word specific process
   descriptions flagged as vague → removed/tightened. Explanations reworded to state only what the answers say.
4. Assessments could skip human review when the model marked a finding as not needing it → any AI finding
   now requires human review; decision-like wording in AI text is detected and ignored.

### Residual risks

* **Not tested against the live Anthropic API** (no key available). The provider is tested with a fake
  client; real model output quality, latency and cost are unmeasured.
* **Personal names** in free text (e.g. "ask Jane in finance") are not detected by rules. Mitigation:
  the questionnaire does not ask for names; consider a named-entity step or human pre-screen before
  sending real data, and obtain supervisor / data-protection approval first.
* The mock is keyword-based; its findings are labelled mock and are for testing/demonstration only.
* Postcode and phone patterns are UK-centred.

## 10. Phase 3 — Notification (implemented)

```
reports/assessments.json ──► load_assessments() ──► build_email()  (sanitise every field; fixed decision text)
                                                         │
                         ┌───────────────────────────────┼───────────────────────────────┐
                 PreviewProvider (default)        GraphProvider draft             GraphProvider send
                 reports/emails/<id>.md + .eml    POST /me/messages               POST /me/sendMail
                 nothing sent                     Outlook Drafts, nothing sent    only if SEND_ENABLED=true
                                                                                  AND --approve-send
```

| Concern | How it is handled |
|---|---|
| Accidental sending | Default is preview; Graph defaults to drafts; sending needs config **and** a per-run approval flag; blocked attempts make no network call |
| Honest reporting | Statuses `preview_saved`, `draft_created`, `sent`, `blocked`, `failed`; CLI prints "Emails actually sent: N" |
| Privacy | Every field sanitised (emails, phones, URLs, postcodes, API-key patterns); org contact email never included; logs hold only response ID and status |
| Decision control | "Official decision: PENDING - decision reserved for the Project Lead" is fixed text, independent of the assessment object |
| Auth/delivery errors | 401/403, HTTP 5xx, network errors and timeouts become `failed`, without exposing the token |
| Missing information | INCOMPLETE submissions list the missing answers as follow-up requests; otherwise "No follow-up questions were generated." |

**Limitations:** Microsoft Graph delivery is untested against a real tenant (mocked in tests). Obtaining a
token needs an Azure app registration or a delegated sign-in that the University may not permit for
students. The recipient defaults to a placeholder until `KNOWREADY_PROJECT_LEAD_EMAIL` is set.

## 11. Next phases

1. Evaluate the real LLM against the synthetic cases (precision of findings, false alarms).
2. Confirm with the Project Lead how summaries should be delivered (preview files, Outlook drafts or sending).
3. **Write-back** of the status to the Excel `Status` column.
