"""Cross-instance result aggregation."""

from __future__ import annotations

from statistics import median

from cloud_benchmark.schema.result import ResolutionStatus, ScoringReport
from cloud_benchmark.scoring.scorer import compute_composite_score


def resolution_rate(reports: list[ScoringReport]) -> float:
    """Compute the resolution rate (primary benchmark metric)."""
    if not reports:
        return 0.0
    resolved = sum(1 for r in reports if r.resolution_status == ResolutionStatus.RESOLVED)
    return resolved / len(reports)


def mean_composite_score(reports: list[ScoringReport]) -> float:
    """Compute mean composite score across instances."""
    if not reports:
        return 0.0
    scores = [compute_composite_score(r) for r in reports]
    return sum(scores) / len(scores)


def format_summary(reports: list[ScoringReport], agent_id: str) -> str:
    """Format a human-readable summary of evaluation results."""
    total = len(reports)
    resolved = sum(1 for r in reports if r.resolution_status == ResolutionStatus.RESOLVED)
    partial = sum(1 for r in reports if r.resolution_status == ResolutionStatus.PARTIAL)
    unresolved = sum(1 for r in reports if r.resolution_status == ResolutionStatus.UNRESOLVED)
    errors = sum(1 for r in reports if r.resolution_status == ResolutionStatus.ERROR)
    timeouts = sum(1 for r in reports if r.resolution_status == ResolutionStatus.TIMEOUT)
    regressions = sum(1 for r in reports if r.resolution_status == ResolutionStatus.REGRESSION)

    rate = resolved / total if total > 0 else 0.0
    times = [r.time_to_completion_seconds for r in reports if r.time_to_completion_seconds > 0]
    mean_time = sum(times) / len(times) if times else 0.0
    med_time = median(times) if times else 0.0

    lines = [
        f"Agent: {agent_id}",
        f"Instances: {total}",
        f"",
        f"Resolution Rate: {rate:.1%} ({resolved}/{total})",
        f"  Resolved:   {resolved}",
        f"  Partial:    {partial}",
        f"  Unresolved: {unresolved}",
        f"  Regression: {regressions}",
        f"  Timeout:    {timeouts}",
        f"  Error:      {errors}",
        f"",
        f"Time: mean={mean_time:.1f}s, median={med_time:.1f}s",
        f"Mean Composite Score: {mean_composite_score(reports):.3f}",
        f"",
        f"Per-Instance Results:",
    ]

    for r in reports:
        status_icon = {
            ResolutionStatus.RESOLVED: "PASS",
            ResolutionStatus.PARTIAL: "PART",
            ResolutionStatus.UNRESOLVED: "FAIL",
            ResolutionStatus.ERROR: "ERR ",
            ResolutionStatus.TIMEOUT: "TIME",
            ResolutionStatus.REGRESSION: "REGR",
            ResolutionStatus.INVALID: "INV ",
        }.get(r.resolution_status, "????")

        lines.append(
            f"  [{status_icon}] {r.instance_id:<30} "
            f"v={r.verification_checks_passed}/{r.verification_checks_total} "
            f"r={r.regression_checks_passed}/{r.regression_checks_total} "
            f"t={r.time_to_completion_seconds:.1f}s"
        )

    return "\n".join(lines)
