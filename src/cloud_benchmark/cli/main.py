"""Root CLI entry point for cloud-benchmark."""

import click

from cloud_benchmark.cli.agent import agent
from cloud_benchmark.cli.doctor import doctor
from cloud_benchmark.cli.instance import instance
from cloud_benchmark.cli.run import run
from cloud_benchmark.cli.results import results


@click.group()
@click.version_option(package_name="cloud-benchmark")
def cli() -> None:
    """Cloud Benchmark: evaluate AI agents on AWS infrastructure tasks."""


cli.add_command(agent)
cli.add_command(doctor)
cli.add_command(instance)
cli.add_command(run)
cli.add_command(results)
