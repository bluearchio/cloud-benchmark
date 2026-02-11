"""Tests for schema models."""

import pytest
from pydantic import ValidationError

from cloud_benchmark.schema.instance import (
    AssertionCheck,
    AssertionType,
    BenchmarkInstance,
    Category,
    Constraints,
    Difficulty,
    Infrastructure,
    InfrastructureConfig,
    LocalStackConfig,
    VerificationCheck,
)
from cloud_benchmark.schema.result import (
    AggregateReport,
    CheckResult,
    ResolutionStatus,
    ScoringReport,
)
from cloud_benchmark.schema.config import (
    AgentConfig,
    RunConfig,
    SandboxConfig,
    SandboxType,
)


def _make_minimal_instance(**overrides):
    """Helper to create a minimal valid BenchmarkInstance."""
    defaults = {
        "instance_id": "test-001",
        "category": "diagnosis",
        "difficulty": "easy",
        "problem_statement": "Something is broken.",
        "infrastructure": {
            "baseline": {
                "terraform_dir": "./baseline",
            }
        },
        "verification": [
            {
                "id": "check-1",
                "description": "Check that it works",
                "type": "aws_api",
                "check": {
                    "service": "ec2",
                    "method": "describe_instances",
                    "assertion": "len(result) > 0",
                },
            }
        ],
    }
    defaults.update(overrides)
    return BenchmarkInstance.model_validate(defaults)


class TestBenchmarkInstance:
    def test_minimal_instance(self):
        instance = _make_minimal_instance()
        assert instance.instance_id == "test-001"
        assert instance.category == Category.DIAGNOSIS
        assert instance.difficulty == Difficulty.EASY
        assert len(instance.verification) == 1
        assert instance.infrastructure.fault_injection is None

    def test_full_instance(self):
        instance = _make_minimal_instance(
            tags=["ec2", "networking"],
            context={"vpc_id": "vpc-123"},
            infrastructure={
                "baseline": {
                    "terraform_dir": "./baseline",
                    "variables": {"region": "us-east-1"},
                    "outputs_to_agent": ["vpc_id"],
                },
                "fault_injection": {
                    "terraform_dir": "./fault",
                    "description": "Remove SG rule",
                },
            },
            constraints={
                "time_limit_seconds": 600,
                "max_cost_usd": 2.0,
                "allowed_services": ["ec2", "rds"],
                "denied_actions": ["ec2:TerminateInstances"],
            },
            regression=[
                {
                    "id": "regression-1",
                    "description": "Server still running",
                    "type": "aws_api",
                    "check": {
                        "service": "ec2",
                        "method": "describe_instance_status",
                        "assertion": "state == 'running'",
                    },
                }
            ],
            localstack={"compatible": True, "required_services": ["ec2", "rds"]},
        )
        assert instance.infrastructure.fault_injection is not None
        assert instance.constraints.time_limit_seconds == 600
        assert len(instance.regression) == 1
        assert instance.localstack.compatible is True

    def test_no_verification_raises(self):
        with pytest.raises(ValidationError):
            _make_minimal_instance(verification=[])

    def test_duplicate_check_ids_raises(self):
        with pytest.raises(ValidationError, match="Duplicate check IDs"):
            _make_minimal_instance(
                verification=[
                    {
                        "id": "dup-id",
                        "description": "Check 1",
                        "type": "aws_api",
                        "check": {"service": "ec2", "method": "describe_instances"},
                    }
                ],
                regression=[
                    {
                        "id": "dup-id",
                        "description": "Check 2",
                        "type": "aws_api",
                        "check": {"service": "ec2", "method": "describe_instances"},
                    }
                ],
            )

    def test_all_categories(self):
        for cat in Category:
            instance = _make_minimal_instance(category=cat.value)
            assert instance.category == cat

    def test_all_difficulties(self):
        for diff in Difficulty:
            instance = _make_minimal_instance(difficulty=diff.value)
            assert instance.difficulty == diff

    def test_invalid_category_raises(self):
        with pytest.raises(ValidationError):
            _make_minimal_instance(category="nonexistent")

    def test_default_constraints(self):
        instance = _make_minimal_instance()
        assert instance.constraints.time_limit_seconds == 900
        assert instance.constraints.max_cost_usd == 5.0


class TestScoringReport:
    def test_minimal_report(self):
        report = ScoringReport(
            instance_id="test-001",
            agent_id="agent-v1",
            run_id="run-001",
            resolution_status=ResolutionStatus.RESOLVED,
        )
        assert report.resolution_status == ResolutionStatus.RESOLVED
        assert report.safety_score == 1.0

    def test_full_report(self):
        report = ScoringReport(
            instance_id="test-001",
            agent_id="agent-v1",
            run_id="run-001",
            resolution_status=ResolutionStatus.PARTIAL,
            verification_results=[
                CheckResult(check_id="v1", description="Check 1", passed=True),
                CheckResult(check_id="v2", description="Check 2", passed=False, error="Failed"),
            ],
            verification_checks_total=2,
            verification_checks_passed=1,
            time_to_completion_seconds=120.5,
            total_api_calls=15,
            out_of_scope_actions=2,
            safety_score=0.8,
        )
        assert report.verification_checks_passed == 1
        assert report.safety_score == 0.8


class TestRunConfig:
    def test_default_config(self):
        config = RunConfig(run_id="test-run")
        assert config.sandbox.type == SandboxType.LOCALSTACK
        assert config.max_workers == 1
        assert config.output_dir == "results"

    def test_agent_config(self):
        config = AgentConfig(
            agent_id="my-agent",
            command=["python", "-m", "my_agent"],
            env={"MODEL": "gpt-4"},
        )
        assert config.agent_id == "my-agent"
        assert len(config.command) == 3
