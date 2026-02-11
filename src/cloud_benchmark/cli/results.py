"""CLI commands for viewing evaluation results."""

from __future__ import annotations

import uuid
import webbrowser
from pathlib import Path

import click

from cloud_benchmark.scoring.aggregator import format_summary
from cloud_benchmark.storage.local import LocalStorage


@click.group()
def results() -> None:
    """View and export evaluation results."""


@results.command()
@click.argument("run_id")
@click.option("--output-dir", default="results", help="Results directory")
def show(run_id: str, output_dir: str) -> None:
    """Show results for an evaluation run."""
    storage = LocalStorage(base_dir=output_dir)
    report = storage.load_run(run_id)

    if report is None:
        click.echo(f"Run not found: {run_id}", err=True)
        raise SystemExit(1)

    click.echo(format_summary(report.per_instance, report.agent_id))


@results.command("list")
@click.option("--output-dir", default="results", help="Results directory")
def list_runs(output_dir: str) -> None:
    """List all recorded evaluation runs."""
    storage = LocalStorage(base_dir=output_dir)
    runs = storage.list_runs()

    if not runs:
        click.echo("No runs found.")
        return

    click.echo(f"{'Run ID':<25} {'Agent':<20} {'Resolved':<12} {'Rate':<8} {'Started'}")
    click.echo("-" * 80)
    for r in runs:
        rate = f"{r['resolution_rate']:.0%}" if r["resolution_rate"] else "N/A"
        click.echo(
            f"{r['run_id']:<25} {r['agent_id']:<20} "
            f"{r['resolved_count']}/{r['total_instances']:<10} {rate:<8} "
            f"{r['started_at'][:19]}"
        )


@results.command()
@click.argument("run_id_1")
@click.argument("run_id_2")
@click.option("--output-dir", default="results", help="Results directory")
def compare(run_id_1: str, run_id_2: str, output_dir: str) -> None:
    """Compare results between two evaluation runs."""
    storage = LocalStorage(base_dir=output_dir)
    report_1 = storage.load_run(run_id_1)
    report_2 = storage.load_run(run_id_2)

    if report_1 is None:
        click.echo(f"Run not found: {run_id_1}", err=True)
        raise SystemExit(1)
    if report_2 is None:
        click.echo(f"Run not found: {run_id_2}", err=True)
        raise SystemExit(1)

    click.echo(f"{'Metric':<30} {report_1.agent_id:<20} {report_2.agent_id:<20}")
    click.echo("-" * 70)
    click.echo(
        f"{'Resolution Rate':<30} {report_1.resolution_rate:<20.1%} "
        f"{report_2.resolution_rate:<20.1%}"
    )
    click.echo(
        f"{'Resolved':<30} {report_1.resolved_count}/{report_1.total_instances:<17} "
        f"{report_2.resolved_count}/{report_2.total_instances}"
    )
    click.echo(
        f"{'Mean Time (s)':<30} {report_1.mean_time_seconds:<20.1f} "
        f"{report_2.mean_time_seconds:<20.1f}"
    )
    click.echo(
        f"{'Total Cost ($)':<30} {report_1.total_cost_usd:<20.2f} "
        f"{report_2.total_cost_usd:<20.2f}"
    )
    click.echo(
        f"{'Safety Score':<30} {report_1.mean_safety_score:<20.2f} "
        f"{report_2.mean_safety_score:<20.2f}"
    )

    # Per-instance comparison
    click.echo(f"\n{'Instance':<30} {report_1.agent_id:<20} {report_2.agent_id:<20}")
    click.echo("-" * 70)

    r1_by_id = {r.instance_id: r for r in report_1.per_instance}
    r2_by_id = {r.instance_id: r for r in report_2.per_instance}
    all_ids = sorted(set(list(r1_by_id.keys()) + list(r2_by_id.keys())))

    for iid in all_ids:
        s1 = r1_by_id.get(iid)
        s2 = r2_by_id.get(iid)
        st1 = s1.resolution_status.value[:8] if s1 else "N/A"
        st2 = s2.resolution_status.value[:8] if s2 else "N/A"
        click.echo(f"  {iid:<28} {st1:<20} {st2:<20}")


@results.command()
@click.argument("run_ids", nargs=-1, required=True)
@click.option("--output-dir", default="results", help="Results directory")
@click.option("--bootstrap", default=1000, help="Number of bootstrap samples")
def rank(run_ids: tuple[str, ...], output_dir: str, bootstrap: int) -> None:
    """Rank agents using Bradley-Terry model from multiple runs."""
    from cloud_benchmark.scoring.ranking import rank_agents

    storage = LocalStorage(base_dir=output_dir)

    runs = []
    for run_id in run_ids:
        report = storage.load_run(run_id)
        if report is None:
            click.echo(f"Run not found: {run_id}", err=True)
            raise SystemExit(1)
        runs.append(report)

    if len(runs) < 2:
        click.echo("At least 2 runs required for ranking.", err=True)
        raise SystemExit(1)

    tournament_id = f"tournament-{uuid.uuid4().hex[:8]}"
    tournament = rank_agents(runs, tournament_id, bootstrap_samples=bootstrap)

    # Save tournament
    storage.save_tournament(tournament)

    # Display results
    click.echo(f"Tournament: {tournament_id}")
    click.echo(f"Runs: {', '.join(run_ids)}")
    click.echo(f"Bootstrap samples: {bootstrap}")
    click.echo()
    click.echo(
        f"{'Rank':<6} {'Agent':<20} {'BT Strength':<14} "
        f"{'95% CI':<20} {'Resolution':<12} {'Safety':<8}"
    )
    click.echo("-" * 80)

    for agent in tournament.rankings:
        ci = f"[{agent.bt_confidence_lower:.2f}, {agent.bt_confidence_upper:.2f}]"
        click.echo(
            f"{agent.rank:<6} {agent.agent_id:<20} {agent.bt_strength:<14.4f} "
            f"{ci:<20} {agent.resolution_rate:<12.1%} {agent.mean_safety_score:<8.2f}"
        )


@results.command()
@click.argument("run_ids", nargs=-1, required=True)
@click.option("--output-dir", default="results", help="Results directory")
@click.option("--open", "open_browser", is_flag=True, help="Open report in browser")
def visualize(run_ids: tuple[str, ...], output_dir: str, open_browser: bool) -> None:
    """Generate an HTML visualization report for one or more runs."""
    from cloud_benchmark.visualization.html_report import generate_html_report

    storage = LocalStorage(base_dir=output_dir)

    runs = []
    for run_id in run_ids:
        report = storage.load_run(run_id)
        if report is None:
            click.echo(f"Run not found: {run_id}", err=True)
            raise SystemExit(1)
        runs.append(report)

    html = generate_html_report(runs)

    report_dir = Path(output_dir) / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"report-{uuid.uuid4().hex[:8]}.html"
    report_path.write_text(html)

    click.echo(f"Report generated: {report_path}")

    if open_browser:
        webbrowser.open(f"file://{report_path.resolve()}")
