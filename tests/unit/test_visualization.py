"""Tests for HTML report generation."""

from datetime import UTC, datetime

import pytest

from cloud_benchmark.schema.result import (
    AggregateReport,
    CategoryStats,
    DifficultyStats,
    ResolutionStatus,
    ScoringReport,
)
from cloud_benchmark.schema.instance import Category, Difficulty
from cloud_benchmark.visualization.html_report import (
    generate_html_report,
    _svg_bar_chart,
    _status_color,
    _value_color,
)


def _make_report(
    instance_id: str,
    agent_id: str,
    run_id: str,
    status: ResolutionStatus = ResolutionStatus.RESOLVED,
    time: float = 100.0,
) -> ScoringReport:
    return ScoringReport(
        instance_id=instance_id,
        agent_id=agent_id,
        run_id=run_id,
        resolution_status=status,
        time_to_completion_seconds=time,
        time_limit_seconds=600.0,
    )


def _make_run(
    agent_id: str,
    run_id: str,
    reports: list[ScoringReport],
) -> AggregateReport:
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
        by_category=[
            CategoryStats(
                category=Category.DIAGNOSIS,
                total=len(reports),
                resolved=resolved,
                resolution_rate=resolved / len(reports) if reports else 0.0,
            )
        ],
    )


class TestHtmlReport:
    def test_single_run(self):
        """Generate a report for a single run."""
        run = _make_run(
            "test-agent",
            "run-1",
            [
                _make_report("inst-1", "test-agent", "run-1"),
                _make_report(
                    "inst-2", "test-agent", "run-1", ResolutionStatus.UNRESOLVED
                ),
            ],
        )

        html = generate_html_report([run])
        assert "<!DOCTYPE html>" in html
        assert "test-agent" in html
        assert "inst-1" in html
        assert "inst-2" in html

    def test_multi_run(self):
        """Generate a report comparing multiple runs."""
        run_a = _make_run(
            "agent-a",
            "run-a",
            [_make_report("inst-1", "agent-a", "run-a")],
        )
        run_b = _make_run(
            "agent-b",
            "run-b",
            [
                _make_report(
                    "inst-1", "agent-b", "run-b", ResolutionStatus.UNRESOLVED
                )
            ],
        )

        html = generate_html_report([run_a, run_b])
        assert "agent-a" in html
        assert "agent-b" in html

    def test_empty_data(self):
        """Empty runs should not crash."""
        html = generate_html_report([])
        assert "<!DOCTYPE html>" in html
        assert "No data available" in html


class TestSvgChart:
    def test_basic_chart(self):
        """SVG bar chart should generate valid SVG."""
        svg = _svg_bar_chart(["A", "B"], [0.8, 0.3])
        assert "<svg" in svg
        assert "</svg>" in svg
        assert "A" in svg
        assert "B" in svg

    def test_empty_chart(self):
        """Empty data should produce minimal SVG."""
        svg = _svg_bar_chart([], [])
        assert "<svg" in svg


class TestColorFunctions:
    def test_status_colors(self):
        """Each status should have a color."""
        assert _status_color(ResolutionStatus.RESOLVED).startswith("#")
        assert _status_color(ResolutionStatus.ERROR).startswith("#")

    def test_value_colors(self):
        """Value coloring: high=green, mid=yellow, low=red."""
        green = _value_color(0.9)
        yellow = _value_color(0.6)
        red = _value_color(0.2)
        assert green != yellow != red
