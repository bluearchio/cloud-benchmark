"""CLI commands for managing benchmark instances."""

from __future__ import annotations

from pathlib import Path

import click

from cloud_benchmark.schema.instance import BenchmarkInstance, Category, Difficulty


@click.group()
def instance() -> None:
    """Manage benchmark instances."""


@instance.command("list")
@click.option("--category", type=click.Choice([c.value for c in Category]), help="Filter by category")
@click.option("--difficulty", type=click.Choice([d.value for d in Difficulty]), help="Filter by difficulty")
@click.option("--localstack", is_flag=True, help="Show only LocalStack-compatible instances")
@click.option("--instances-dir", default="instances", help="Path to instances directory")
def list_instances(
    category: str | None,
    difficulty: str | None,
    localstack: bool,
    instances_dir: str,
) -> None:
    """List all available benchmark instances."""
    base_path = Path(instances_dir)
    if not base_path.exists():
        click.echo(f"Instances directory not found: {base_path}", err=True)
        raise SystemExit(1)

    instances_found = 0
    for yaml_path in sorted(base_path.rglob("instance.yaml")):
        try:
            inst = BenchmarkInstance.from_yaml(yaml_path)
        except Exception as e:
            click.echo(f"  [WARN] Skipping {yaml_path}: {e}", err=True)
            continue

        if category and inst.category.value != category:
            continue
        if difficulty and inst.difficulty.value != difficulty:
            continue
        if localstack and not inst.localstack.compatible:
            continue

        ls_marker = " [LS]" if inst.localstack.compatible else ""
        click.echo(
            f"  {inst.instance_id:<30} {inst.category.value:<20} "
            f"{inst.difficulty.value:<10}{ls_marker}"
        )
        instances_found += 1

    if instances_found == 0:
        click.echo("No instances found matching filters.")
    else:
        click.echo(f"\n{instances_found} instance(s) found.")


@instance.command()
@click.argument("path", type=click.Path(exists=True))
def validate(path: str) -> None:
    """Validate an instance definition.

    PATH is the directory containing instance.yaml.
    """
    instance_dir = Path(path)
    yaml_path = instance_dir / "instance.yaml"
    if not yaml_path.exists():
        yaml_path = instance_dir
        instance_dir = yaml_path.parent

    # 1. Validate YAML schema
    click.echo(f"Validating {yaml_path}...")
    try:
        inst = BenchmarkInstance.from_yaml(yaml_path)
    except Exception as e:
        click.echo(f"  FAIL: Schema validation error: {e}", err=True)
        raise SystemExit(1)
    click.echo(f"  OK: Schema valid (instance_id={inst.instance_id})")

    # 2. Check Terraform directories exist
    errors = []
    baseline_dir = instance_dir / inst.infrastructure.baseline.terraform_dir
    if not baseline_dir.exists():
        errors.append(f"Baseline terraform dir not found: {baseline_dir}")
    else:
        tf_files = list(baseline_dir.glob("*.tf"))
        if not tf_files:
            errors.append(f"No .tf files in baseline dir: {baseline_dir}")
        else:
            click.echo(f"  OK: Baseline terraform dir ({len(tf_files)} .tf files)")

    if inst.infrastructure.fault_injection:
        fault_dir = instance_dir / inst.infrastructure.fault_injection.terraform_dir
        if not fault_dir.exists():
            errors.append(f"Fault injection terraform dir not found: {fault_dir}")
        else:
            tf_files = list(fault_dir.glob("*.tf"))
            if not tf_files:
                errors.append(f"No .tf files in fault dir: {fault_dir}")
            else:
                click.echo(f"  OK: Fault injection terraform dir ({len(tf_files)} .tf files)")

    # 3. Check verification checks
    click.echo(f"  OK: {len(inst.verification)} verification check(s)")
    click.echo(f"  OK: {len(inst.regression)} regression check(s)")

    # 4. Report constraints
    click.echo(f"  INFO: Time limit: {inst.constraints.time_limit_seconds}s")
    click.echo(f"  INFO: Cost limit: ${inst.constraints.max_cost_usd:.2f}")
    click.echo(f"  INFO: LocalStack compatible: {inst.localstack.compatible}")

    if errors:
        click.echo("\nErrors:", err=True)
        for err in errors:
            click.echo(f"  FAIL: {err}", err=True)
        raise SystemExit(1)

    click.echo("\nValidation passed.")


@instance.command()
@click.argument("instance_id")
@click.option("--instances-dir", default="instances", help="Path to instances directory")
def inspect(instance_id: str, instances_dir: str) -> None:
    """Show detailed information about an instance."""
    base_path = Path(instances_dir)
    for yaml_path in base_path.rglob("instance.yaml"):
        try:
            inst = BenchmarkInstance.from_yaml(yaml_path)
        except Exception:
            continue

        if inst.instance_id == instance_id:
            click.echo(f"Instance: {inst.instance_id}")
            click.echo(f"Version:  {inst.version}")
            click.echo(f"Category: {inst.category.value}")
            click.echo(f"Difficulty: {inst.difficulty.value}")
            click.echo(f"Tags: {', '.join(inst.tags)}")
            click.echo(f"\nProblem Statement:\n{inst.problem_statement}")
            click.echo(f"Time Limit: {inst.constraints.time_limit_seconds}s")
            click.echo(f"Cost Limit: ${inst.constraints.max_cost_usd:.2f}")
            click.echo(f"Allowed Services: {', '.join(inst.constraints.allowed_services)}")
            click.echo(f"\nVerification Checks ({len(inst.verification)}):")
            for check in inst.verification:
                click.echo(f"  - [{check.id}] {check.description}")
            click.echo(f"\nRegression Checks ({len(inst.regression)}):")
            for check in inst.regression:
                click.echo(f"  - [{check.id}] {check.description}")
            click.echo(f"\nLocalStack: {'Yes' if inst.localstack.compatible else 'No'}")
            if inst.localstack.notes:
                click.echo(f"  Note: {inst.localstack.notes}")
            return

    click.echo(f"Instance not found: {instance_id}", err=True)
    raise SystemExit(1)
