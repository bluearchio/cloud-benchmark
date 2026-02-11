"""Pydantic models for run configuration."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class SandboxType(str, Enum):
    LOCALSTACK = "localstack"
    AWS = "aws"


class SandboxConfig(BaseModel):
    """Configuration for the sandbox environment."""

    type: SandboxType = SandboxType.LOCALSTACK

    # LocalStack settings
    localstack_endpoint: str = "http://localhost:4566"
    localstack_compose_file: str = "docker/docker-compose.yml"

    # AWS settings (future)
    aws_profile: str | None = None
    aws_region: str = "us-east-1"
    sandbox_account_id: str | None = None


class AgentAdapterType(str, Enum):
    SUBPROCESS = "subprocess"
    HTTP = "http"
    SDK = "sdk"


class AgentConfig(BaseModel):
    """Configuration for an agent adapter."""

    adapter: AgentAdapterType = AgentAdapterType.SUBPROCESS
    agent_id: str
    description: str = ""
    backend: str = ""
    model_name: str = ""
    requires_env: list[str] = Field(default_factory=list)
    command: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    base_url: str | None = None
    timeout_buffer_seconds: int = 30

    @classmethod
    def from_yaml(cls, path: str | Path) -> AgentConfig:
        """Load agent configuration from a YAML file."""
        path = Path(path)
        with open(path) as f:
            data = yaml.safe_load(f)
        return cls.model_validate(data)

    @classmethod
    def discover(cls, agents_dir: str | Path = "agents") -> list[AgentConfig]:
        """Scan a directory for agent YAML configs and return them sorted by agent_id.

        Skips files that fail validation, logging a warning for each.
        """
        import structlog

        log = structlog.get_logger()
        agents_dir = Path(agents_dir)
        configs: list[AgentConfig] = []

        if not agents_dir.is_dir():
            log.warning("agents_dir_not_found", path=str(agents_dir))
            return configs

        for yaml_path in sorted(agents_dir.glob("*.yaml")):
            try:
                config = cls.from_yaml(yaml_path)
                configs.append(config)
            except Exception as exc:
                log.warning(
                    "agent_config_skip",
                    path=str(yaml_path),
                    error=str(exc),
                )

        return sorted(configs, key=lambda c: c.agent_id)


class RunConfig(BaseModel):
    """Full configuration for an evaluation run."""

    run_id: str
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)
    agent: AgentConfig | None = None
    predictions_file: str | None = None

    # Instance selection
    instances_dir: str = "instances"
    instance_ids: list[str] | None = None
    categories: list[str] | None = None
    difficulties: list[str] | None = None
    localstack_only: bool = False

    # Execution
    max_workers: int = 1
    timeout_override: int | None = None
    budget_limit: float | None = None

    # Output
    output_dir: str = "results"
    verbose: bool = False

    # Derived
    metadata: dict[str, Any] = Field(default_factory=dict)
