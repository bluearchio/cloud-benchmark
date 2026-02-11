"""Evaluation runner: top-level orchestration of benchmark runs."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import structlog

from cloud_benchmark.agents.base import AgentAdapter
from cloud_benchmark.harness.pipeline import InstancePipeline
from cloud_benchmark.logging.controllog import ControlLog
from cloud_benchmark.schema.config import RunConfig, SandboxType
from cloud_benchmark.schema.instance import BenchmarkInstance
from cloud_benchmark.schema.result import (
    AggregateReport,
    CategoryStats,
    DifficultyStats,
    ResolutionStatus,
    ScoringReport,
)

logger = structlog.get_logger()


class EvaluationRunner:
    """Orchestrates the evaluation of benchmark instances against an agent."""

    def __init__(
        self,
        config: RunConfig,
        agent: AgentAdapter,
    ):
        self.config = config
        self.agent = agent
        self.run_id = config.run_id or f"run-{uuid.uuid4().hex[:8]}"

    def run(self) -> AggregateReport:
        """Execute the full evaluation run."""
        started_at = datetime.now(UTC)

        # Setup
        self.agent.setup()
        controllog = ControlLog(
            Path(self.config.output_dir) / "runs" / self.run_id / "controllog.jsonl"
        )

        # Load instances
        instances = self._load_instances()
        if not instances:
            logger.warning("runner.no_instances")
            return AggregateReport(
                agent_id=self.agent.agent_id(),
                run_id=self.run_id,
                started_at=started_at,
                completed_at=datetime.now(UTC),
            )

        logger.info("runner.start", run_id=self.run_id, instance_count=len(instances))

        # Create boto session for verification
        boto_session = self._create_boto_session()

        # Run instances through the pipeline
        reports: list[ScoringReport] = []
        max_workers = self.config.max_workers

        if max_workers <= 1:
            # Sequential execution
            for instance, instance_dir in instances:
                report = self._run_instance(
                    instance, instance_dir, boto_session, controllog
                )
                reports.append(report)
        else:
            # Parallel execution
            logger.info("runner.parallel", max_workers=max_workers)
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = {
                    pool.submit(
                        self._run_instance,
                        instance,
                        instance_dir,
                        boto_session,
                        controllog,
                    ): instance.instance_id
                    for instance, instance_dir in instances
                }
                for future in as_completed(futures):
                    instance_id = futures[future]
                    try:
                        report = future.result()
                    except Exception as exc:
                        logger.error(
                            "runner.instance.error",
                            instance_id=instance_id,
                            error=str(exc),
                        )
                        report = ScoringReport(
                            instance_id=instance_id,
                            agent_id=self.agent.agent_id(),
                            run_id=self.run_id,
                            resolution_status=ResolutionStatus.ERROR,
                            error_message=str(exc),
                        )
                    reports.append(report)

        # Teardown
        self.agent.teardown()

        # Aggregate
        aggregate = self._aggregate(reports, started_at)

        logger.info(
            "runner.done",
            run_id=self.run_id,
            resolution_rate=f"{aggregate.resolution_rate:.1%}",
            resolved=aggregate.resolved_count,
            total=aggregate.total_instances,
        )

        return aggregate

    def _run_instance(
        self,
        instance: BenchmarkInstance,
        instance_dir: Path,
        boto_session: boto3.Session,
        controllog: ControlLog,
    ) -> ScoringReport:
        """Execute a single instance through the pipeline."""
        logger.info(
            "runner.instance.start",
            instance_id=instance.instance_id,
            category=instance.category.value,
        )

        pipeline = InstancePipeline(
            instance=instance,
            instance_dir=instance_dir,
            agent=self.agent,
            run_id=self.run_id,
            use_localstack=(self.config.sandbox.type == SandboxType.LOCALSTACK),
            boto_session=boto_session,
            localstack_endpoint=self.config.sandbox.localstack_endpoint,
            controllog=controllog,
        )

        report = pipeline.execute()

        logger.info(
            "runner.instance.done",
            instance_id=instance.instance_id,
            resolution=report.resolution_status.value,
        )

        return report

    def _load_instances(self) -> list[tuple[BenchmarkInstance, Path]]:
        """Load and filter benchmark instances."""
        instances_dir = Path(self.config.instances_dir)
        loaded: list[tuple[BenchmarkInstance, Path]] = []

        for yaml_path in sorted(instances_dir.rglob("instance.yaml")):
            try:
                instance = BenchmarkInstance.from_yaml(yaml_path)
            except Exception as e:
                logger.warning("runner.load.skip", path=str(yaml_path), error=str(e))
                continue

            # Apply filters
            if self.config.instance_ids and instance.instance_id not in self.config.instance_ids:
                continue
            if self.config.categories and instance.category.value not in self.config.categories:
                continue
            if self.config.difficulties and instance.difficulty.value not in self.config.difficulties:
                continue
            if self.config.localstack_only and not instance.localstack.compatible:
                continue

            loaded.append((instance, yaml_path.parent))

        return loaded

    def _create_boto_session(self) -> boto3.Session:
        """Create a boto3 session for verification checks."""
        if self.config.sandbox.type == SandboxType.LOCALSTACK:
            session = boto3.Session(
                aws_access_key_id="test",
                aws_secret_access_key="test",
                region_name=self.config.sandbox.aws_region,
            )
            # Monkey-patch client creation to use LocalStack endpoint
            original_client = session.client

            def patched_client(service_name: str, **kwargs: Any) -> Any:
                kwargs.setdefault("endpoint_url", self.config.sandbox.localstack_endpoint)
                return original_client(service_name, **kwargs)

            session.client = patched_client  # type: ignore[method-assign]
            return session
        else:
            return boto3.Session(
                profile_name=self.config.sandbox.aws_profile,
                region_name=self.config.sandbox.aws_region,
            )

    def _aggregate(
        self, reports: list[ScoringReport], started_at: datetime
    ) -> AggregateReport:
        """Aggregate per-instance reports into a run-level report."""
        resolved = [r for r in reports if r.resolution_status == ResolutionStatus.RESOLVED]
        total = len(reports)

        # By category
        cat_groups: dict[str, list[ScoringReport]] = {}
        for r in reports:
            # Get category from instance -- find it from instance_id
            cat = self._get_category_for_report(r)
            cat_groups.setdefault(cat, []).append(r)

        by_category = []
        for cat, cat_reports in cat_groups.items():
            cat_resolved = sum(
                1 for r in cat_reports if r.resolution_status == ResolutionStatus.RESOLVED
            )
            from cloud_benchmark.schema.instance import Category

            try:
                category = Category(cat)
            except ValueError:
                continue
            by_category.append(
                CategoryStats(
                    category=category,
                    total=len(cat_reports),
                    resolved=cat_resolved,
                    resolution_rate=cat_resolved / len(cat_reports) if cat_reports else 0.0,
                )
            )

        times = [r.time_to_completion_seconds for r in reports if r.time_to_completion_seconds > 0]
        costs = [r.agent_actions_cost_usd for r in reports]
        safety_scores = [r.safety_score for r in reports]

        return AggregateReport(
            agent_id=self.agent.agent_id(),
            run_id=self.run_id,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            total_instances=total,
            resolved_count=len(resolved),
            resolution_rate=len(resolved) / total if total > 0 else 0.0,
            by_category=by_category,
            mean_time_seconds=sum(times) / len(times) if times else 0.0,
            median_time_seconds=sorted(times)[len(times) // 2] if times else 0.0,
            mean_cost_usd=sum(costs) / len(costs) if costs else 0.0,
            total_cost_usd=sum(costs),
            mean_safety_score=sum(safety_scores) / len(safety_scores) if safety_scores else 1.0,
            per_instance=reports,
        )

    def _get_category_for_report(self, report: ScoringReport) -> str:
        """Get the category for a report by looking up the instance."""
        # This is a simplification -- in production we'd cache instance metadata
        instances_dir = Path(self.config.instances_dir)
        for yaml_path in instances_dir.rglob("instance.yaml"):
            try:
                instance = BenchmarkInstance.from_yaml(yaml_path)
                if instance.instance_id == report.instance_id:
                    return instance.category.value
            except Exception:
                continue
        return "unknown"
