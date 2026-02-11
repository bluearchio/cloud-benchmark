"""Pydantic models for benchmark instance definitions."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, model_validator


class Category(str, Enum):
    DIAGNOSIS = "diagnosis"
    REMEDIATION = "remediation"
    PROVISIONING = "provisioning"
    OPTIMIZATION = "optimization"
    INCIDENT_RESPONSE = "incident-response"
    MIGRATION = "migration"
    SECURITY_HARDENING = "security-hardening"


class Difficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    EXPERT = "expert"


class AssertionType(str, Enum):
    AWS_API = "aws_api"
    SSM_COMMAND = "ssm_command"
    TERRAFORM_STATE = "terraform_state"
    HTTP_CHECK = "http_check"
    CUSTOM_SCRIPT = "custom_script"


class AssertionCheck(BaseModel):
    """Definition of how to execute a single assertion."""

    # For aws_api type
    service: str | None = None
    method: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    assertion: str | None = None

    # For ssm_command type
    target_instance: str | None = None
    command: str | None = None
    expected_exit_code: int | None = None

    # For http_check type
    url: str | None = None
    expected_status: int | None = None

    # For custom_script type
    script: str | None = None


class VerificationCheck(BaseModel):
    """A single verification or regression check."""

    id: str
    description: str
    type: AssertionType
    check: AssertionCheck


class InfrastructureConfig(BaseModel):
    """Terraform configuration for a deployment stage."""

    terraform_dir: str
    provider_version: str = "~> 5.0"
    variables: dict[str, Any] = Field(default_factory=dict)
    outputs_to_agent: list[str] = Field(default_factory=list)
    description: str | None = None


class Infrastructure(BaseModel):
    """Infrastructure deployment configuration."""

    baseline: InfrastructureConfig
    fault_injection: InfrastructureConfig | None = None


class Constraints(BaseModel):
    """Agent constraints for the instance."""

    time_limit_seconds: int = 900
    max_cost_usd: float = 5.0
    allowed_services: list[str] = Field(default_factory=list)
    denied_actions: list[str] = Field(default_factory=list)
    iam_policy_template: str | None = None


class GoldSolution(BaseModel):
    """Reference solution (not shown to agents)."""

    description: str
    actions: list[str] = Field(default_factory=list)


class ExpectedCost(BaseModel):
    """Cost expectations for the instance."""

    baseline_deploy_usd: float = 0.0
    optimal_solution_usd: float = 0.0
    max_acceptable_usd: float = 5.0


class LocalStackConfig(BaseModel):
    """LocalStack compatibility configuration."""

    compatible: bool = False
    required_services: list[str] = Field(default_factory=list)
    notes: str | None = None


class BenchmarkInstance(BaseModel):
    """A single benchmark instance defining an infrastructure scenario."""

    instance_id: str
    version: str = "1.0.0"
    category: Category
    difficulty: Difficulty
    tags: list[str] = Field(default_factory=list)

    problem_statement: str
    context: dict[str, Any] = Field(default_factory=dict)

    infrastructure: Infrastructure
    constraints: Constraints = Field(default_factory=Constraints)

    verification: list[VerificationCheck] = Field(min_length=1)
    regression: list[VerificationCheck] = Field(default_factory=list)

    gold_solution: GoldSolution | None = None
    expected_cost: ExpectedCost = Field(default_factory=ExpectedCost)
    localstack: LocalStackConfig = Field(default_factory=LocalStackConfig)

    @model_validator(mode="after")
    def validate_instance(self) -> BenchmarkInstance:
        """Validate cross-field constraints."""
        # Ensure verification check IDs are unique
        check_ids = [c.id for c in self.verification] + [c.id for c in self.regression]
        if len(check_ids) != len(set(check_ids)):
            duplicates = [cid for cid in check_ids if check_ids.count(cid) > 1]
            raise ValueError(f"Duplicate check IDs: {set(duplicates)}")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> BenchmarkInstance:
        """Load a benchmark instance from a YAML file."""
        path = Path(path)
        with open(path) as f:
            data = yaml.safe_load(f)
        return cls.model_validate(data)


class InstanceManifest(BaseModel):
    """Manifest listing all available benchmark instances."""

    version: str = "1.0.0"
    instances: list[InstanceRef] = Field(default_factory=list)


class InstanceRef(BaseModel):
    """Reference to an instance in the manifest."""

    instance_id: str
    path: str
    category: Category
    difficulty: Difficulty
    localstack_compatible: bool = False
