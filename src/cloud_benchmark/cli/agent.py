"""CLI commands for managing agent configurations."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import click
import yaml

from cloud_benchmark.schema.config import AgentConfig


_PASS = "\u2713"
_FAIL = "\u2717"


# ---------------------------------------------------------------------------
# Default model names per backend
# ---------------------------------------------------------------------------
_DEFAULT_MODELS: dict[str, str] = {
    "anthropic": "claude-sonnet-4-5-20250929",
    "openai-compatible": "gpt-4o",
    "claude-agent-sdk": "claude-sonnet-4-5-20250929",
}

# ---------------------------------------------------------------------------
# Agent script paths per backend
# ---------------------------------------------------------------------------
_AGENT_SCRIPTS: dict[str, str] = {
    "anthropic": "agents/claude_agent.py",
    "openai-compatible": "agents/openai_agent.py",
    "claude-agent-sdk": "agents/claude_sdk_agent.py",
}

# ---------------------------------------------------------------------------
# Required env vars per backend
# ---------------------------------------------------------------------------
_REQUIRED_ENV: dict[str, list[str]] = {
    "anthropic": ["ANTHROPIC_API_KEY"],
    "openai-compatible": ["OPENAI_API_KEY"],
    "claude-agent-sdk": ["ANTHROPIC_API_KEY"],
}


def _format_check(label: str, passed: bool, detail: str) -> str:
    """Format a single check line with dot-leader alignment."""
    mark = _PASS if passed else _FAIL
    dots_needed = max(1, 28 - len(label))
    dots = " " + "." * dots_needed
    return f"  {label}{dots} {mark} {detail}"


def _resolve_config_path(config_path: str, agents_dir: str = "agents") -> Path:
    """Resolve a config_path that may be a file path or an agent_id.

    If the path contains a / or ends with .yaml, treat it as a file path.
    Otherwise, scan the agents directory for a matching agent_id.
    """
    if "/" in config_path or config_path.endswith(".yaml"):
        return Path(config_path)

    # Treat as agent_id: scan agents dir
    agents_path = Path(agents_dir)
    if agents_path.is_dir():
        for yaml_path in sorted(agents_path.glob("*.yaml")):
            try:
                cfg = AgentConfig.from_yaml(yaml_path)
                if cfg.agent_id == config_path:
                    return yaml_path
            except Exception:
                continue

    # Fallback: try agents/{config_path}.yaml
    candidate = agents_path / f"{config_path}.yaml"
    if candidate.exists():
        return candidate

    raise click.ClickException(
        f"Cannot resolve '{config_path}': not found as a file path or agent_id "
        f"in {agents_dir}/"
    )


@click.group()
def agent() -> None:
    """Manage agent configurations."""


@agent.command("list")
@click.option(
    "--agents-dir",
    default="agents",
    help="Path to scan for agent YAML configs.",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Output as JSON array instead of a table.",
)
def list_agents(agents_dir: str, as_json: bool) -> None:
    """List all available agent configs."""
    configs = AgentConfig.discover(agents_dir)

    if as_json:
        data = [
            {
                "agent_id": c.agent_id,
                "backend": c.backend,
                "model_name": c.model_name,
                "requires_env": c.requires_env,
                "description": c.description,
            }
            for c in configs
        ]
        click.echo(json.dumps(data, indent=2))
        return

    click.echo("Available Agents")
    click.echo("================")
    click.echo()

    # Table header
    click.echo(
        f"  {'AGENT ID':<24} {'BACKEND':<22} {'MODEL':<26} REQUIRES"
    )

    for cfg in configs:
        requires = ", ".join(cfg.requires_env) if cfg.requires_env else "(none)"
        click.echo(
            f"  {cfg.agent_id:<24} {cfg.backend:<22} {cfg.model_name:<26} {requires}"
        )

    click.echo()
    click.echo(f"{len(configs)} agent(s) found.")


@agent.command("test")
@click.argument("config_path")
@click.option(
    "--agents-dir",
    default="agents",
    help="Directory to scan when resolving agent IDs.",
)
def test_agent(config_path: str, agents_dir: str) -> None:
    """Validate an agent config is loadable and the command is executable.

    CONFIG_PATH can be a path to a YAML file or an agent_id to look up
    in the agents directory.
    """
    resolved = _resolve_config_path(config_path, agents_dir)

    # ---- Step 1: Load YAML ------------------------------------------------
    all_ok = True
    try:
        cfg = AgentConfig.from_yaml(resolved)
        click.echo(f"Testing agent: {cfg.agent_id}")
        click.echo(_format_check("Config loads", True, "OK"))
    except Exception as exc:
        click.echo(f"Testing agent: {resolved}")
        click.echo(_format_check("Config loads", False, str(exc)))
        click.echo()
        click.echo("Agent config is invalid.")
        raise SystemExit(1)

    # ---- Step 2: Required env vars ----------------------------------------
    for var in cfg.requires_env:
        is_set = bool(os.environ.get(var))
        detail = "set" if is_set else "NOT set"
        click.echo(_format_check(var, is_set, detail))
        if not is_set:
            all_ok = False

    # ---- Step 3: Command executable ---------------------------------------
    if cfg.command:
        cmd_name = cfg.command[0]
        found = shutil.which(cmd_name) or os.path.isfile(cmd_name)
        detail = f"{cmd_name} found" if found else f"{cmd_name} not found"
        click.echo(_format_check("Command executable", bool(found), detail))
        if not found:
            all_ok = False
    else:
        click.echo(_format_check("Command executable", False, "no command defined"))
        all_ok = False

    click.echo()
    if all_ok:
        click.echo("Agent config is valid.")
    else:
        click.echo("Agent config has issues (see above).")
        raise SystemExit(1)


@agent.command("create")
@click.option(
    "--agents-dir",
    default="agents",
    help="Directory to save the generated config.",
)
def create_agent(agents_dir: str) -> None:
    """Interactive wizard to generate a new agent YAML config."""
    backends = ["anthropic", "openai-compatible", "claude-agent-sdk"]

    # 1. Backend
    backend = click.prompt(
        "Backend",
        type=click.Choice(backends, case_sensitive=False),
    )

    # 2. Model name
    default_model = _DEFAULT_MODELS.get(backend, "")
    model_name = click.prompt("Model name", default=default_model)

    # 3. Agent ID
    default_id = f"{backend}-{model_name}".replace("/", "-").replace(".", "-")
    agent_id = click.prompt("Agent ID", default=default_id)

    # 4. Optional fields for openai-compatible
    base_url: str | None = None
    api_key_value: str | None = None
    if backend == "openai-compatible":
        base_url = click.prompt(
            "Base URL", default="http://localhost:11434/v1"
        )
        api_key_value = click.prompt("API key value", default="ollama")

    # 5. Output path
    default_path = str(Path(agents_dir) / f"{agent_id}.yaml")
    output_path = click.prompt("Save to", default=default_path)

    # ---- Build the YAML data ------------------------------------------------
    requires_env = _REQUIRED_ENV.get(backend, [])
    # If using openai-compatible with a non-default API key, require OPENAI_API_KEY
    # unless the user set a literal key (like "ollama" for local)
    if backend == "openai-compatible" and api_key_value and api_key_value != "ollama":
        requires_env = ["OPENAI_API_KEY"]
    elif backend == "openai-compatible" and api_key_value == "ollama":
        requires_env = []

    script = _AGENT_SCRIPTS[backend]

    # Build the command list
    command: list[str] = ["python3", script, "--model", model_name]
    if base_url:
        command.extend(["--base-url", base_url])
    if api_key_value:
        command.extend(["--api-key", api_key_value])

    # Build description
    if backend == "anthropic":
        description = f"{model_name} via Anthropic API"
    elif backend == "claude-agent-sdk":
        description = f"{model_name} via Claude Agent SDK"
    elif backend == "openai-compatible" and base_url and "localhost" in base_url:
        description = f"{model_name} via local OpenAI-compatible endpoint"
    else:
        description = f"{model_name} via OpenAI-compatible API"

    data: dict = {
        "adapter": "subprocess",
        "agent_id": agent_id,
        "description": description,
        "backend": backend,
        "model_name": model_name,
        "requires_env": requires_env,
        "command": command,
        "timeout_buffer_seconds": 60,
    }

    # ---- Write the file -----------------------------------------------------
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)

    click.echo(f"\nAgent config saved to: {out}")
