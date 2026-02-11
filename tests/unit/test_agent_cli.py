"""Tests for the cb agent CLI commands."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import click.testing
import pytest
import yaml

from cloud_benchmark.cli.agent import agent, _resolve_config_path, _format_check
from cloud_benchmark.schema.config import AgentConfig


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_agent_config(**overrides) -> AgentConfig:
    """Create a test AgentConfig with sensible defaults."""
    defaults = {
        "agent_id": "test-agent",
        "description": "Test agent",
        "backend": "anthropic",
        "model_name": "claude-sonnet-4-5-20250929",
        "requires_env": ["ANTHROPIC_API_KEY"],
        "command": ["python3", "agents/claude_agent.py"],
    }
    defaults.update(overrides)
    return AgentConfig(**defaults)


# ---------------------------------------------------------------------------
# _format_check
# ---------------------------------------------------------------------------

class TestFormatCheck:
    def test_format_check_pass(self):
        line = _format_check("Config loads", True, "OK")
        assert "\u2713" in line
        assert "Config loads" in line
        assert "OK" in line

    def test_format_check_fail(self):
        line = _format_check("ANTHROPIC_API_KEY", False, "NOT set")
        assert "\u2717" in line
        assert "ANTHROPIC_API_KEY" in line
        assert "NOT set" in line

    def test_format_check_dot_leader(self):
        line = _format_check("test", True, "ok")
        assert "..." in line


# ---------------------------------------------------------------------------
# _resolve_config_path
# ---------------------------------------------------------------------------

class TestResolveConfigPath:
    def test_resolve_file_path_with_slash(self):
        result = _resolve_config_path("agents/my-agent.yaml")
        assert result == Path("agents/my-agent.yaml")

    def test_resolve_file_path_with_yaml_ext(self):
        result = _resolve_config_path("my-agent.yaml")
        assert result == Path("my-agent.yaml")

    def test_resolve_agent_id_found(self, tmp_path: Path):
        data = {"agent_id": "my-agent", "backend": "anthropic"}
        config_file = tmp_path / "my-agent.yaml"
        config_file.write_text(yaml.dump(data))

        result = _resolve_config_path("my-agent", agents_dir=str(tmp_path))
        assert result == config_file

    def test_resolve_agent_id_not_found_raises(self, tmp_path: Path):
        empty_dir = tmp_path / "empty_agents"
        empty_dir.mkdir()

        with pytest.raises(click.ClickException, match="Cannot resolve"):
            _resolve_config_path("nonexistent", agents_dir=str(empty_dir))

    def test_resolve_agent_id_fallback_to_filename(self, tmp_path: Path):
        """If agent_id scan fails but {id}.yaml exists, use it."""
        config_file = tmp_path / "fallback-agent.yaml"
        config_file.write_text(yaml.dump({"agent_id": "different-id"}))

        result = _resolve_config_path("fallback-agent", agents_dir=str(tmp_path))
        assert result == config_file


# ---------------------------------------------------------------------------
# cb agent list
# ---------------------------------------------------------------------------

class TestAgentListCommand:
    def test_list_table_output(self):
        configs = [
            _make_agent_config(agent_id="alpha-agent", backend="anthropic", model_name="haiku"),
            _make_agent_config(agent_id="beta-agent", backend="openai-compatible", model_name="gpt-4o"),
        ]

        runner = click.testing.CliRunner()
        with patch("cloud_benchmark.cli.agent.AgentConfig.discover", return_value=configs):
            result = runner.invoke(agent, ["list", "--agents-dir", "agents"])

        assert result.exit_code == 0
        assert "Available Agents" in result.output
        assert "alpha-agent" in result.output
        assert "beta-agent" in result.output
        assert "anthropic" in result.output
        assert "openai-compatible" in result.output
        assert "2 agent(s) found." in result.output

    def test_list_json_output(self):
        configs = [
            _make_agent_config(
                agent_id="json-agent",
                backend="anthropic",
                model_name="sonnet",
                description="JSON test",
                requires_env=["ANTHROPIC_API_KEY"],
            ),
        ]

        runner = click.testing.CliRunner()
        with patch("cloud_benchmark.cli.agent.AgentConfig.discover", return_value=configs):
            result = runner.invoke(agent, ["list", "--json"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["agent_id"] == "json-agent"
        assert data[0]["backend"] == "anthropic"
        assert data[0]["model_name"] == "sonnet"
        assert data[0]["description"] == "JSON test"
        assert data[0]["requires_env"] == ["ANTHROPIC_API_KEY"]

    def test_list_empty(self):
        runner = click.testing.CliRunner()
        with patch("cloud_benchmark.cli.agent.AgentConfig.discover", return_value=[]):
            result = runner.invoke(agent, ["list"])

        assert result.exit_code == 0
        assert "0 agent(s) found." in result.output

    def test_list_table_shows_requires_none(self):
        configs = [
            _make_agent_config(agent_id="local-agent", requires_env=[]),
        ]

        runner = click.testing.CliRunner()
        with patch("cloud_benchmark.cli.agent.AgentConfig.discover", return_value=configs):
            result = runner.invoke(agent, ["list"])

        assert result.exit_code == 0
        assert "(none)" in result.output

    def test_list_json_output_structure(self):
        """Verify JSON output only includes the documented fields."""
        configs = [_make_agent_config()]

        runner = click.testing.CliRunner()
        with patch("cloud_benchmark.cli.agent.AgentConfig.discover", return_value=configs):
            result = runner.invoke(agent, ["list", "--json"])

        data = json.loads(result.output)
        expected_keys = {"agent_id", "backend", "model_name", "requires_env", "description"}
        assert set(data[0].keys()) == expected_keys


# ---------------------------------------------------------------------------
# cb agent test
# ---------------------------------------------------------------------------

class TestAgentTestCommand:
    def test_test_valid_config_file(self, tmp_path: Path):
        """Test with a valid YAML file path and all checks passing."""
        data = {
            "agent_id": "test-agent",
            "backend": "anthropic",
            "model_name": "sonnet",
            "requires_env": [],
            "command": ["python3", "agents/test.py"],
        }
        config_file = tmp_path / "test.yaml"
        config_file.write_text(yaml.dump(data))

        runner = click.testing.CliRunner()
        with patch("cloud_benchmark.cli.agent.shutil.which", return_value="/usr/bin/python3"):
            result = runner.invoke(agent, ["test", str(config_file)])

        assert result.exit_code == 0
        assert "Testing agent: test-agent" in result.output
        assert "Config loads" in result.output
        assert "Agent config is valid." in result.output

    def test_test_agent_id_resolution(self, tmp_path: Path):
        """Test that agent_id is resolved from the agents directory."""
        data = {
            "agent_id": "my-agent",
            "backend": "anthropic",
            "command": ["python3", "agent.py"],
        }
        config_file = tmp_path / "my-agent.yaml"
        config_file.write_text(yaml.dump(data))

        runner = click.testing.CliRunner()
        with patch("cloud_benchmark.cli.agent.shutil.which", return_value="/usr/bin/python3"):
            result = runner.invoke(
                agent, ["test", "my-agent", "--agents-dir", str(tmp_path)]
            )

        assert result.exit_code == 0
        assert "Testing agent: my-agent" in result.output

    def test_test_missing_env_var_fails(self, tmp_path: Path):
        """Test that a missing required env var causes failure."""
        data = {
            "agent_id": "needs-key",
            "requires_env": ["ANTHROPIC_API_KEY"],
            "command": ["python3", "agent.py"],
        }
        config_file = tmp_path / "needs-key.yaml"
        config_file.write_text(yaml.dump(data))

        runner = click.testing.CliRunner()
        with (
            patch("cloud_benchmark.cli.agent.os.environ.get", return_value=""),
            patch("cloud_benchmark.cli.agent.shutil.which", return_value="/usr/bin/python3"),
        ):
            result = runner.invoke(agent, ["test", str(config_file)])

        assert result.exit_code == 1
        assert "NOT set" in result.output
        assert "Agent config has issues" in result.output

    def test_test_invalid_config_fails(self, tmp_path: Path):
        """Test that an invalid YAML config causes failure."""
        config_file = tmp_path / "invalid.yaml"
        config_file.write_text("adapter: not_a_real_type\nagent_id: bad")

        runner = click.testing.CliRunner()
        result = runner.invoke(agent, ["test", str(config_file)])

        assert result.exit_code == 1
        assert "Agent config is invalid." in result.output

    def test_test_no_command_defined_fails(self, tmp_path: Path):
        """Test that missing command causes the test to report an issue."""
        data = {"agent_id": "no-cmd"}
        config_file = tmp_path / "no-cmd.yaml"
        config_file.write_text(yaml.dump(data))

        runner = click.testing.CliRunner()
        result = runner.invoke(agent, ["test", str(config_file)])

        assert result.exit_code == 1
        assert "no command defined" in result.output
        assert "Agent config has issues" in result.output

    def test_test_command_not_found_fails(self, tmp_path: Path):
        """Test that a non-existent command binary causes failure."""
        data = {
            "agent_id": "bad-cmd",
            "command": ["nonexistent_binary_xyz", "--flag"],
        }
        config_file = tmp_path / "bad-cmd.yaml"
        config_file.write_text(yaml.dump(data))

        runner = click.testing.CliRunner()
        with (
            patch("cloud_benchmark.cli.agent.shutil.which", return_value=None),
            patch("cloud_benchmark.cli.agent.os.path.isfile", return_value=False),
        ):
            result = runner.invoke(agent, ["test", str(config_file)])

        assert result.exit_code == 1
        assert "not found" in result.output

    def test_test_env_var_set_shows_set(self, tmp_path: Path):
        """When required env vars are present, show 'set'."""
        data = {
            "agent_id": "env-ok",
            "requires_env": ["MY_KEY"],
            "command": ["python3", "agent.py"],
        }
        config_file = tmp_path / "env-ok.yaml"
        config_file.write_text(yaml.dump(data))

        runner = click.testing.CliRunner()
        with (
            patch.dict("os.environ", {"MY_KEY": "secret123"}),
            patch("cloud_benchmark.cli.agent.shutil.which", return_value="/usr/bin/python3"),
        ):
            result = runner.invoke(agent, ["test", str(config_file)])

        assert result.exit_code == 0
        assert "set" in result.output
        assert "Agent config is valid." in result.output
