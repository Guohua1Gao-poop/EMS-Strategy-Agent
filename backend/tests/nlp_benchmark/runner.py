"""STP-EMS-V1 NLP Benchmark Runner — Layer 1 (Semantic Parameter Mapping).

Runs the 210-prompt benchmark library against the GPTIntentParser and reports
KPIs aligned with the STP framework:
  - Hard constraint mapping accuracy (target: 100%)
  - Time window parsing accuracy (target: 100%)
  - Default parameter completion rate (target: 100%)

Usage:
    # Offline mode (deterministic rule-based parser, fast):
    cd backend
    python -m tests.nlp_benchmark.runner --offline

    # LLM mode (requires Agent V8 connectivity):
    python -m tests.nlp_benchmark.runner --llm

    # Generate JSON report:
    python -m tests.nlp_benchmark.runner --offline --output report.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Add the 移植后端ai project to the import path
_TRANSPLANT_DIR = Path(__file__).resolve().parents[4] / "移植后端ai"
if str(_TRANSPLANT_DIR) not in sys.path:
    sys.path.insert(0, str(_TRANSPLANT_DIR))


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class CaseResult:
    """Result for a single benchmark case."""
    case_id: str
    category: str
    prompt: str
    passed: bool
    checks: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    parsed: Dict[str, Any] | None = None
    duration_ms: float = 0.0


@dataclass
class BenchmarkReport:
    """Full benchmark run report with KPI breakdown."""
    name: str
    version: str
    timestamp: str
    total_cases: int
    passed: int
    failed: int
    skipped: int
    overall_pass_rate: float
    category_scores: Dict[str, Dict[str, float]]
    kpi_summary: Dict[str, Any]
    failed_cases: List[Dict[str, Any]]
    duration_seconds: float
    parser_mode: str = "offline_rule_fallback"


# ---------------------------------------------------------------------------
# Assertion helpers
# ---------------------------------------------------------------------------

def _safe_get(obj: Any, *keys: str, default: Any = None) -> Any:
    """Safely traverse nested dicts/lists."""
    for key in keys:
        try:
            if isinstance(obj, dict):
                obj = obj.get(key, default)
            elif isinstance(obj, list):
                idx = int(key)
                obj = obj[idx] if 0 <= idx < len(obj) else default
            else:
                return default
        except (TypeError, ValueError, IndexError):
            return default
        if obj is None:
            return default
    return obj


def _check_equal(actual: Any, expected: Any, path: str) -> Tuple[bool, str]:
    """Check value equality with tolerance for floats."""
    if isinstance(expected, float) and isinstance(actual, (int, float)):
        tol = 0.015  # 1.5% tolerance
        if abs(float(actual) - expected) <= tol:
            return True, f"✓ {path}: {actual} ≈ {expected}"
        return False, f"✗ {path}: expected {expected}, got {actual} (diff: {abs(float(actual) - expected):.4f})"
    if actual == expected:
        return True, f"✓ {path}: {actual}"
    return False, f"✗ {path}: expected {expected}, got {actual}"


def _check_contains(container: Any, item: Any, path: str) -> Tuple[bool, str]:
    """Check if item is in container."""
    if container is None:
        return False, f"✗ {path}: container is None, expected to contain {item}"
    try:
        if item in container:
            return True, f"✓ {path}: contains {item}"
        return False, f"✗ {path}: does not contain {item} (has: {list(container)[:5]}...)"
    except TypeError:
        return False, f"✗ {path}: cannot check containment"


def _check_contains_any(container: Any, items: List[Any], path: str) -> Tuple[bool, str]:
    """Check if any of items is in container."""
    if container is None:
        return False, f"✗ {path}: container is None"
    try:
        found = [i for i in items if i in container]
        if found:
            return True, f"✓ {path}: contains {found}"
        return False, f"✗ {path}: none of {items} found (has: {list(container)[:5]}...)"
    except TypeError:
        return False, f"✗ {path}: cannot check containment"


def _check_in(actual: Any, allowed: List[Any], path: str) -> Tuple[bool, str]:
    """Check if actual is in allowed set."""
    if actual in allowed:
        return True, f"✓ {path}: {actual} ∈ {allowed}"
    return False, f"✗ {path}: {actual} ∉ {allowed}"


def _check_above(actual: Any, minimum: float, path: str) -> Tuple[bool, str]:
    """Check if actual > minimum."""
    try:
        if float(actual) > minimum:
            return True, f"✓ {path}: {actual} > {minimum}"
        return False, f"✗ {path}: {actual} ≤ {minimum}"
    except (TypeError, ValueError):
        return False, f"✗ {path}: cannot compare {actual}"


def _check_below(actual: Any, maximum: float, path: str) -> Tuple[bool, str]:
    """Check if actual < maximum."""
    try:
        if float(actual) < maximum:
            return True, f"✓ {path}: {actual} < {maximum}"
        return False, f"✗ {path}: {actual} ≥ {maximum}"
    except (TypeError, ValueError):
        return False, f"✗ {path}: cannot compare {actual}"


def _check_true(actual: Any, path: str) -> Tuple[bool, str]:
    """Check if actual is truthy."""
    if actual:
        return True, f"✓ {path}: {actual}"
    return False, f"✗ {path}: expected truthy, got {actual}"


# ---------------------------------------------------------------------------
# Assertion engine
# ---------------------------------------------------------------------------

def run_assertions(
    case: Dict[str, Any],
    parsed: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Run all assertions defined in the expected block against parsed data.

    Returns a list of check results with pass/fail and messages.
    """
    results: List[Dict[str, Any]] = []
    expected = case.get("expected", {})
    proposal = parsed.get("proposal_intent") or {}

    # --- Mode detection ---
    if "mode" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "mode"), expected["mode"], "mode")
        results.append({"check": "mode", "passed": ok, "message": msg})

    if "mode_in" in expected:
        ok, msg = _check_in(_safe_get(proposal, "mode"), expected["mode_in"], "mode")
        results.append({"check": "mode_in", "passed": ok, "message": msg})

    if "has_any_mode" in expected:
        ok, msg = _check_true(_safe_get(proposal, "mode"), "mode")
        results.append({"check": "has_any_mode", "passed": ok, "message": msg})

    # --- Status ---
    if "status" in expected:
        ok, msg = _check_equal(_safe_get(parsed, "status"), expected["status"], "status")
        results.append({"check": "status", "passed": ok, "message": msg})

    if "status_in" in expected:
        ok, msg = _check_in(_safe_get(parsed, "status"), expected["status_in"], "status")
        results.append({"check": "status_in", "passed": ok, "message": msg})

    # --- Objectives ---
    objectives = _safe_get(proposal, "objectives", default=[])
    if "objectives_contains" in expected:
        for obj in expected["objectives_contains"]:
            ok, msg = _check_contains(objectives, obj, f"objectives")
            results.append({"check": f"objectives_contains:{obj}", "passed": ok, "message": msg})

    if "objectives_contains_any" in expected:
        ok, msg = _check_contains_any(objectives, expected["objectives_contains_any"], "objectives")
        results.append({"check": "objectives_contains_any", "passed": ok, "message": msg})

    # --- Target terminal SOC ---
    if "target_terminal_soc" in expected:
        actual_soc = _safe_get(proposal, "target_terminal_soc")
        tol = expected.get("soc_tolerance", 0.015)
        if actual_soc is not None:
            ok = abs(float(actual_soc) - expected["target_terminal_soc"]) <= tol
            msg = (f"✓ target_terminal_soc: {actual_soc} ≈ {expected['target_terminal_soc']}"
                   if ok else f"✗ target_terminal_soc: expected {expected['target_terminal_soc']}, got {actual_soc}")
        else:
            ok, msg = False, f"✗ target_terminal_soc: None (expected {expected['target_terminal_soc']})"
        results.append({"check": "target_terminal_soc", "passed": ok, "message": msg})

    if "target_terminal_soc_above" in expected:
        actual_soc = _safe_get(proposal, "target_terminal_soc")
        ok, msg = _check_above(actual_soc, expected["target_terminal_soc_above"], "target_terminal_soc")
        results.append({"check": "target_terminal_soc_above", "passed": ok, "message": msg})

    # --- Horizon ---
    if "horizon_source" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "horizon_source"), expected["horizon_source"], "horizon_source")
        results.append({"check": "horizon_source", "passed": ok, "message": msg})

    if "horizon_source_in" in expected:
        ok, msg = _check_in(_safe_get(proposal, "horizon_source"), expected["horizon_source_in"], "horizon_source")
        results.append({"check": "horizon_source_in", "passed": ok, "message": msg})

    if "horizon_minutes" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "horizon_minutes"), expected["horizon_minutes"], "horizon_minutes")
        results.append({"check": "horizon_minutes", "passed": ok, "message": msg})

    if "horizon_minutes_max" in expected:
        actual = _safe_get(proposal, "horizon_minutes")
        ok, msg = _check_below(actual, expected["horizon_minutes_max"] + 1e-9, "horizon_minutes")
        results.append({"check": "horizon_minutes_max", "passed": ok, "message": msg})

    # --- Control window ---
    control_window = _safe_get(proposal, "control_window", default={})
    if "has_control_window" in expected:
        has_window = isinstance(control_window, dict) and bool(control_window.get("start"))
        ok, msg = (True, f"✓ has_control_window: {control_window}") if has_window else (False, "✗ has_control_window: missing")
        results.append({"check": "has_control_window", "passed": ok, "message": msg})

    if "control_window_start" in expected:
        ok, msg = _check_equal(_safe_get(control_window, "start"), expected["control_window_start"], "control_window.start")
        results.append({"check": "control_window_start", "passed": ok, "message": msg})

    if "control_window_end" in expected:
        ok, msg = _check_equal(_safe_get(control_window, "end"), expected["control_window_end"], "control_window.end")
        results.append({"check": "control_window_end", "passed": ok, "message": msg})

    # --- Grid constraints ---
    constraints = _safe_get(proposal, "constraints", default={})
    if "grid_import_cap_kw" in expected:
        actual_val = _safe_get(proposal, "grid_import_cap_kw")
        ok, msg = _check_equal(actual_val, expected["grid_import_cap_kw"], "grid_import_cap_kw")
        results.append({"check": "grid_import_cap_kw", "passed": ok, "message": msg})

    if "grid_export_cap_kw" in expected:
        actual_val = _safe_get(proposal, "grid_export_cap_kw")
        ok, msg = _check_equal(actual_val, expected["grid_export_cap_kw"], "grid_export_cap_kw")
        results.append({"check": "grid_export_cap_kw", "passed": ok, "message": msg})

    if "constraints_allow_grid_charging" in expected:
        actual_val = _safe_get(constraints, "allow_grid_charging")
        ok, msg = _check_equal(actual_val, expected["constraints_allow_grid_charging"], "constraints.allow_grid_charging")
        results.append({"check": "constraints_allow_grid_charging", "passed": ok, "message": msg})

    if "constraints_forbid_low_price_charging" in expected:
        actual_val = _safe_get(constraints, "forbid_low_price_charging")
        ok, msg = _check_equal(actual_val, expected["constraints_forbid_low_price_charging"], "constraints.forbid_low_price_charging")
        results.append({"check": "constraints_forbid_low_price_charging", "passed": ok, "message": msg})

    # --- Battery preference ---
    if "battery_preference" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "battery_preference"), expected["battery_preference"], "battery_preference")
        results.append({"check": "battery_preference", "passed": ok, "message": msg})

    if "battery_preference_in" in expected:
        ok, msg = _check_in(_safe_get(proposal, "battery_preference"), expected["battery_preference_in"], "battery_preference")
        results.append({"check": "battery_preference_in", "passed": ok, "message": msg})

    if "risk_preference" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "risk_preference"), expected["risk_preference"], "risk_preference")
        results.append({"check": "risk_preference", "passed": ok, "message": msg})

    # --- Reserve / discharge limits ---
    if "reserve_minimum_pct" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "reserve_minimum_pct"), expected["reserve_minimum_pct"], "reserve_minimum_pct")
        results.append({"check": "reserve_minimum_pct", "passed": ok, "message": msg})

    if "maximum_discharge_pct" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "maximum_discharge_pct"), expected["maximum_discharge_pct"], "maximum_discharge_pct")
        results.append({"check": "maximum_discharge_pct", "passed": ok, "message": msg})

    # --- Secondary focus ---
    if "secondary_focus_contains" in expected:
        actual = _safe_get(proposal, "secondary_focus", default="")
        ok = expected["secondary_focus_contains"] in str(actual)
        msg = (f"✓ secondary_focus contains {expected['secondary_focus_contains']}" if ok
               else f"✗ secondary_focus '{actual}' does not contain '{expected['secondary_focus_contains']}'")
        results.append({"check": "secondary_focus_contains", "passed": ok, "message": msg})

    # --- Debug ---
    if "requires_debug" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "requires_debug"), expected["requires_debug"], "requires_debug")
        results.append({"check": "requires_debug", "passed": ok, "message": msg})

    if "debug_requested_explicitly" in expected:
        ok, msg = _check_equal(_safe_get(proposal, "debug_requested_explicitly"), expected["debug_requested_explicitly"], "debug_requested_explicitly")
        results.append({"check": "debug_requested_explicitly", "passed": ok, "message": msg})

    # --- Has constraint SOC window (heuristic) ---
    if "has_constraint_soc_window" in expected:
        has_window = bool(_safe_get(proposal, "target_terminal_soc") or
                          _safe_get(constraints, "target_terminal_soc") or
                          _safe_get(proposal, "reserve_minimum_pct") or
                          _safe_get(proposal, "terminal_soc_hard_min_ratio"))
        ok, msg = (True, f"✓ has_constraint_soc_window") if has_window else (False, "✗ has_constraint_soc_window: not detected")
        results.append({"check": "has_constraint_soc_window", "passed": ok, "message": msg})

    if "has_reserve_or_target" in expected:
        has_any = bool(_safe_get(proposal, "target_terminal_soc") or
                       _safe_get(proposal, "reserve_minimum_pct") or
                       _safe_get(proposal, "terminal_soc_hard_min_ratio"))
        ok, msg = (True, f"✓ has_reserve_or_target") if has_any else (False, "✗ has_reserve_or_target: not detected")
        results.append({"check": "has_reserve_or_target", "passed": ok, "message": msg})

    return results


