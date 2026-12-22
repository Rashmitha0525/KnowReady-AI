# KnowReady AI - Validation Report

> **Illustrative example rules for prototype testing only. Not official University of Essex or research-project assessment criteria.**

- Generated: 2026-12-22 21:34
- Source: `synthetic_responses.xlsx` (table `Responses`)
- Rules version: `0.1-illustrative`
- Rows in table: 10 | empty rows skipped: 1 | submissions checked: 9

## Summary

| Status | Submissions |
|---|---|
| INCOMPLETE | 1 |
| NEEDS FOLLOW-UP | 4 |
| READY FOR AI REVIEW | 4 |

| Response ID | Organisation | Contact | Status | Checks passed | Checks failed |
|---|---|---|---|---|---|
| SYN-001 | Harbour Lane Housing Association (SYNTHETIC) | o***@example.org | **READY FOR AI REVIEW** | 18 | 0 |
| SYN-002 | Greenfield Food Bank (SYNTHETIC) |  | **INCOMPLETE** | 12 | 3 |
| SYN-003 | Brightpath Training Ltd (SYNTHETIC) | i*** (invalid format) | **NEEDS FOLLOW-UP** | 17 | 1 |
| SYN-004 | Northgate Logistics (SYNTHETIC) | j***@example.com | **NEEDS FOLLOW-UP** | 17 | 1 |
| SYN-005 | Riverbend Dental Group (SYNTHETIC) | p***@example.org | **NEEDS FOLLOW-UP** | 17 | 2 |
| SYN-006 | Oakridge Community Library (SYNTHETIC) | m***@example.org | **NEEDS FOLLOW-UP** | 17 | 1 |
| SYN-007 | Westfield Arts Centre (SYNTHETIC) | a***@example.com | **READY FOR AI REVIEW** | 18 | 0 |
| SYN-008 | Kestrel Recruitment Partners (SYNTHETIC) | o***@example.com | **READY FOR AI REVIEW** | 18 | 0 |
| SYN-009 | Millbrook Parish Council (SYNTHETIC) | c***@example.org | **READY FOR AI REVIEW** | 18 | 0 |

## Data ingestion notes

| Row | Response ID | Level | Issue |
|---|---|---|---|
| 2 | - | info | Empty row skipped. |
| 9 | SYN-007 | warning | Organisation size: Excel had converted '10-49' into a date (1949-10-01); original text restored. |

## Check details per submission

### SYN-001 - Harbour Lane Housing Association (SYNTHETIC) -> READY FOR AI REVIEW

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | PASS |  |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | PASS |  |
| C2 Processes not documented but a documentation location is given | skipped | Condition not applicable. |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |

### SYN-002 - Greenfield Food Bank (SYNTHETIC) -> INCOMPLETE

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | FAIL | Contact email (Q2) is missing. |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | FAIL | Data quality rating (Q7) is missing. |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | FAIL | Timeline (Q11) is missing. |
| E1 Contact email format is valid | skipped | No email to check (see mandatory check). |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | skipped | No answer given. |
| Q1 Data quality rating within 1-5 | skipped | No rating given. |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | skipped | Condition not applicable. |
| C2 Processes not documented but a documentation location is given | PASS |  |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |

### SYN-003 - Brightpath Training Ltd (SYNTHETIC) -> NEEDS FOLLOW-UP

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | FAIL | Contact email is not in a valid email format. |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | PASS |  |
| C2 Processes not documented but a documentation location is given | skipped | Condition not applicable. |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |

### SYN-004 - Northgate Logistics (SYNTHETIC) -> NEEDS FOLLOW-UP

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | PASS |  |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | FAIL | only 4 word(s); at least 8 expected; vague wording: everything, improve efficiency |
| C1 Documented processes but no documentation location | PASS |  |
| C2 Processes not documented but a documentation location is given | skipped | Condition not applicable. |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |

### SYN-005 - Riverbend Dental Group (SYNTHETIC) -> NEEDS FOLLOW-UP

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | PASS |  |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | skipped | Condition not applicable. |
| C2 Processes not documented but a documentation location is given | FAIL | Q5 says "No" but Q6 names a storage location, so the answers disagree. |
| C3 Highest data-quality rating without a data governance policy | FAIL | Q7 rates data quality 5/5 while Q10 says there is no documented data governance policy - worth confirming with the organisation. |
| D1 Response ID is unique | PASS |  |

### SYN-006 - Oakridge Community Library (SYNTHETIC) -> NEEDS FOLLOW-UP

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | PASS |  |
| V-organisation_size Valid option for organisation size | FAIL | '100-500' is not one of the allowed options ['1-9', '10-49', '50-249', '250+']. |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | PASS |  |
| C2 Processes not documented but a documentation location is given | skipped | Condition not applicable. |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |

### SYN-007 - Westfield Arts Centre (SYNTHETIC) -> READY FOR AI REVIEW

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | PASS |  |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | PASS |  |
| C2 Processes not documented but a documentation location is given | skipped | Condition not applicable. |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |

### SYN-008 - Kestrel Recruitment Partners (SYNTHETIC) -> READY FOR AI REVIEW

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | PASS |  |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | PASS |  |
| C2 Processes not documented but a documentation location is given | skipped | Condition not applicable. |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |

### SYN-009 - Millbrook Parish Council (SYNTHETIC) -> READY FOR AI REVIEW

| Check | Result | Detail |
|---|---|---|
| M-organisation_name Mandatory answer present: Organisation name (Q1) | PASS |  |
| M-contact_email Mandatory answer present: Contact email (Q2) | PASS |  |
| M-organisation_size Mandatory answer present: Organisation size (Q3) | PASS |  |
| M-process_to_improve Mandatory answer present: Process to improve (Q4) | PASS |  |
| M-processes_documented Mandatory answer present: Processes documented (Q5) | PASS |  |
| M-data_quality Mandatory answer present: Data quality rating (Q7) | PASS |  |
| M-knowledge_management_system Mandatory answer present: Knowledge management system (Q8) | PASS |  |
| M-timeline Mandatory answer present: Timeline (Q11) | PASS |  |
| E1 Contact email format is valid | PASS |  |
| V-organisation_size Valid option for organisation size | PASS |  |
| V-processes_documented Valid option for processes documented | PASS |  |
| V-knowledge_management_system Valid option for knowledge management system | PASS |  |
| V-data_governance_policy Valid option for data governance policy | PASS |  |
| V-timeline Valid option for timeline | PASS |  |
| Q1 Data quality rating within 1-5 | PASS |  |
| P1 Process description is specific enough | PASS |  |
| C1 Documented processes but no documentation location | PASS |  |
| C2 Processes not documented but a documentation location is given | skipped | Condition not applicable. |
| C3 Highest data-quality rating without a data governance policy | skipped | Condition not applicable. |
| D1 Response ID is unique | PASS |  |
