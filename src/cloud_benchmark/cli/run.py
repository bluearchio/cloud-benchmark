"""CLI commands for running evaluations."""

from __future__ import annotations

import uuid
from pathlib import Path

import click

from cloud_benchmark.schema.config import (
    AgentConfig,
    RunConfig,
    SandboxConfig,
    SandboxType,
)

# The default quick-run instance: cheapest, most reliable for first-time users.
_QUICK_INSTANCE_ID = "iam-overperm-001"

# Preferred agent_id substrings for --quick auto-selection, cheapest first.
_QUICK_AGENT_PREFERENCE = ["haiku", "gpt-4o-mini", "llama", "sonnet"]


def _resolve_agent(agent_value: str, agents_dir: str) -> AgentConfig:
    """Resolve an --agent value to an AgentConfig.

    If the value looks like a file path (contains '/' or ends with .yaml/.yml),
    load it directly.  Otherwise treat it as an agent_id and scan *agents_dir*.
    """
    if "/" in agent_value or agent_value.endswith((".yaml", ".yml")):
        path = Path(agent_value)
        if not path.exists():
            raise click.ClickException(f"Agent config file not found: {agent_value}")
        return AgentConfig.from_yaml(path)

    available = AgentConfig.discover(agents_dir)
    for cfg in available:
        if cfg.agent_id == agent_value:
            return cfg

    ids = [c.agent_id for c in available]
    id_list = ", ".join(ids) if ids else "(none found)"
    raise click.ClickException(
        f"Agent '{agent_value}' not found. Available agents: {id_list}"
    )


def _pick_quick_agent(agents_dir: str) -> AgentConfig:
    """Auto-select the cheapest / most-reliable agent for --quick."""
    available = AgentConfig.discover(agents_dir)
    if not available:
        raise click.ClickException(
            f"No agent configs found in '{agents_dir}/'. "
            "Create one or pass --agent explicitly."
        )

    for pref in _QUICK_AGENT_PREFERENCE:
        for cfg in available:
            if pref in cfg.agent_id.lower():
                return cfg

    return available[0]


@click.command()
@click.option("--sandbox", type=click.Choice(["localstack", "aws"]), default="localstack")
@click.option("--instance-ids", help="Comma-separated instance IDs to evaluate")
@click.option(
    "--agent",
    "agent_value",
    type=str,
    default=None,
    help="Agent config YAML path or agent_id name (e.g. claude-haiku-4-5)",
)
@click.option("--predictions", type=click.Path(exists=True), help="JSONL predictions for replay")
@click.option("--instances-dir", default="instances", help="Path to instances directory")
@click.option("--agents-dir", default="agents", help="Path to agent configs directory")
@click.option("--max-workers", default=1, type=int, help="Parallel instance limit")
@click.option("--run-id", help="Custom run identifier")
@click.option("--output-dir", default="results", help="Output directory for results")
@click.option("--dry-run", is_flag=True, help="Validate without deploying")
@click.option("--quick", is_flag=True, help="Quick-start: auto-select easiest instance and cheapest agent")
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
def run(
    sandbox: str,
    instance_ids: str | None,
    agent_value: str | None,
    predictions: str | None,
    instances_dir: str,
    agents_dir: str,
    max_workers: int,
    run_id: str | None,
    output_dir: str,
    dry_run: bool,
    quick: bool,
    verbose: bool,
) -> None:
    """Execute benchmark evaluations."""
    import structlog

    if verbose:
        structlog.configure(
            wrapper_class=structlog.make_filtering_bound_logger(0),
        )

    # --quick: fill in defaults for instance_ids and agent if not provided
    if quick:
        if not instance_ids:
            instance_ids = _QUICK_INSTANCE_ID
            click.echo(f"[quick] Instance: {instance_ids}")

        if not agent_value and not predictions:
            agent_config = _pick_quick_agent(agents_dir)
            click.echo(f"[quick] Agent:    {agent_config.agent_id}")

    # Build run config
    sandbox_type = SandboxType(sandbox)
    config = RunConfig(
        run_id=run_id or f"run-{uuid.uuid4().hex[:8]}",
        sandbox=SandboxConfig(type=sandbox_type),
        instances_dir=instances_dir,
        instance_ids=instance_ids.split(",") if instance_ids else None,
        max_workers=max_workers,
        output_dir=output_dir,
        verbose=verbose,
        localstack_only=(sandbox_type == SandboxType.LOCALSTACK),
    )

    # Load agent adapter
    if agent_value:
        agent_config = _resolve_agent(agent_value, agents_dir)
        agent = _create_agent(agent_config)
    elif quick and not predictions:
        # agent_config was already set by _pick_quick_agent above
        agent = _create_agent(agent_config)  # type: ignore[possibly-undefined]
    elif predictions:
        click.echo("Replay mode not yet implemented.")
        raise SystemExit(1)
    else:
        click.echo("Error: either --agent, --predictions, or --quick is required.", err=True)
        raise SystemExit(1)

    if dry_run:
        click.echo(f"Dry run: would evaluate with config:")
        click.echo(f"  Run ID: {config.run_id}")
        click.echo(f"  Sandbox: {config.sandbox.type.value}")
        click.echo(f"  Agent: {agent.agent_id()}")
        click.echo(f"  Instances dir: {config.instances_dir}")
        click.echo(f"  Instance IDs: {config.instance_ids}")
        return

    # Run evaluation
    from cloud_benchmark.harness.runner import EvaluationRunner
    from cloud_benchmark.scoring.aggregator import format_summary
    from cloud_benchmark.storage.local import LocalStorage

    runner = EvaluationRunner(config=config, agent=agent)
    report = runner.run()

    # Save results
    storage = LocalStorage(base_dir=output_dir)
    run_dir = storage.save_run(report)

    # Print summary
    click.echo("\n" + "=" * 60)
    click.echo(format_summary(report.per_instance, report.agent_id))
    click.echo("=" * 60)
    click.echo(f"\nResults saved to: {run_dir}")


def _create_agent(config: AgentConfig) -> "AgentAdapter":  # noqa: F821
    """Create an agent adapter from config."""
    from cloud_benchmark.agents.base import AgentAdapter
    from cloud_benchmark.agents.subprocess_adapter import SubprocessAdapter
    from cloud_benchmark.schema.config import AgentAdapterType

    if config.adapter == AgentAdapterType.SUBPROCESS:
        return SubprocessAdapter(
            agent_id_str=config.agent_id,
            command=config.command,
            env=config.env,
            timeout_buffer_seconds=config.timeout_buffer_seconds,
        )
    else:
        raise ValueError(f"Unsupported adapter type: {config.adapter}")
