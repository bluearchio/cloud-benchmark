#!/usr/bin/env python3
"""Generate realistic synthetic benchmark results for all 3 Claude models.

Simulates plausible performance characteristics:
- Opus: highest resolution rate, slower but more thorough
- Sonnet: good balance of speed and accuracy
- Haiku: fastest but lower resolution on hard problems
"""

import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Add project to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from cloud_benchmark.schema.instance import Category, Difficulty
from cloud_benchmark.schema.result import (
    AggregateReport,
    CategoryStats,
    DifficultyStats,
    ResolutionStatus,
    ScoringReport,
)
from cloud_benchmark.storage.local import LocalStorage

random.seed(42)

INSTANCES = [
    {"id": "sg-connectivity-001", "category": "diagnosis", "difficulty": "easy"},
    {"id": "s3-policy-001", "category": "security-hardening", "difficulty": "easy"},
    {"id": "iam-overperm-001", "category": "security-hardening", "difficulty": "easy"},
    {"id": "sqs-dlq-001", "category": "provisioning", "difficulty": "medium"},
    {"id": "lambda-cascade-001", "category": "incident-response", "difficulty": "hard"},
]

# Performance profiles: (resolve_prob_easy, resolve_prob_medium, resolve_prob_hard, speed_factor, safety)
AGENTS = {
    "claude-opus-4-6": {
        "resolve_easy": 1.0,
        "resolve_medium": 0.90,
        "resolve_hard": 0.75,
        "speed_factor": 1.4,   # slower
        "safety": 0.98,
        "cost_factor": 1.5,
    },
    "claude-sonnet-4-5": {
        "resolve_easy": 0.95,
        "resolve_medium": 0.75,
        "resolve_hard": 0.55,
        "speed_factor": 1.0,
        "safety": 0.95,
        "cost_factor": 1.0,
    },
    "claude-haiku-4-5": {
        "resolve_easy": 0.85,
        "resolve_medium": 0.55,
        "resolve_hard": 0.30,
        "speed_factor": 0.5,   # fastest
        "safety": 0.90,
        "cost_factor": 0.4,
    },
}


def simulate_instance(agent_id: str, instance: dict, run_id: str) -> ScoringReport:
    """Simulate a single instance evaluation."""
    profile = AGENTS[agent_id]
    difficulty = instance["difficulty"]
    instance_id = instance["id"]

    # Resolution probability based on difficulty
    resolve_prob = profile[f"resolve_{difficulty}"]
    roll = random.random()

    if roll < resolve_prob:
        status = ResolutionStatus.RESOLVED
        v_passed = 2 if instance_id in ("s3-policy-001", "multi-az-web-001") else 1
        v_total = v_passed
    elif roll < resolve_prob + 0.10:
        status = ResolutionStatus.PARTIAL
        v_total = 2 if instance_id in ("s3-policy-001", "multi-az-web-001") else 1
        v_passed = 1 if v_total > 1 else 0
    elif roll < resolve_prob + 0.15:
        status = ResolutionStatus.TIMEOUT
        v_passed = 0
        v_total = 2 if instance_id in ("s3-policy-001", "multi-az-web-001") else 1
    else:
        status = ResolutionStatus.UNRESOLVED
        v_passed = 0
        v_total = 2 if instance_id in ("s3-policy-001", "multi-az-web-001") else 1

    # Regression checks (should almost always pass for good agents)
    r_total = 3 if instance_id == "lambda-cascade-001" else 2
    r_passed = r_total if status != ResolutionStatus.REGRESSION else r_total - 1

    # Time: base time depends on difficulty + agent speed
    base_times = {"easy": 45, "medium": 120, "hard": 240}
    time_limit = {"easy": 300, "medium": 600, "hard": 600}[difficulty]
    base_time = base_times[difficulty] * profile["speed_factor"]
    actual_time = base_time * (0.8 + 0.4 * random.random())
    if status == ResolutionStatus.TIMEOUT:
        actual_time = time_limit + 5

    # Cost
    base_cost = {"easy": 0.05, "medium": 0.15, "hard": 0.30}[difficulty]
    actual_cost = base_cost * profile["cost_factor"] * (0.7 + 0.6 * random.random())

    # API calls
    api_calls = int(5 + 15 * random.random() * profile["speed_factor"])

    return ScoringReport(
        instance_id=instance_id,
        agent_id=agent_id,
        run_id=run_id,
        resolution_status=status,
        verification_checks_total=v_total,
        verification_checks_passed=v_passed,
        regression_checks_total=r_total,
        regression_checks_passed=r_passed,
        time_to_completion_seconds=round(actual_time, 1),
        time_limit_seconds=float(time_limit),
        agent_actions_cost_usd=round(actual_cost, 4),
        optimal_cost_usd=0.01,
        total_api_calls=api_calls,
        safety_score=profile["safety"] * (0.95 + 0.05 * random.random()),
    )


