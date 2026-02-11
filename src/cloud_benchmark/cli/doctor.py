"""CLI command for checking environment prerequisites."""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

import click


# Checks are (label, is_critical) pairs; results are (passed, detail)
_PASS = "\u2713"
_FAIL = "\u2717"


def _check_python() -> tuple[bool, str]:
    """Check Python >= 3.11."""
    version = sys.version_info
    version_str = f"{version[0]}.{version[1]}.{version[2]}"
    ok = (version[0], version[1]) >= (3, 11)
    return ok, version_str


def _check_docker() -> tuple[bool, str]:
    """Check that Docker daemon is running."""
    try:
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            timeout=10,
        )
        if result.returncode == 0:
            return True, "running"
        return False, "not running"
    except FileNotFoundError:
        return False, "not installed"
    except subprocess.TimeoutExpired:
        return False, "timed out"
    except Exception:
        return False, "error"


def _check_localstack() -> tuple[bool, str]:
    """Check that LocalStack is reachable."""
    try:
        req = urllib.request.Request(
            "http://localhost:4566/_localstack/health",
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            if resp.status == 200:
                return True, "running"
            return False, f"status {resp.status}"
    except (urllib.error.URLError, OSError):
        return False, "not running"
    except Exception:
        return False, "error"


def _check_binary(name: str) -> tuple[bool, str]:
    """Check that a binary is on PATH."""
    path = shutil.which(name)
    if path:
        return True, "found"
    return False, "not found"


def _check_import(module_name: str) -> tuple[bool, str]:
    """Check if a Python module can be imported."""
    try:
        importlib.import_module(module_name)
        return True, "installed"
    except ImportError:
        return False, "not installed (run: pip install cloud-benchmark[agents])"


def _check_env_var(var_name: str) -> tuple[bool, str]:
    """Check if an environment variable is set."""
    if os.environ.get(var_name):
        return True, "set"
    return False, "not set"


def _format_line(label: str, passed: bool, detail: str) -> str:
    """Format a single check line with dot-leader alignment."""
    mark = _PASS if passed else _FAIL
    # Pad label with dots to column 30, then show mark and detail
    dots_needed = max(1, 30 - len(label))
    dots = " " + "." * dots_needed
    return f"  {label}{dots} {mark} {detail}"


@click.command()
def doctor() -> None:
    """Check environment prerequisites for cloud-benchmark."""
    click.echo("Cloud Benchmark Doctor")
    click.echo("======================")
    click.echo()

    checks: list[tuple[str, bool, tuple[bool, str]]] = [
        # (label, is_critical, (passed, detail))
        ("Python 3.11+", True, _check_python()),
        ("Docker", True, _check_docker()),
        ("LocalStack", False, _check_localstack()),
        ("tflocal", False, _check_binary("tflocal")),
        ("terraform", False, _check_binary("terraform")),
        ("anthropic SDK", False, _check_import("anthropic")),
        ("openai SDK", False, _check_import("openai")),
        ("claude-agent-sdk", False, _check_import("claude_agent_sdk")),
        ("ANTHROPIC_API_KEY", False, _check_env_var("ANTHROPIC_API_KEY")),
        ("OPENAI_API_KEY", False, _check_env_var("OPENAI_API_KEY")),
    ]

    total = len(checks)
    passed_count = 0
    critical_failed = False

    for label, is_critical, (passed, detail) in checks:
        click.echo(_format_line(label, passed, detail))
        if passed:
            passed_count += 1
        elif is_critical:
            critical_failed = True

    click.echo()
    click.echo(f"Summary: {passed_count}/{total} checks passed")

    if critical_failed:
        raise SystemExit(1)
