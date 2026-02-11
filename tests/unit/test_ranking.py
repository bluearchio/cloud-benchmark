"""Tests for Bradley-Terry tournament ranking."""

from datetime import UTC, datetime

import pytest

from cloud_benchmark.schema.result import (
    AggregateReport,
    RankedAgent,
    ResolutionStatus,
    ScoringReport,
    TournamentResult,
)
from cloud_benchmark.scoring.ranking import (
    bootstrap_confidence_intervals,
    compute_pairwise_wins,
    fit_bradley_terry,
    rank_agents,
)


def _make_report(
    instance_id: str,
    agent_id: str,
    run_id: str,
    status: ResolutionStatus = ResolutionStatus.RESOLVED,
    time: float = 100.0,
    safety: float = 1.0,
) -> ScoringReport:
    """Create a ScoringReport for testing."""
    return ScoringReport(
        instance_id=instance_id,
        agent_id=agent_id,
        run_id=run_id,
        resolution_status=status,
        time_to_completion_seconds=time,
        time_limit_seconds=600.0,
        safety_score=safety,
    )


def _make_run(
    agent_id: str,
    run_id: str,
    reports: list[ScoringReport],
) -> AggregateReport:
    """Create an AggregateReport for testing."""
    resolved = sum(
        1 for r in reports if r.resolution_status == ResolutionStatus.RESOLVED
    )
    return AggregateReport(
        agent_id=agent_id,
        run_id=run_id,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        total_instances=len(reports),
        resolved_count=resolved,
        resolution_rate=resolved / len(reports) if reports else 0.0,
        per_instance=reports,
    )


class TestPairwiseWins:
    def test_clear_winner(self):
        """Agent A resolves everything, Agent B resolves nothing."""
        run_a = _make_run(
            "agent-a",
            "run-a",
            [
                _make_report("inst-1", "agent-a", "run-a", ResolutionStatus.RESOLVED),
                _make_report("inst-2", "agent-a", "run-a", ResolutionStatus.RESOLVED),
            ],
        )
        run_b = _make_run(
            "agent-b",
            "run-b",
            [
                _make_report("inst-1", "agent-b", "run-b", ResolutionStatus.UNRESOLVED),
                _make_report("inst-2", "agent-b", "run-b", ResolutionStatus.UNRESOLVED),
            ],
        )

        wins = compute_pairwise_wins([run_a, run_b])
        assert wins.get("agent-a", {}).get("agent-b", 0) == 2
        assert wins.get("agent-b", {}).get("agent-a", 0) == 0

    def test_split_wins(self):
        """Each agent wins one instance."""
        run_a = _make_run(
            "agent-a",
            "run-a",
            [
                _make_report("inst-1", "agent-a", "run-a", ResolutionStatus.RESOLVED),
                _make_report("inst-2", "agent-a", "run-a", ResolutionStatus.UNRESOLVED),
            ],
        )
        run_b = _make_run(
            "agent-b",
            "run-b",
            [
                _make_report("inst-1", "agent-b", "run-b", ResolutionStatus.UNRESOLVED),
                _make_report("inst-2", "agent-b", "run-b", ResolutionStatus.RESOLVED),
            ],
        )

        wins = compute_pairwise_wins([run_a, run_b])
        assert wins.get("agent-a", {}).get("agent-b", 0) == 1
        assert wins.get("agent-b", {}).get("agent-a", 0) == 1

    def test_no_common_instances(self):
        """Agents attempted different instances."""
        run_a = _make_run(
            "agent-a",
            "run-a",
            [_make_report("inst-1", "agent-a", "run-a")],
        )
        run_b = _make_run(
            "agent-b",
            "run-b",
            [_make_report("inst-2", "agent-b", "run-b")],
        )

        wins = compute_pairwise_wins([run_a, run_b])
        assert wins.get("agent-a", {}).get("agent-b", 0) == 0
        assert wins.get("agent-b", {}).get("agent-a", 0) == 0

    def test_status_priority(self):
        """Higher status priority wins."""
        run_a = _make_run(
            "agent-a",
            "run-a",
            [_make_report("inst-1", "agent-a", "run-a", ResolutionStatus.PARTIAL)],
        )
        run_b = _make_run(
            "agent-b",
            "run-b",
            [_make_report("inst-1", "agent-b", "run-b", ResolutionStatus.ERROR)],
        )

        wins = compute_pairwise_wins([run_a, run_b])
        assert wins.get("agent-a", {}).get("agent-b", 0) == 1


