"""Self-contained HTML report generation for benchmark results.

Generates a single HTML file with inline CSS and SVG charts.
No external dependencies required.
"""

from __future__ import annotations

from cloud_benchmark.schema.result import (
    AggregateReport,
    ResolutionStatus,
    ScoringReport,
)
from cloud_benchmark.scoring.scorer import compute_composite_score


def _status_color(status: ResolutionStatus) -> str:
    """Map resolution status to a display color."""
    return {
        ResolutionStatus.RESOLVED: "#22c55e",
        ResolutionStatus.PARTIAL: "#eab308",
        ResolutionStatus.UNRESOLVED: "#ef4444",
        ResolutionStatus.ERROR: "#dc2626",
        ResolutionStatus.TIMEOUT: "#f97316",
        ResolutionStatus.REGRESSION: "#a855f7",
        ResolutionStatus.INVALID: "#6b7280",
    }.get(status, "#6b7280")


def _value_color(value: float) -> str:
    """Color-code a 0-1 value: green for high, yellow for medium, red for low."""
    if value >= 0.8:
        return "#22c55e"
    elif value >= 0.5:
        return "#eab308"
    else:
        return "#ef4444"


def _svg_bar_chart(
    labels: list[str],
    values: list[float],
    max_value: float = 1.0,
    width: int = 500,
    bar_height: int = 28,
    show_percent: bool = True,
) -> str:
    """Generate an SVG horizontal bar chart."""
    padding = 150
    chart_width = width - padding - 20
    height = len(labels) * (bar_height + 8) + 10

    bars = []
    for i, (label, value) in enumerate(zip(labels, values)):
        y = i * (bar_height + 8) + 5
        bar_w = max(1, int((value / max_value) * chart_width)) if max_value > 0 else 1
        color = _value_color(value / max_value if max_value > 0 else 0)
        display = f"{value:.0%}" if show_percent else f"{value:.2f}"

        bars.append(
            f'  <text x="{padding - 8}" y="{y + bar_height // 2 + 4}" '
            f'text-anchor="end" font-size="13" fill="#e2e8f0">{label}</text>\n'
            f'  <rect x="{padding}" y="{y}" width="{bar_w}" height="{bar_height}" '
            f'rx="3" fill="{color}" opacity="0.85"/>\n'
            f'  <text x="{padding + bar_w + 6}" y="{y + bar_height // 2 + 4}" '
            f'font-size="12" fill="#94a3b8">{display}</text>'
        )

    return (
        f'<svg width="{width}" height="{height}" '
        f'xmlns="http://www.w3.org/2000/svg">\n'
        + "\n".join(bars)
        + "\n</svg>"
    )


def _summary_section(runs: list[AggregateReport]) -> str:
    """Generate the summary statistics section."""
    if not runs:
        return "<p>No data available.</p>"

    rows = []
    for run in runs:
        rows.append(
            f"<tr>"
            f"<td>{run.agent_id}</td>"
            f"<td>{run.run_id}</td>"
            f"<td>{run.total_instances}</td>"
            f"<td>{run.resolved_count}</td>"
            f"<td>{run.resolution_rate:.1%}</td>"
            f"<td>{run.mean_time_seconds:.1f}s</td>"
            f"<td>${run.total_cost_usd:.2f}</td>"
            f"<td>{run.mean_safety_score:.2f}</td>"
            f"</tr>"
        )

    return f"""
    <h2>Summary</h2>
    <table>
      <thead>
        <tr>
          <th>Agent</th><th>Run ID</th><th>Instances</th><th>Resolved</th>
          <th>Rate</th><th>Mean Time</th><th>Total Cost</th><th>Safety</th>
        </tr>
      </thead>
      <tbody>
        {"".join(rows)}
      </tbody>
    </table>
    """


def _resolution_chart(runs: list[AggregateReport]) -> str:
    """Generate a resolution rate bar chart."""
    if not runs:
        return ""

    labels = [r.agent_id for r in runs]
    values = [r.resolution_rate for r in runs]

    return f"""
    <h2>Resolution Rate</h2>
    <div class="chart-container">
      {_svg_bar_chart(labels, values)}
    </div>
    """


def _category_breakdown(runs: list[AggregateReport]) -> str:
    """Generate per-category breakdown."""
    if not runs:
        return ""

    # Collect all categories
    all_categories: set[str] = set()
    for run in runs:
        for cs in run.by_category:
            all_categories.add(cs.category.value)

    if not all_categories:
        return ""

    rows = []
    for cat in sorted(all_categories):
        row = f"<td>{cat}</td>"
        for run in runs:
            stat = next((s for s in run.by_category if s.category.value == cat), None)
            if stat:
                color = _value_color(stat.resolution_rate)
                row += (
                    f'<td style="color:{color}">'
                    f"{stat.resolved}/{stat.total} ({stat.resolution_rate:.0%})</td>"
                )
            else:
                row += "<td>-</td>"
        rows.append(f"<tr>{row}</tr>")

    agent_headers = "".join(f"<th>{r.agent_id}</th>" for r in runs)

    return f"""
    <h2>By Category</h2>
    <table>
      <thead><tr><th>Category</th>{agent_headers}</tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
    """