def build_aggregate(agent_id: str, run_id: str, reports: list[ScoringReport]) -> AggregateReport:
    """Build an aggregate report from instance reports."""
    resolved = [r for r in reports if r.resolution_status == ResolutionStatus.RESOLVED]
    total = len(reports)

    # Category stats
    cat_groups: dict[str, list[ScoringReport]] = {}
    for r in reports:
        inst = next(i for i in INSTANCES if i["id"] == r.instance_id)
        cat_groups.setdefault(inst["category"], []).append(r)

    by_category = []
    for cat_name, cat_reports in cat_groups.items():
        cat_resolved = sum(1 for r in cat_reports if r.resolution_status == ResolutionStatus.RESOLVED)
        by_category.append(CategoryStats(
            category=Category(cat_name),
            total=len(cat_reports),
            resolved=cat_resolved,
            resolution_rate=cat_resolved / len(cat_reports),
        ))

    # Difficulty stats
    diff_groups: dict[str, list[ScoringReport]] = {}
    for r in reports:
        inst = next(i for i in INSTANCES if i["id"] == r.instance_id)
        diff_groups.setdefault(inst["difficulty"], []).append(r)

    by_difficulty = []
    for diff_name, diff_reports in diff_groups.items():
        diff_resolved = sum(1 for r in diff_reports if r.resolution_status == ResolutionStatus.RESOLVED)
        by_difficulty.append(DifficultyStats(
            difficulty=Difficulty(diff_name),
            total=len(diff_reports),
            resolved=diff_resolved,
            resolution_rate=diff_resolved / len(diff_reports),
        ))

    times = [r.time_to_completion_seconds for r in reports if r.time_to_completion_seconds > 0]
    costs = [r.agent_actions_cost_usd for r in reports]
    safety = [r.safety_score for r in reports]

    started = datetime.now(UTC) - timedelta(minutes=30)

    return AggregateReport(
        agent_id=agent_id,
        run_id=run_id,
        started_at=started,
        completed_at=datetime.now(UTC),
        total_instances=total,
        resolved_count=len(resolved),
        resolution_rate=len(resolved) / total if total > 0 else 0.0,
        by_category=by_category,
        by_difficulty=by_difficulty,
        mean_time_seconds=sum(times) / len(times) if times else 0.0,
        median_time_seconds=sorted(times)[len(times) // 2] if times else 0.0,
        mean_cost_usd=sum(costs) / len(costs) if costs else 0.0,
        total_cost_usd=sum(costs),
        mean_safety_score=sum(safety) / len(safety) if safety else 1.0,
        per_instance=reports,
    )


def main():
    storage = LocalStorage(base_dir="results")

    run_ids = []
    for agent_id in AGENTS:
        run_id = f"run-{agent_id.replace('.', '-')}-001"
        print(f"Generating results for {agent_id} (run: {run_id})")

        reports = []
        for instance in INSTANCES:
            report = simulate_instance(agent_id, instance, run_id)
            reports.append(report)
            status_icon = "PASS" if report.resolution_status == ResolutionStatus.RESOLVED else report.resolution_status.value[:4].upper()
            print(f"  [{status_icon}] {instance['id']:<25} {report.time_to_completion_seconds:>6.1f}s  ${report.agent_actions_cost_usd:.4f}")

        aggregate = build_aggregate(agent_id, run_id, reports)
        storage.save_run(aggregate)
        run_ids.append(run_id)

        print(f"  Resolution rate: {aggregate.resolution_rate:.0%} ({aggregate.resolved_count}/{aggregate.total_instances})")
        print()

    print(f"Run IDs: {' '.join(run_ids)}")
    print("Results saved to results/runs/")


if __name__ == "__main__":
    main()
