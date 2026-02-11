"""Tests for AgentConfig schema enhancements."""

from __future__ import annotations

import textwrap
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from pydantic import ValidationError

from cloud_benchmark.schema.config import AgentConfig, AgentAdapterType


class TestAgentConfigNewFields:
    """Test the new fields: description, backend, model_name, requires_env."""

    def test_new_fields_populated(self):
        cfg = AgentConfig(
            agent_id="claude-sonnet",
            description="Sonnet via Anthropic API",
            backend="anthropic",
            model_name="claude-sonnet-4-5-20250929",
            requires_env=["ANTHROPIC_API_KEY"],
            command=["python3", "agents/claude_agent.py"],
        )
        assert cfg.description == "Sonnet via Anthropic API"
        assert cfg.backend == "anthropic"
        assert cfg.model_name == "claude-sonnet-4-5-20250929"
        assert cfg.requires_env == ["ANTHROPIC_API_KEY"]

    def test_defaults_empty_string_and_list(self):
        cfg = AgentConfig(agent_id="minimal")
        assert cfg.description == ""
        assert cfg.backend == ""
        assert cfg.model_name == ""
        assert cfg.requires_env == []

    def test_adapter_default_is_subprocess(self):
        cfg = AgentConfig(agent_id="test")
        assert cfg.adapter == AgentAdapterType.SUBPROCESS

    def test_requires_env_multiple_values(self):
        cfg = AgentConfig(
            agent_id="multi-env",
            requires_env=["API_KEY", "SECRET_TOKEN", "ENDPOINT_URL"],
        )
        assert len(cfg.requires_env) == 3
        assert "SECRET_TOKEN" in cfg.requires_env

    def test_all_fields_round_trip_dict(self):
        data = {
            "adapter": "subprocess",
            "agent_id": "test-agent",
            "description": "Test agent description",
            "backend": "openai-compatible",
            "model_name": "gpt-4o",
            "requires_env": ["OPENAI_API_KEY"],
            "command": ["python3", "agent.py"],
            "env": {"MODEL": "gpt-4o"},
            "timeout_buffer_seconds": 60,
        }
        cfg = AgentConfig.model_validate(data)
        assert cfg.agent_id == "test-agent"
        assert cfg.description == "Test agent description"
        assert cfg.backend == "openai-compatible"
        assert cfg.model_name == "gpt-4o"
        assert cfg.requires_env == ["OPENAI_API_KEY"]
        assert cfg.env == {"MODEL": "gpt-4o"}
        assert cfg.timeout_buffer_seconds == 60


