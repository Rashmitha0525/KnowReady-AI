"""Rule-based validation engine.

All rules come from config/validation_rules.yaml. The current rules are
ILLUSTRATIVE EXAMPLES for prototype testing, not official University of
Essex or research-project criteria.

Each submission gets a `ValidationResult` listing every check (pass / fail /
skipped) and an overall status. The status is the most serious outcome of
any failed check:

    INCOMPLETE          a mandatory answer is missing
    NEEDS FOLLOW-UP     answers are present but invalid, vague or inconsistent
    READY FOR AI REVIEW every check passed
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from .models import CheckOutcome, CheckResult, Submission, ValidationResult

SEVERITY_ORDER = {"incomplete": 0, "follow_up": 1, "info": 2}


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _norm(value: Any) -> Any:
    return value.strip().casefold() if isinstance(value, str) else value


class Validator:
    """Applies the configured rules to submissions."""

    def __init__(self, rules: dict[str, Any]):
        self.rules = rules
        self.statuses: dict[str, str] = rules["statuses"]
        self.rules_version: str = str(rules.get("rules_version", "unversioned"))
        email_pattern = rules.get("email", {}).get("pattern", r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
        self._email_re = re.compile(email_pattern)

    # ------------------------------------------------------------------ #
    def validate(self, submission: Submission) -> ValidationResult:
        checks: list[CheckResult] = []
        checks += self._check_mandatory(submission)
        checks.append(self._check_email(submission))
        checks += self._check_allowed_values(submission)
        checks.append(self._check_data_quality(submission))
        checks.append(self._check_process_description(submission))
        checks += self._check_consistency(submission)
        checks.append(self._check_duplicate(submission))

        failed = [c for c in checks if c.outcome == CheckOutcome.FAIL]
        if failed:
            worst = min(failed, key=lambda c: SEVERITY_ORDER.get(c.severity, 99)).severity
            status = self.statuses.get(worst, self.statuses["follow_up"])
        else:
            status = self.statuses["ready"]

        return ValidationResult(
            response_id=submission.response_id,
            row_number=submission.row_number,
            organisation_name=submission.organisation_name,
            status=status,
            checks=checks,
            rules_version=self.rules_version,
        )

    def validate_all(self, submissions: Iterable[Submission]) -> list[ValidationResult]:
        return [self.validate(s) for s in submissions]

    # ------------------------------------------------------------------ #
    def _check_mandatory(self, s: Submission) -> list[CheckResult]:
        severity = self.rules.get("mandatory_severity", "incomplete")
        results = []
        for field, label in self.rules["mandatory_fields"].items():
            missing = _blank(getattr(s, field, None))
            results.append(CheckResult(
                check_id=f"M-{field}",
                name=f"Mandatory answer present: {label}",
                outcome=CheckOutcome.FAIL if missing else CheckOutcome.PASS,
                severity=severity,
                message=f"{label} is missing." if missing else "",
            ))
        return results

    def _check_email(self, s: Submission) -> CheckResult:
        severity = self.rules.get("email", {}).get("severity", "follow_up")
        name = "Contact email format is valid"
        if _blank(s.contact_email):
            return CheckResult(check_id="E1", name=name, outcome=CheckOutcome.SKIPPED,
                               severity=severity, message="No email to check (see mandatory check).")
        ok = bool(self._email_re.match(s.contact_email.strip()))
        return CheckResult(check_id="E1", name=name,
                           outcome=CheckOutcome.PASS if ok else CheckOutcome.FAIL, severity=severity,
                           # The address itself is deliberately not repeated (personal data).
                           message="" if ok else "Contact email is not in a valid email format.")

    def _check_allowed_values(self, s: Submission) -> list[CheckResult]:
        results = []
        for field, spec in self.rules.get("allowed_values", {}).items():
            allowed = spec["values"]
            severity = spec.get("severity", "follow_up")
            value = getattr(s, field, None)
            name = f"Valid option for {field.replace('_', ' ')}"
            if _blank(value):
                results.append(CheckResult(check_id=f"V-{field}", name=name, outcome=CheckOutcome.SKIPPED,
                                           severity=severity, message="No answer given."))
                continue
            ok = _norm(value) in {_norm(a) for a in allowed}
            results.append(CheckResult(
                check_id=f"V-{field}", name=name,
                outcome=CheckOutcome.PASS if ok else CheckOutcome.FAIL, severity=severity,
                message="" if ok else f"'{value}' is not one of the allowed options {allowed}.",
            ))
        return results

    def _check_data_quality(self, s: Submission) -> CheckResult:
        spec = self.rules.get("data_quality", {"min": 1, "max": 5, "severity": "follow_up"})
        name = f"Data quality rating within {spec['min']}-{spec['max']}"
        if s.data_quality is None:
            return CheckResult(check_id="Q1", name=name, outcome=CheckOutcome.SKIPPED,
                               severity=spec.get("severity", "follow_up"), message="No rating given.")
        ok = spec["min"] <= s.data_quality <= spec["max"]
        return CheckResult(check_id="Q1", name=name, outcome=CheckOutcome.PASS if ok else CheckOutcome.FAIL,
                           severity=spec.get("severity", "follow_up"),
                           message="" if ok else f"Rating {s.data_quality} is outside {spec['min']}-{spec['max']}.")

    def _check_process_description(self, s: Submission) -> CheckResult:
        spec = self.rules.get("process_description", {})
        severity = spec.get("severity", "follow_up")
        min_words = int(spec.get("min_words", 0))
        name = "Process description is specific enough"
        text = s.process_to_improve
        if _blank(text):
            return CheckResult(check_id="P1", name=name, outcome=CheckOutcome.SKIPPED,
                               severity=severity, message="No description (see mandatory check).")
        words = re.findall(r"[A-Za-z0-9']+", text)
        problems = []
        if len(words) < min_words:
            problems.append(f"only {len(words)} word(s); at least {min_words} expected")
        lowered = f" {text.casefold()} "
        hits = [p for p in spec.get("vague_phrases", [])
                if re.search(rf"(?<![a-z0-9]){re.escape(p.casefold())}(?![a-z0-9])", lowered)]
        # A vague phrase only matters when the description is short; a long, specific answer
        # may legitimately contain words like "everything".
        if hits and len(words) < max(min_words * 2, 1):
            problems.append(f"vague wording: {', '.join(hits)}")
        return CheckResult(check_id="P1", name=name,
                           outcome=CheckOutcome.FAIL if problems else CheckOutcome.PASS,
                           severity=severity, message="; ".join(problems))

    def _check_consistency(self, s: Submission) -> list[CheckResult]:
        results = []
        for rule in self.rules.get("consistency_rules", []):
            severity = rule.get("severity", "follow_up")
            when_value = getattr(s, rule["when_field"], None)
            triggered = when_value is not None and _norm(when_value) in {_norm(v) for v in rule["in_values"]}
            if not triggered:
                results.append(CheckResult(check_id=rule["id"], name=rule["name"], outcome=CheckOutcome.SKIPPED,
                                           severity=severity, message="Condition not applicable."))
                continue
            failed, message = False, ""
            if "then_field_required" in rule:
                target = rule["then_field_required"]
                if _blank(getattr(s, target, None)):
                    failed, message = True, rule.get("description", "").strip()
            if "then_field_should_be_empty" in rule:
                target = rule["then_field_should_be_empty"]
                value = getattr(s, target, None)
                ignore = {_norm(v) for v in rule.get("ignore_values_like", [])}
                if not _blank(value) and _norm(value) not in ignore:
                    failed, message = True, rule.get("description", "").strip()
            if "then_field_not_in" in rule:
                spec = rule["then_field_not_in"]
                value = getattr(s, spec["field"], None)
                if value is not None and _norm(value) in {_norm(v) for v in spec["values"]}:
                    failed, message = True, rule.get("description", "").strip()
            results.append(CheckResult(check_id=rule["id"], name=rule["name"],
                                       outcome=CheckOutcome.FAIL if failed else CheckOutcome.PASS,
                                       severity=severity, message=message))
        return results

    def _check_duplicate(self, s: Submission) -> CheckResult:
        return CheckResult(
            check_id="D1", name="Response ID is unique",
            outcome=CheckOutcome.FAIL if s.duplicate_response_id else CheckOutcome.PASS,
            severity="follow_up",
            message=f"Response ID {s.response_id} appears more than once." if s.duplicate_response_id else "",
        )


def known_categories_from_rules(rules: dict[str, Any]) -> dict[str, list[str]]:
    """Allowed answer options per field, used by ingestion to repair Excel dates."""
    return {field: list(spec["values"]) for field, spec in rules.get("allowed_values", {}).items()}
