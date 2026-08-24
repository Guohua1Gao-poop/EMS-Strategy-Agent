from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Sequence


@dataclass(frozen=True)
class ValidationIssue:
    """One validation diagnostic entry."""

    severity: str
    path: str
    message: str
    code: str


@dataclass(frozen=True)
class ValidationReport:
    """Structured validation result for JSON contracts."""

    target: str
    issues: List[ValidationIssue] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    def errors(self) -> List[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    def warnings(self) -> List[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == "warning"]

    def summary_text(self) -> str:
        if self.is_valid:
            return f"{self.target} validation passed with {len(self.warnings())} warning(s)."
        return f"{self.target} validation failed with {len(self.errors())} error(s)."


class ValidationError(ValueError):
    """Raised when a validation report contains errors."""

    def __init__(self, report: ValidationReport):
        self.report = report
        details = "; ".join(f"{issue.path}: {issue.message}" for issue in report.errors())
        super().__init__(details or report.summary_text())


def require_mapping(value: Any, path: str, report: ValidationReport) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        add_issue(report, "error", path, "Expected an object.", "type_error")
        return None
    return value


def require_list(value: Any, path: str, report: ValidationReport) -> list[Any] | None:
    if not isinstance(value, list):
        add_issue(report, "error", path, "Expected an array.", "type_error")
        return None
    return value


def require_str(value: Any, path: str, report: ValidationReport) -> str | None:
    if not isinstance(value, str):
        add_issue(report, "error", path, "Expected a string.", "type_error")
        return None
    return value


def require_number(value: Any, path: str, report: ValidationReport) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        add_issue(report, "error", path, "Expected a numeric value.", "type_error")
        return None
    return float(value)


def add_issue(report: ValidationReport, severity: str, path: str, message: str, code: str) -> None:
    report.issues.append(ValidationIssue(severity=severity, path=path, message=message, code=code))


def check_required_fields(
    payload: dict[str, Any],
    required_fields: Sequence[str],
    path: str,
    report: ValidationReport,
) -> None:
    for field in required_fields:
        if field not in payload:
            add_issue(report, "error", f"{path}.{field}" if path else field, "Missing required field.", "missing_field")