class TestAgentConfigFromYaml:
    """Test from_yaml loading with new fields."""

    def test_from_yaml_with_new_fields(self, tmp_path: Path):
        yaml_content = textwrap.dedent("""\
            adapter: subprocess
            agent_id: claude-haiku
            description: Haiku via Anthropic API
            backend: anthropic
            model_name: claude-3-5-haiku-20241022
            requires_env:
              - ANTHROPIC_API_KEY
            command:
              - python3
              - agents/claude_agent.py
              - --model
              - claude-3-5-haiku-20241022
            timeout_buffer_seconds: 60
        """)
        config_file = tmp_path / "claude-haiku.yaml"
        config_file.write_text(yaml_content)

        cfg = AgentConfig.from_yaml(config_file)
        assert cfg.agent_id == "claude-haiku"
        assert cfg.description == "Haiku via Anthropic API"
        assert cfg.backend == "anthropic"
        assert cfg.model_name == "claude-3-5-haiku-20241022"
        assert cfg.requires_env == ["ANTHROPIC_API_KEY"]
        assert cfg.command[0] == "python3"

    def test_from_yaml_minimal_with_defaults(self, tmp_path: Path):
        yaml_content = textwrap.dedent("""\
            agent_id: bare-minimum
        """)
        config_file = tmp_path / "bare.yaml"
        config_file.write_text(yaml_content)

        cfg = AgentConfig.from_yaml(config_file)
        assert cfg.agent_id == "bare-minimum"
        assert cfg.description == ""
        assert cfg.backend == ""
        assert cfg.model_name == ""
        assert cfg.requires_env == []

    def test_from_yaml_invalid_raises(self, tmp_path: Path):
        yaml_content = textwrap.dedent("""\
            adapter: invalid_adapter_type
            agent_id: bad-agent
        """)
        config_file = tmp_path / "bad.yaml"
        config_file.write_text(yaml_content)

        with pytest.raises(ValidationError):
            AgentConfig.from_yaml(config_file)

    def test_from_yaml_round_trip(self, tmp_path: Path):
        """Write and re-read a config to verify round-trip fidelity."""
        original = AgentConfig(
            agent_id="round-trip-agent",
            description="Round-trip test",
            backend="claude-agent-sdk",
            model_name="claude-sonnet-4-5-20250929",
            requires_env=["ANTHROPIC_API_KEY"],
            command=["python3", "agents/claude_sdk_agent.py"],
            timeout_buffer_seconds=90,
        )
        config_file = tmp_path / "round-trip.yaml"
        with open(config_file, "w") as f:
            yaml.dump(original.model_dump(mode="json"), f, default_flow_style=False)

        loaded = AgentConfig.from_yaml(config_file)
        assert loaded.agent_id == original.agent_id
        assert loaded.description == original.description
        assert loaded.backend == original.backend
        assert loaded.model_name == original.model_name
        assert loaded.requires_env == original.requires_env
        assert loaded.command == original.command
        assert loaded.timeout_buffer_seconds == original.timeout_buffer_seconds


class TestAgentConfigDiscover:
    """Test the discover() class method."""

    def test_discover_finds_valid_yamls(self, tmp_path: Path):
        for name, agent_id in [("alpha.yaml", "alpha-agent"), ("beta.yaml", "beta-agent")]:
            data = {"agent_id": agent_id, "backend": "anthropic", "model_name": "test"}
            (tmp_path / name).write_text(yaml.dump(data))

        configs = AgentConfig.discover(tmp_path)

        assert len(configs) == 2
        assert configs[0].agent_id == "alpha-agent"
        assert configs[1].agent_id == "beta-agent"

    def test_discover_returns_sorted_by_agent_id(self, tmp_path: Path):
        for name, agent_id in [("01.yaml", "zulu"), ("02.yaml", "alpha"), ("03.yaml", "mike")]:
            data = {"agent_id": agent_id}
            (tmp_path / name).write_text(yaml.dump(data))

        configs = AgentConfig.discover(tmp_path)
        ids = [c.agent_id for c in configs]
        assert ids == ["alpha", "mike", "zulu"]

    def test_discover_skips_malformed_yaml(self, tmp_path: Path):
        (tmp_path / "good.yaml").write_text(yaml.dump({"agent_id": "good-agent"}))
        (tmp_path / "bad.yaml").write_text(yaml.dump({"description": "no agent_id"}))
        (tmp_path / "corrupt.yaml").write_text(": : : invalid yaml [[[")

        configs = AgentConfig.discover(tmp_path)
        assert len(configs) == 1
        assert configs[0].agent_id == "good-agent"

    def test_discover_skips_non_yaml_files(self, tmp_path: Path):
        (tmp_path / "good.yaml").write_text(yaml.dump({"agent_id": "found-agent"}))
        (tmp_path / "readme.txt").write_text("not a yaml config")
        (tmp_path / "config.json").write_text('{"agent_id": "ignored"}')

        configs = AgentConfig.discover(tmp_path)
        assert len(configs) == 1

    def test_discover_nonexistent_dir_returns_empty(self, tmp_path: Path):
        configs = AgentConfig.discover(tmp_path / "does_not_exist")
        assert configs == []

    def test_discover_empty_dir_returns_empty(self, tmp_path: Path):
        empty_dir = tmp_path / "empty"
        empty_dir.mkdir()
        configs = AgentConfig.discover(empty_dir)
        assert configs == []
