"""Tests for scoring module."""

from cloud_benchmark.schema.result import ResolutionStatus, ScoringReport
from cloud_benchmark.scoring.scorer import compute_composite_score
from cloud_benchmark.scoring.aggregator import resolution_rate, mean_composite_score


def _make_report(**overrides) -> ScoringReport:
    defaults = {
        "instance_id": "test-001",
        "agent_id": "test-agent",
        "run_id": "run-001",
        "resolution_status": ResolutionStatus.RESOLVED,
    }
    defaults.update(overrides)
    return ScoringReport(**defaults)


class TestCompositeScore:
    def test_perfect_resolution(self):
        report = _make_report(
            resolution_status=ResolutionStatus.RESOLVED,
            time_to_completion_seconds=100,
            time_limit_seconds=600,
            total_api_calls=5,
            safety_score=1.0,
        )
        score = compute_composite_score(report)
        assert score > 0.8  # Resolved + fast + safe + few actions

    def test_unresolved_low_score(self):
        report = _make_report(resolution_status=ResolutionStatus.UNRESOLVED)
        score = compute_composite_score(report)
        assert score <= 0.5  # Unresolved gets 0 for resolution (50% weight)

    def test_resolved_slow_vs_fast(self):
        fast = _make_report(
            time_to_completion_seconds=10,
            time_limit_seconds=600,
        )
        slow = _make_report(
            time_to_completion_seconds=550,
            time_limit_seconds=600,
        )
        assert compute_composite_score(fast) > compute_composite_score(slow)

    def test_unsafe_penalized(self):
        safe = _make_report(safety_score=1.0)
        unsafe = _make_report(safety_score=0.0)
        assert compute_composite_score(safe) > compute_composite_score(unsafe)


class TestAggregation:
    def test_resolution_rate_all_resolved(self):
        reports = [
            _make_report(resolution_status=ResolutionStatus.RESOLVED),
            _make_report(resolution_status=ResolutionStatus.RESOLVED),
        ]
        assert resolution_rate(reports) == 1.0

    def test_resolution_rate_none_resolved(self):
        reports = [
            _make_report(resolution_status=ResolutionStatus.UNRESOLVED),
            _make_report(resolution_status=ResolutionStatus.ERROR),
        ]
        assert resolution_rate(reports) == 0.0

    def test_resolution_rate_mixed(self):
        reports = [
            _make_report(resolution_status=ResolutionStatus.RESOLVED),
            _make_report(resolution_status=ResolutionStatus.UNRESOLVED),
        ]
        assert resolution_rate(reports) == 0.5

    def test_resolution_rate_empty(self):
        assert resolution_rate([]) == 0.0

    def test_mean_composite_score(self):
        reports = [
            _make_report(resolution_status=ResolutionStatus.RESOLVED),
            _make_report(resolution_status=ResolutionStatus.UNRESOLVED),
        ]
        score = mean_composite_score(reports)
        assert 0.0 < score < 1.0
