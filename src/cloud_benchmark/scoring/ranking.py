"""Bradley-Terry tournament ranking for agent comparison.

Implements the MM algorithm (Hunter 2004) for maximum likelihood estimation
of agent strengths from pairwise comparisons. Pure Python, no external deps.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict

from cloud_benchmark.schema.result import (
    AggregateReport,
    RankedAgent,
    ResolutionStatus,
    ScoringReport,
    TournamentResult,
)
from cloud_benchmark.scoring.scorer import compute_composite_score


def compute_pairwise_wins(
    runs: list[AggregateReport],
) -> dict[str, dict[str, int]]:
    """Compute pairwise win counts between agents.

    For each instance that two agents both attempted, the agent with the better
    outcome wins. Resolution status is compared first (resolved > partial >
    unresolved > etc.), then composite score as tiebreaker.
    """
    # Group reports by agent
    agent_reports: dict[str, dict[str, ScoringReport]] = {}
    for run in runs:
        agent_id = run.agent_id
        agent_reports[agent_id] = {r.instance_id: r for r in run.per_instance}

    agents = list(agent_reports.keys())
    wins: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    # Status priority (higher = better)
    status_priority = {
        ResolutionStatus.RESOLVED: 6,
        ResolutionStatus.PARTIAL: 5,
        ResolutionStatus.UNRESOLVED: 4,
        ResolutionStatus.TIMEOUT: 3,
        ResolutionStatus.REGRESSION: 2,
        ResolutionStatus.ERROR: 1,
        ResolutionStatus.INVALID: 0,
    }

    for i, agent_a in enumerate(agents):
        for agent_b in agents[i + 1 :]:
            # Find instances both agents attempted
            common = set(agent_reports[agent_a].keys()) & set(
                agent_reports[agent_b].keys()
            )
            for instance_id in common:
                report_a = agent_reports[agent_a][instance_id]
                report_b = agent_reports[agent_b][instance_id]

                pri_a = status_priority.get(report_a.resolution_status, 0)
                pri_b = status_priority.get(report_b.resolution_status, 0)

                if pri_a > pri_b:
                    wins[agent_a][agent_b] += 1
                elif pri_b > pri_a:
                    wins[agent_b][agent_a] += 1
                else:
                    # Tiebreak on composite score
                    score_a = compute_composite_score(report_a)
                    score_b = compute_composite_score(report_b)
                    if score_a > score_b:
                        wins[agent_a][agent_b] += 1
                    elif score_b > score_a:
                        wins[agent_b][agent_a] += 1
                    # True tie: no win recorded

    # Convert nested defaultdicts to regular dicts
    return {a: dict(b_wins) for a, b_wins in wins.items()}


def fit_bradley_terry(
    wins: dict[str, dict[str, int]],
    max_iterations: int = 100,
    tolerance: float = 1e-6,
) -> dict[str, float]:
    """Fit Bradley-Terry model using the MM algorithm (Hunter 2004).

    Returns a dict mapping agent_id -> strength parameter (normalized so
    the geometric mean is 1.0).
    """
    # Collect all agents
    agents: set[str] = set()
    for a, opponents in wins.items():
        agents.add(a)
        for b in opponents:
            agents.add(b)

    if len(agents) <= 1:
        return {a: 1.0 for a in agents}

    agent_list = sorted(agents)
    n = len(agent_list)

    # Initialize strengths uniformly
    strength = {a: 1.0 for a in agent_list}

    # Precompute total wins for each agent
    total_wins: dict[str, int] = defaultdict(int)
    for a, opponents in wins.items():
        for b, count in opponents.items():
            total_wins[a] += count

    # Precompute total matchups between each pair
    matchups: dict[tuple[str, str], int] = {}
    for a in agent_list:
        for b in agent_list:
            if a != b:
                w_ab = wins.get(a, {}).get(b, 0)
                w_ba = wins.get(b, {}).get(a, 0)
                matchups[(a, b)] = w_ab + w_ba

    # MM iterations
    for iteration in range(max_iterations):
        new_strength = {}
        max_delta = 0.0

        for a in agent_list:
            w_a = total_wins[a]
            if w_a == 0:
                new_strength[a] = strength[a]
                continue

            denominator = 0.0
            for b in agent_list:
                if a == b:
                    continue
                n_ab = matchups.get((a, b), 0)
                if n_ab > 0:
                    denominator += n_ab / (strength[a] + strength[b])

            if denominator > 0:
                new_strength[a] = w_a / denominator
            else:
                new_strength[a] = strength[a]

            delta = abs(new_strength[a] - strength[a])
            if delta > max_delta:
                max_delta = delta

        # Normalize: geometric mean = 1.0
        log_mean = sum(math.log(max(s, 1e-10)) for s in new_strength.values()) / n
        for a in agent_list:
            new_strength[a] = new_strength[a] / math.exp(log_mean)

        strength = new_strength

        if max_delta < tolerance:
            break

    return strength


def bootstrap_confidence_intervals(
    runs: list[AggregateReport],
    n_samples: int = 1000,
    confidence: float = 0.95,
    seed: int | None = None,
) -> dict[str, tuple[float, float]]:
    """Compute bootstrap confidence intervals for BT strengths.

    Resamples instances with replacement, refits BT model, and computes
    percentile-based confidence intervals.
    """
    rng = random.Random(seed)

    # Collect all instance IDs across all runs
    all_instance_ids: set[str] = set()
    for run in runs:
        for r in run.per_instance:
            all_instance_ids.add(r.instance_id)

    instance_ids = sorted(all_instance_ids)
    if not instance_ids:
        return {}

    # Collect bootstrap samples of strengths
    strength_samples: dict[str, list[float]] = defaultdict(list)

    for _ in range(n_samples):
        # Resample instance IDs with replacement
        sampled_ids = set(rng.choices(instance_ids, k=len(instance_ids)))

        # Filter runs to only include sampled instances
        filtered_runs = []
        for run in runs:
            filtered = AggregateReport(
                agent_id=run.agent_id,
                run_id=run.run_id,
                started_at=run.started_at,
                per_instance=[
                    r for r in run.per_instance if r.instance_id in sampled_ids
                ],
            )
            if filtered.per_instance:
                filtered_runs.append(filtered)

        if len(filtered_runs) < 2:
            continue

        wins = compute_pairwise_wins(filtered_runs)
        strengths = fit_bradley_terry(wins)

        for agent_id, s in strengths.items():
            strength_samples[agent_id].append(s)

    # Compute percentile CIs
    alpha = (1 - confidence) / 2
    intervals: dict[str, tuple[float, float]] = {}

    for agent_id, samples in strength_samples.items():
        if not samples:
            intervals[agent_id] = (0.0, 0.0)
            continue
        samples.sort()
        lo_idx = max(0, int(alpha * len(samples)))
        hi_idx = min(len(samples) - 1, int((1 - alpha) * len(samples)))
        intervals[agent_id] = (samples[lo_idx], samples[hi_idx])

    return intervals


def rank_agents(
    runs: list[AggregateReport],
    tournament_id: str,
    bootstrap_samples: int = 1000,
    seed: int | None = None,
) -> TournamentResult:
    """Full ranking pipeline: pairwise wins -> BT fit -> bootstrap CIs -> rankings."""
    wins = compute_pairwise_wins(runs)
    strengths = fit_bradley_terry(wins)

    if bootstrap_samples > 0 and len(runs) >= 2:
        intervals = bootstrap_confidence_intervals(
            runs, n_samples=bootstrap_samples, seed=seed
        )
    else:
        intervals = {a: (s, s) for a, s in strengths.items()}

    # Build agent stats from runs
    agent_stats: dict[str, AggregateReport] = {run.agent_id: run for run in runs}

    # Sort by strength descending
    sorted_agents = sorted(strengths.items(), key=lambda x: x[1], reverse=True)

    rankings = []
    for rank, (agent_id, bt_strength) in enumerate(sorted_agents, 1):
        ci = intervals.get(agent_id, (bt_strength, bt_strength))
        run = agent_stats.get(agent_id)

        rankings.append(
            RankedAgent(
                agent_id=agent_id,
                rank=rank,
                bt_strength=round(bt_strength, 4),
                bt_confidence_lower=round(ci[0], 4),
                bt_confidence_upper=round(ci[1], 4),
                resolution_rate=run.resolution_rate if run else 0.0,
                mean_cost_usd=run.mean_cost_usd if run else 0.0,
                mean_safety_score=run.mean_safety_score if run else 1.0,
            )
        )

    return TournamentResult(
        tournament_id=tournament_id,
        run_ids=[run.run_id for run in runs],
        rankings=rankings,
        pairwise_wins=wins,
        bootstrap_samples=bootstrap_samples,
    )