# ---------------------------------------------------------------------------
# Benchmark runner
# ---------------------------------------------------------------------------

def run_benchmark(
    prompts_path: str | Path,
    offline: bool = True,
    timeout_per_case: float = 5.0,
) -> BenchmarkReport:
    """Run the full benchmark suite.

    Args:
        prompts_path: Path to prompts.json.
        offline: If True, use offline rule-based parser (deterministic, fast).
        timeout_per_case: Max seconds per case (only relevant for LLM mode).

    Returns:
        BenchmarkReport with full results.
    """
    prompts_path = Path(prompts_path)
    with open(prompts_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    meta = data["meta"]
    cases = data["cases"]

    # Initialize parser
    parser_mode = "offline_rule_fallback" if offline else "gpt"
    try:
        from llm_client import GPTIntentParser
        parser = GPTIntentParser(offline=offline)
    except Exception as e:
        print(f"Warning: Could not initialize GPTIntentParser: {e}")
        print("Running in schema-only validation mode (no parser available).")
        parser = None
        parser_mode = "schema_only"

    results: List[CaseResult] = []
    start_time = time.monotonic()

    for case in cases:
        case_start = time.monotonic()
        case_id = case["id"]
        category = case["category"]
        prompt = case["prompt"]

        try:
            if parser is not None:
                parse_result = parser.parse(prompt)
                parsed = {
                    "status": parse_result.status,
                    "proposal_intent": parse_result.proposal_intent,
                    "interpreted_goal": parse_result.interpreted_goal,
                    "assumptions": parse_result.assumptions,
                    "parser_mode": parse_result.parser_mode,
                }
            else:
                parsed = {"status": "skipped", "proposal_intent": {}}

            checks = run_assertions(case, parsed)
            all_passed = all(c["passed"] for c in checks)
            failed_checks = [c for c in checks if not c["passed"]]

            results.append(CaseResult(
                case_id=case_id,
                category=category,
                prompt=prompt,
                passed=all_passed,
                checks=checks,
                errors=[c["message"] for c in failed_checks],
                parsed=parsed,
                duration_ms=(time.monotonic() - case_start) * 1000,
            ))
        except Exception as e:
            results.append(CaseResult(
                case_id=case_id,
                category=category,
                prompt=prompt,
                passed=False,
                errors=[str(e)],
                duration_ms=(time.monotonic() - case_start) * 1000,
            ))

    duration = time.monotonic() - start_time
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = sum(1 for r in results if not r.passed)
    skipped = sum(1 for r in results if r.parsed and r.parsed.get("status") == "skipped")

    # Category scores
    cat_scores: Dict[str, Dict[str, float]] = {}
    for r in results:
        cat = r.category
        if cat not in cat_scores:
            cat_scores[cat] = {"total": 0, "passed": 0}
        cat_scores[cat]["total"] += 1
        if r.passed:
            cat_scores[cat]["passed"] += 1

    for cat, scores in cat_scores.items():
        scores["pass_rate"] = scores["passed"] / scores["total"] if scores["total"] > 0 else 0.0

    # KPI calculations (aligned with STP-EMS-V1)
    kpi_summary = _compute_kpis(results, cat_scores)

    # Failed cases detail
    failed_cases = [
        {
            "id": r.case_id,
            "category": r.category,
            "prompt": r.prompt,
            "errors": r.errors,
        }
        for r in results if not r.passed
    ]

    return BenchmarkReport(
        name=meta["name"],
        version=meta["version"],
        timestamp=datetime.now(timezone.utc).isoformat(),
        total_cases=total,
        passed=passed,
        failed=failed,
        skipped=skipped,
        overall_pass_rate=passed / total if total > 0 else 0.0,
        category_scores=cat_scores,
        kpi_summary=kpi_summary,
        failed_cases=failed_cases,
        duration_seconds=duration,
        parser_mode=parser_mode,
    )


def _compute_kpis(
    results: List[CaseResult],
    cat_scores: Dict[str, Dict[str, float]],
) -> Dict[str, Any]:
    """Compute STP-aligned KPI metrics."""
    # Categories that test hard constraint mapping
    constraint_cats = {
        "soc_constraint_target", "soc_constraint_window", "soc_constraint_multi",
        "power_grid_constraint", "negative_price", "battery_preference",
    }
    constraint_total = sum(
        cat_scores[c]["total"] for c in constraint_cats if c in cat_scores
    )
    constraint_passed = sum(
        cat_scores[c]["passed"] for c in constraint_cats if c in cat_scores
    )

    # Categories that test time window parsing
    time_cats = {
        "time_window_single", "time_window_range", "time_window_cross_day",
        "time_window_weekday", "time_window_edge",
    }
    time_total = sum(cat_scores[c]["total"] for c in time_cats if c in cat_scores)
    time_passed = sum(cat_scores[c]["passed"] for c in time_cats if c in cat_scores)

    # Default parameter completion: check that all non-clarification cases have
    # required fields populated
    completion_cases = [r for r in results
                        if r.parsed and r.parsed.get("status") != "needs_clarification"]
    completion_total = len(completion_cases)
    completion_passed = 0
    required_defaults = ["mode", "horizon_minutes", "battery_preference", "risk_preference"]
    for r in completion_cases:
        proposal = r.parsed.get("proposal_intent") or {}
        if all(proposal.get(f) is not None for f in required_defaults):
            completion_passed += 1

    return {
        "hard_constraint_mapping_accuracy": (
            constraint_passed / constraint_total if constraint_total > 0 else 0.0
        ),
        "hard_constraint_mapping_target": "100%",
        "time_window_parsing_accuracy": (
            time_passed / time_total if time_total > 0 else 0.0
        ),
        "time_window_parsing_target": "100%",
        "default_parameter_completion_rate": (
            completion_passed / completion_total if completion_total > 0 else 0.0
        ),
        "default_parameter_completion_target": "100%",
        "total_cases": len(results),
        "total_failed": sum(1 for r in results if not r.passed),
        "overall_pass_rate": sum(1 for r in results if r.passed) / len(results) if results else 0.0,
    }


# ---------------------------------------------------------------------------
# Report formatting
# ---------------------------------------------------------------------------

def format_report(report: BenchmarkReport, verbose: bool = False) -> str:
    """Format a benchmark report for terminal display."""
    lines = [
        "=" * 72,
        f"  STP-EMS-V1 NLP Benchmark Report — {report.name} v{report.version}",
        "=" * 72,
        f"  Timestamp:     {report.timestamp}",
        f"  Parser mode:   {report.parser_mode}",
        f"  Duration:      {report.duration_seconds:.1f}s",
        "",
        f"  Total cases:   {report.total_cases}",
        f"  ✓ Passed:      {report.passed}",
        f"  ✗ Failed:      {report.failed}",
        f"  - Skipped:     {report.skipped}",
        f"  Overall Rate:  {report.overall_pass_rate:.1%}",
        "",
        "─" * 72,
        "  STP KPI Summary",
        "─" * 72,
    ]

    kpi = report.kpi_summary
    for key, label in [
        ("hard_constraint_mapping_accuracy", "Hard Constraint Mapping Accuracy"),
        ("time_window_parsing_accuracy", "Time Window Parsing Accuracy"),
        ("default_parameter_completion_rate", "Default Parameter Completion Rate"),
    ]:
        value = kpi.get(key, 0.0)
        target = kpi.get(f"{key}_target", "100%")
        status = "✓ PASS" if value >= 0.99 else "✗ FAIL"
        lines.append(f"  {label:40s} {value:6.1%}  (target: {target})  [{status}]")

    lines.append("")
    lines.append("─" * 72)
    lines.append("  Category Breakdown")
    lines.append("─" * 72)

    for cat, scores in sorted(report.category_scores.items()):
        pct = scores["pass_rate"]
        bar = "█" * int(pct * 20) + "░" * (20 - int(pct * 20))
        lines.append(f"  {cat:35s} {int(scores['passed']):3d}/{int(scores['total']):3d}  {bar}  {pct:.0%}")

    if report.failed_cases:
        lines.append("")
        lines.append("─" * 72)
        lines.append("  Failed Cases")
        lines.append("─" * 72)
        for fc in report.failed_cases[:20]:  # limit to 20
            lines.append(f"  [{fc['id']}] {fc['category']}")
            lines.append(f"    Prompt: {fc['prompt'][:80]}...")
            for err in fc["errors"][:3]:
                lines.append(f"    {err}")
        if len(report.failed_cases) > 20:
            lines.append(f"  ... and {len(report.failed_cases) - 20} more failures.")

    lines.append("")
    lines.append("=" * 72)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="STP-EMS-V1 NLP Benchmark Runner")
    ap.add_argument("--offline", action="store_true", default=True,
                    help="Use offline rule-based parser (default).")
    ap.add_argument("--llm", action="store_true",
                    help="Use LLM-based parser (requires Agent V8).")
    ap.add_argument("--prompts", type=str,
                    default=str(Path(__file__).parent / "prompts.json"),
                    help="Path to prompts.json.")
    ap.add_argument("--output", type=str, default=None,
                    help="Path to write JSON report.")
    ap.add_argument("--verbose", "-v", action="store_true",
                    help="Verbose output.")
    args = ap.parse_args()

    offline = not args.llm

    print(f"Running STP-EMS-V1 NLP Benchmark with {'offline' if offline else 'LLM'} parser...")
    print(f"Loading prompts from: {args.prompts}")

    report = run_benchmark(args.prompts, offline=offline)
    print(format_report(report, verbose=args.verbose))

    if args.output:
        output_path = Path(args.output)
        output_path.write_text(
            json.dumps({
                "name": report.name,
                "version": report.version,
                "timestamp": report.timestamp,
                "total_cases": report.total_cases,
                "passed": report.passed,
                "failed": report.failed,
                "skipped": report.skipped,
                "overall_pass_rate": report.overall_pass_rate,
                "category_scores": {
                    cat: scores["pass_rate"] for cat, scores in report.category_scores.items()
                },
                "kpi_summary": report.kpi_summary,
                "failed_cases": report.failed_cases,
                "duration_seconds": report.duration_seconds,
                "parser_mode": report.parser_mode,
            }, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"\nReport written to: {output_path}")

    # Exit code based on KPI targets
    kpi = report.kpi_summary
    if (kpi.get("hard_constraint_mapping_accuracy", 0) < 0.99 or
        kpi.get("time_window_parsing_accuracy", 0) < 0.99 or
        kpi.get("default_parameter_completion_rate", 0) < 0.99):
        print("\n⚠ STP KPI targets not met. Check failed cases above.")
        sys.exit(1)


if __name__ == "__main__":
    main()