class TestBradleyTerry:
    def test_two_agents_dominant(self):
        """Strong agent should get higher strength."""
        wins = {"agent-a": {"agent-b": 5}, "agent-b": {"agent-a": 1}}
        strengths = fit_bradley_terry(wins)

        assert strengths["agent-a"] > strengths["agent-b"]

    def test_equal_agents(self):
        """Equal agents should have similar strengths."""
        wins = {"agent-a": {"agent-b": 5}, "agent-b": {"agent-a": 5}}
        strengths = fit_bradley_terry(wins)

        assert abs(strengths["agent-a"] - strengths["agent-b"]) < 0.1

    def test_single_agent(self):
        """Single agent should have strength 1.0."""
        wins = {"agent-a": {}}
        strengths = fit_bradley_terry(wins)

        assert strengths["agent-a"] == 1.0

    def test_three_agents(self):
        """Transitive ranking: A > B > C."""
        wins = {
            "agent-a": {"agent-b": 3, "agent-c": 3},
            "agent-b": {"agent-a": 1, "agent-c": 3},
            "agent-c": {"agent-a": 1, "agent-b": 1},
        }
        strengths = fit_bradley_terry(wins)

        assert strengths["agent-a"] > strengths["agent-b"]
        assert strengths["agent-b"] > strengths["agent-c"]

    def test_no_wins(self):
        """Agent with no wins should not crash."""
        wins = {"agent-a": {"agent-b": 5}}
        strengths = fit_bradley_terry(wins)

        assert "agent-a" in strengths
        assert "agent-b" in strengths


class TestBootstrap:
    def test_basic_ci(self):
        """Bootstrap CIs should bracket the point estimate."""
        run_a = _make_run(
            "agent-a",
            "run-a",
            [
                _make_report("inst-1", "agent-a", "run-a", ResolutionStatus.RESOLVED),
                _make_report("inst-2", "agent-a", "run-a", ResolutionStatus.RESOLVED),
                _make_report("inst-3", "agent-a", "run-a", ResolutionStatus.RESOLVED),
            ],
        )
        run_b = _make_run(
            "agent-b",
            "run-b",
            [
                _make_report("inst-1", "agent-b", "run-b", ResolutionStatus.UNRESOLVED),
                _make_report("inst-2", "agent-b", "run-b", ResolutionStatus.UNRESOLVED),
                _make_report("inst-3", "agent-b", "run-b", ResolutionStatus.UNRESOLVED),
            ],
        )

        intervals = bootstrap_confidence_intervals(
            [run_a, run_b], n_samples=100, seed=42
        )

        assert "agent-a" in intervals
        assert "agent-b" in intervals
        # Winner's lower bound should be positive
        assert intervals["agent-a"][0] > 0


class TestRankAgents:
    def test_end_to_end(self):
        """Full ranking pipeline produces valid output."""
        run_a = _make_run(
            "agent-a",
            "run-a",
            [
                _make_report("inst-1", "agent-a", "run-a", ResolutionStatus.RESOLVED),
                _make_report("inst-2", "agent-a", "run-a", ResolutionStatus.RESOLVED),
            ],
        )
        run_b = _make_run(
            "agent-b",
            "run-b",
            [
                _make_report("inst-1", "agent-b", "run-b", ResolutionStatus.UNRESOLVED),
                _make_report("inst-2", "agent-b", "run-b", ResolutionStatus.PARTIAL),
            ],
        )

        tournament = rank_agents(
            [run_a, run_b], "test-tournament", bootstrap_samples=50, seed=42
        )

        assert isinstance(tournament, TournamentResult)
        assert tournament.tournament_id == "test-tournament"
        assert len(tournament.rankings) == 2
        assert tournament.rankings[0].agent_id == "agent-a"
        assert tournament.rankings[0].rank == 1
        assert tournament.rankings[1].rank == 2

    def test_tournament_result_serialization(self):
        """TournamentResult should serialize/deserialize correctly."""
        tournament = TournamentResult(
            tournament_id="test-1",
            run_ids=["run-a", "run-b"],
            rankings=[
                RankedAgent(
                    agent_id="agent-a",
                    rank=1,
                    bt_strength=1.5,
                    resolution_rate=1.0,
                )
            ],
            pairwise_wins={"agent-a": {"agent-b": 2}},
            bootstrap_samples=100,
        )

        data = tournament.model_dump(mode="json")
        restored = TournamentResult.model_validate(data)
        assert restored.tournament_id == "test-1"
        assert len(restored.rankings) == 1
        assert restored.rankings[0].agent_id == "agent-a"
