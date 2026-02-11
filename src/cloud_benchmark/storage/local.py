"""Local filesystem storage for evaluation results."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import structlog

from cloud_benchmark.schema.result import AggregateReport, ScoringReport, TournamentResult

logger = structlog.get_logger()


class LocalStorage:
    """Stores evaluation results as JSONL files on the local filesystem."""

    def __init__(self, base_dir: str | Path = "results"):
        self.base_dir = Path(base_dir)

    def save_run(self, report: AggregateReport) -> Path:
        """Save an aggregate run report."""
        run_dir = self.base_dir / "runs" / report.run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        # Save aggregate report
        results_path = run_dir / "results.json"
        with open(results_path, "w") as f:
            # Exclude per_instance from aggregate (they're in instance_results.jsonl)
            data = report.model_dump(mode="json", exclude={"per_instance"})
            json.dump(data, f, indent=2, default=str)

        # Save per-instance results as JSONL
        instance_results_path = run_dir / "instance_results.jsonl"
        with open(instance_results_path, "w") as f:
            for instance_report in report.per_instance:
                line = instance_report.model_dump_json()
                f.write(line + "\n")

        logger.info("storage.save_run", run_id=report.run_id, path=str(run_dir))
        return run_dir

    def save_instance_log(
        self,
        run_id: str,
        instance_id: str,
        log_name: str,
        content: str | dict[str, Any],
    ) -> Path:
        """Save an instance-specific log file."""
        log_dir = self.base_dir / "runs" / run_id / "logs" / instance_id
        log_dir.mkdir(parents=True, exist_ok=True)

        if isinstance(content, dict):
            path = log_dir / f"{log_name}.json"
            with open(path, "w") as f:
                json.dump(content, f, indent=2, default=str)
        else:
            path = log_dir / f"{log_name}.log"
            with open(path, "w") as f:
                f.write(content)

        return path

    def load_run(self, run_id: str) -> AggregateReport | None:
        """Load an aggregate report by run ID."""
        results_path = self.base_dir / "runs" / run_id / "results.json"
        if not results_path.exists():
            return None

        with open(results_path) as f:
            data = json.load(f)

        # Load per-instance results
        instance_results_path = self.base_dir / "runs" / run_id / "instance_results.jsonl"
        per_instance = []
        if instance_results_path.exists():
            with open(instance_results_path) as f:
                for line in f:
                    if line.strip():
                        per_instance.append(ScoringReport.model_validate_json(line))

        data["per_instance"] = [r.model_dump(mode="json") for r in per_instance]
        return AggregateReport.model_validate(data)

    def list_runs(self) -> list[dict[str, Any]]:
        """List all recorded runs."""
        runs_dir = self.base_dir / "runs"
        if not runs_dir.exists():
            return []

        runs = []
        for run_dir in sorted(runs_dir.iterdir()):
            results_path = run_dir / "results.json"
            if results_path.exists():
                with open(results_path) as f:
                    data = json.load(f)
                runs.append({
                    "run_id": data.get("run_id", run_dir.name),
                    "agent_id": data.get("agent_id", "unknown"),
                    "started_at": data.get("started_at", ""),
                    "total_instances": data.get("total_instances", 0),
                    "resolved_count": data.get("resolved_count", 0),
                    "resolution_rate": data.get("resolution_rate", 0.0),
                })

        return runs

    def save_tournament(self, tournament: TournamentResult) -> Path:
        """Save a tournament result."""
        tournament_dir = self.base_dir / "tournaments"
        tournament_dir.mkdir(parents=True, exist_ok=True)

        path = tournament_dir / f"{tournament.tournament_id}.json"
        with open(path, "w") as f:
            json.dump(tournament.model_dump(mode="json"), f, indent=2, default=str)

        logger.info(
            "storage.save_tournament",
            tournament_id=tournament.tournament_id,
            path=str(path),
        )
        return path

    def load_tournament(self, tournament_id: str) -> TournamentResult | None:
        """Load a tournament result by ID."""
        path = self.base_dir / "tournaments" / f"{tournament_id}.json"
        if not path.exists():
            return None

        with open(path) as f:
            data = json.load(f)
        return TournamentResult.model_validate(data)

    def list_tournaments(self) -> list[dict[str, Any]]:
        """List all recorded tournaments."""
        tournaments_dir = self.base_dir / "tournaments"
        if not tournaments_dir.exists():
            return []

        tournaments = []
        for path in sorted(tournaments_dir.glob("*.json")):
            with open(path) as f:
                data = json.load(f)
            tournaments.append({
                "tournament_id": data.get("tournament_id", path.stem),
                "timestamp": data.get("timestamp", ""),
                "run_ids": data.get("run_ids", []),
                "agent_count": len(data.get("rankings", [])),
            })

        return tournaments