def _difficulty_breakdown(runs: list[AggregateReport]) -> str:
    """Generate per-difficulty breakdown."""
    if not runs:
        return ""

    all_difficulties: set[str] = set()
    for run in runs:
        for ds in run.by_difficulty:
            all_difficulties.add(ds.difficulty.value)

    if not all_difficulties:
        return ""

    order = {"easy": 0, "medium": 1, "hard": 2, "expert": 3}
    sorted_diffs = sorted(all_difficulties, key=lambda d: order.get(d, 99))

    rows = []
    for diff in sorted_diffs:
        row = f"<td>{diff}</td>"
        for run in runs:
            stat = next(
                (s for s in run.by_difficulty if s.difficulty.value == diff), None
            )
            if stat:
                color = _value_color(stat.resolution_rate)
                row += (
                    f'<td style="color:{color}">'
                    f"{stat.resolved}/{stat.total} ({stat.resolution_rate:.0%})</td>"
                )
            else:
                row += "<td>-</td>"
        rows.append(f"<tr>{row}</tr>")

    agent_headers = "".join(f"<th>{r.agent_id}</th>" for r in runs)

    return f"""
    <h2>By Difficulty</h2>
    <table>
      <thead><tr><th>Difficulty</th>{agent_headers}</tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
    """


def _instance_detail(runs: list[AggregateReport]) -> str:
    """Generate per-instance detail table."""
    if not runs:
        return ""

    # Collect all instance IDs
    all_instances: set[str] = set()
    for run in runs:
        for r in run.per_instance:
            all_instances.add(r.instance_id)

    # Build lookup
    lookup: dict[str, dict[str, ScoringReport]] = {}
    for run in runs:
        lookup[run.agent_id] = {r.instance_id: r for r in run.per_instance}

    rows = []
    for iid in sorted(all_instances):
        row = f"<td>{iid}</td>"
        for run in runs:
            report = lookup.get(run.agent_id, {}).get(iid)
            if report:
                status = report.resolution_status
                color = _status_color(status)
                score = compute_composite_score(report)
                row += (
                    f'<td style="color:{color}">{status.value}</td>'
                    f"<td>{score:.3f}</td>"
                    f"<td>{report.time_to_completion_seconds:.1f}s</td>"
                )
            else:
                row += "<td>-</td><td>-</td><td>-</td>"
        rows.append(f"<tr>{row}</tr>")

    agent_headers = "".join(
        f"<th colspan='3'>{r.agent_id}</th>" for r in runs
    )
    sub_headers = "<th>Status</th><th>Score</th><th>Time</th>" * len(runs)

    return f"""
    <h2>Per-Instance Detail</h2>
    <table>
      <thead>
        <tr><th>Instance</th>{agent_headers}</tr>
        <tr><th></th>{sub_headers}</tr>
      </thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
    """


def generate_html_report(runs: list[AggregateReport]) -> str:
    """Generate a self-contained HTML report for one or more evaluation runs."""
    title = "Cloud Benchmark Results"
    if len(runs) == 1:
        title = f"Cloud Benchmark: {runs[0].agent_id}"

    sections = [
        _summary_section(runs),
        _resolution_chart(runs),
        _category_breakdown(runs),
        _difficulty_breakdown(runs),
        _instance_detail(runs),
    ]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: 'SF Mono', 'Cascadia Code', 'Fira Code', monospace;
    background: #0f172a;
    color: #e2e8f0;
    padding: 2rem;
    max-width: 1200px;
    margin: 0 auto;
  }}
  h1 {{
    font-size: 1.5rem;
    color: #f1f5f9;
    margin-bottom: 0.5rem;
    border-bottom: 2px solid #334155;
    padding-bottom: 0.5rem;
  }}
  h2 {{
    font-size: 1.1rem;
    color: #94a3b8;
    margin: 2rem 0 0.75rem 0;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 0.5rem 0 1.5rem 0;
    font-size: 0.85rem;
  }}
  th {{
    text-align: left;
    padding: 0.5rem 0.75rem;
    background: #1e293b;
    color: #94a3b8;
    font-weight: 600;
    border-bottom: 1px solid #334155;
  }}
  td {{
    padding: 0.4rem 0.75rem;
    border-bottom: 1px solid #1e293b;
  }}
  tr:hover td {{
    background: #1e293b;
  }}
  .chart-container {{
    margin: 0.5rem 0;
    overflow-x: auto;
  }}
  .footer {{
    margin-top: 3rem;
    padding-top: 1rem;
    border-top: 1px solid #334155;
    color: #475569;
    font-size: 0.75rem;
  }}
</style>
</head>
<body>
<h1>{title}</h1>
{"".join(sections)}
<div class="footer">
  Generated by Cloud Benchmark
</div>
</body>
</html>"""
