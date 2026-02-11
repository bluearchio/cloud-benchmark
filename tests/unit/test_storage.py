"""Tests for local filesystem storage."""

import json
from datetime import UTC, datetime

import pytest

from cloud_benchmark.schema.result import (
    AggregateReport,
    RankedAgent,
    ResolutionStatus,
    ScoringReport,
    TournamentResult,
)
from cloud_benchmark.storage.local import LocalStorage


def _make_scoring_report(**overrides) -> ScoringReport:
    defaults = {
        "instance_id": "test-instance-001",
        "agent_id": "test-agent",
        "run_id": "run-001",
        "resolution_status": ResolutionStatus.RESOLVED,
        "timestamp": datetime.now(UTC),
    }
    defaults.update(overrides)
    return ScoringReport(**defaults)


def _make_aggregate_report(**overrides) -> AggregateReport:
    defaults = {
        "agent_id": "test-agent",
        "run_id": "run-001",
        "started_at": datetime.now(UTC),
        "total_instances": 2,
        "resolved_count": 1,
        "resolution_rate": 0.5,
        "per_instance": [
            _make_scoring_report(instance_id="inst-a"),
            _make_scoring_report(
                instance_id="inst-b",
                resolution_status=ResolutionStatus.UNRESOLVED,
            ),
        ],
    }
    defaults.update(overrides)
    return AggregateReport(**defaults)


def _make_tournament(**overrides) -> TournamentResult:
    defaults = {
        "tournament_id": "tourney-001",
        "timestamp": datetime.now(UTC),
        "run_ids": ["run-001", "run-002"],
        "rankings": [
            RankedAgent(
                agent_id="agent-alpha",
                rank=1,
                bt_strength=1.5,
                resolution_rate=0.8,
            ),
            RankedAgent(
                agent_id="agent-beta",
                rank=2,
                bt_strength=0.5,
                resolution_rate=0.4,
            ),
        ],
        "pairwise_wins": {
            "agent-alpha": {"agent-beta": 3},
            "agent-beta": {"agent-alpha": 1},
        },
        "bootstrap_samples": 1000,
    }
    defaults.update(overrides)
    return TournamentResult(**defaults)


class TestLocalStorage:
    def test_save_and_load_run(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        report = _make_aggregate_report()

        storage.save_run(report)
        loaded = storage.load_run(report.run_id)

        assert loaded is not None
        assert loaded.run_id == report.run_id
        assert loaded.agent_id == report.agent_id
        assert loaded.total_instances == report.total_instances
        assert loaded.resolved_count == report.resolved_count
        assert loaded.resolution_rate == report.resolution_rate
        assert len(loaded.per_instance) == 2
        assert loaded.per_instance[0].instance_id == "inst-a"
        assert loaded.per_instance[0].resolution_status == ResolutionStatus.RESOLVED
        assert loaded.per_instance[1].instance_id == "inst-b"
        assert loaded.per_instance[1].resolution_status == ResolutionStatus.UNRESOLVED

    def test_load_nonexistent_run(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        result = storage.load_run("does-not-exist")
        assert result is None

    def test_list_runs(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        report_a = _make_aggregate_report(
            run_id="run-aaa",
            agent_id="agent-one",
            total_instances=3,
            resolved_count=2,
            resolution_rate=0.667,
        )
        report_b = _make_aggregate_report(
            run_id="run-bbb",
            agent_id="agent-two",
            total_instances=5,
            resolved_count=5,
            resolution_rate=1.0,
        )
        storage.save_run(report_a)
        storage.save_run(report_b)

        runs = storage.list_runs()

        assert len(runs) == 2
        run_ids = {r["run_id"] for r in runs}
        assert run_ids == {"run-aaa", "run-bbb"}

        for run in runs:
            assert "agent_id" in run
            assert "total_instances" in run
            assert "resolved_count" in run
            assert "resolution_rate" in run
            assert "started_at" in run

    def test_list_runs_empty(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        runs = storage.list_runs()
        assert runs == []

    def test_save_and_load_tournament(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        tournament = _make_tournament()

        storage.save_tournament(tournament)
        loaded = storage.load_tournament(tournament.tournament_id)

        assert loaded is not None
        assert loaded.tournament_id == tournament.tournament_id
        assert loaded.run_ids == ["run-001", "run-002"]
        assert loaded.bootstrap_samples == 1000
        assert len(loaded.rankings) == 2
        assert loaded.rankings[0].agent_id == "agent-alpha"
        assert loaded.rankings[0].rank == 1
        assert loaded.rankings[0].bt_strength == 1.5
        assert loaded.rankings[1].agent_id == "agent-beta"
        assert loaded.rankings[1].rank == 2
        assert loaded.pairwise_wins == {
            "agent-alpha": {"agent-beta": 3},
            "agent-beta": {"agent-alpha": 1},
        }

    def test_load_nonexistent_tournament(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        result = storage.load_tournament("does-not-exist")
        assert result is None

    def test_list_tournaments(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        tourney_a = _make_tournament(
            tournament_id="tourney-aaa",
            run_ids=["r1"],
        )
        tourney_b = _make_tournament(
            tournament_id="tourney-bbb",
            run_ids=["r2", "r3"],
        )
        storage.save_tournament(tourney_a)
        storage.save_tournament(tourney_b)

        tournaments = storage.list_tournaments()

        assert len(tournaments) == 2
        tournament_ids = {t["tournament_id"] for t in tournaments}
        assert tournament_ids == {"tourney-aaa", "tourney-bbb"}

        for t in tournaments:
            assert "timestamp" in t
            assert "run_ids" in t
            assert "agent_count" in t

    def test_save_run_creates_directories(self, tmp_path):
        nested_base = tmp_path / "deep" / "nested" / "results"
        storage = LocalStorage(base_dir=nested_base)
        report = _make_aggregate_report(run_id="run-dirs")

        run_dir = storage.save_run(report)

        assert run_dir.exists()
        assert (run_dir / "results.json").exists()
        assert (run_dir / "instance_results.jsonl").exists()

    def test_instance_results_jsonl(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        report = _make_aggregate_report(run_id="run-jsonl")

        storage.save_run(report)

        jsonl_path = tmp_path / "runs" / "run-jsonl" / "instance_results.jsonl"
        assert jsonl_path.exists()

        lines = jsonl_path.read_text().strip().splitlines()
        assert len(lines) == 2

        first = json.loads(lines[0])
        assert first["instance_id"] == "inst-a"
        assert first["resolution_status"] == "resolved"

        second = json.loads(lines[1])
        assert second["instance_id"] == "inst-b"
        assert second["resolution_status"] == "unresolved"

    def test_save_instance_log_text(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        log_content = "line 1\nline 2\nline 3\n"

        path = storage.save_instance_log(
            run_id="run-log",
            instance_id="inst-001",
            log_name="agent_output",
            content=log_content,
        )

        assert path.exists()
        assert path.suffix == ".log"
        assert path.read_text() == log_content
        assert "logs" in str(path)
        assert "inst-001" in str(path)

    def test_save_instance_log_json(self, tmp_path):
        storage = LocalStorage(base_dir=tmp_path)
        log_content = {
            "actions": [
                {"type": "api_call", "service": "s3", "method": "PutBucketPolicy"},
            ],
            "total_calls": 1,
        }

        path = storage.save_instance_log(
            run_id="run-log",
            instance_id="inst-002",
            log_name="agent_trace",
            content=log_content,
        )

        assert path.exists()
        assert path.suffix == ".json"
        loaded = json.loads(path.read_text())
        assert loaded["total_calls"] == 1
        assert loaded["actions"][0]["service"] == "s3"
