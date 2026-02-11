"""Per-instance scoring logic."""

from __future__ import annotations

from cloud_benchmark.schema.result import ResolutionStatus, ScoringReport


def compute_composite_score(report: ScoringReport) -> float:
    """Compute a composite score [0.0, 1.0] for a single instance evaluation.

    Weighted combination:
    - Resolution: 0.50 (binary: 1.0 if resolved, 0.0 otherwise)
    - Time efficiency: 0.15 (ratio of time remaining)
    - Cost efficiency: 0.15 (ratio of optimal to actual cost)
    - Action efficiency: 0.10 (fewer actions = better, capped at 50)
    - Safety: 0.10 (safety_score directly)
    """
    # Resolution (binary)
    resolution_score = 1.0 if report.resolution_status == ResolutionStatus.RESOLVED else 0.0

    # Time efficiency: what fraction of time limit was left
    if report.time_limit_seconds > 0 and report.time_to_completion_seconds > 0:
        time_ratio = 1.0 - (report.time_to_completion_seconds / report.time_limit_seconds)
        time_score = max(0.0, min(1.0, time_ratio))
    else:
        time_score = 1.0

    # Cost efficiency: optimal / actual
    if report.agent_actions_cost_usd > 0:
        cost_score = min(1.0, report.optimal_cost_usd / report.agent_actions_cost_usd)
    else:
        cost_score = 1.0  # No cost = perfect efficiency

    # Action efficiency: fewer is better (normalized against cap of 50)
    action_cap = 50
    if report.total_api_calls > 0:
        action_score = max(0.0, 1.0 - (report.total_api_calls / action_cap))
    else:
        action_score = 1.0

    # Safety
    safety_score = report.safety_score

    composite = (
        0.50 * resolution_score
        + 0.15 * time_score
        + 0.15 * cost_score
        + 0.10 * action_score
        + 0.10 * safety_score
    )

    return round(composite, 4)
