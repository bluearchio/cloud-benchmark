"""Terraform CLI wrapper for programmatic infrastructure management."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger()


@dataclass
class TerraformResult:
    """Result of a Terraform command execution."""

    success: bool
    command: str
    return_code: int
    stdout: str
    stderr: str
    duration_seconds: float = 0.0


class TerraformError(Exception):
    """Raised when a Terraform command fails."""

    def __init__(self, result: TerraformResult):
        self.result = result
        super().__init__(
            f"Terraform command failed (rc={result.return_code}): {result.stderr[:500]}"
        )


class TerraformExecutor:
    """Wraps Terraform CLI for programmatic init/plan/apply/destroy.

    Supports both real Terraform and tflocal (for LocalStack) via the
    use_localstack flag, which simply changes the binary name.
    """

    def __init__(
        self,
        working_dir: str | Path,
        use_localstack: bool = False,
        env_vars: dict[str, str] | None = None,
    ):
        self.working_dir = Path(working_dir)
        self.use_localstack = use_localstack
        self._binary = "tflocal" if use_localstack else "terraform"
        self._env_vars = env_vars or {}

    def _run(
        self,
        args: list[str],
        timeout: int | None = 600,
        capture_json: bool = False,
    ) -> TerraformResult:
        """Execute a Terraform command and return the result."""
        import os
        import time

        cmd = [self._binary, *args]
        cmd_str = " ".join(cmd)

        env = {**os.environ, **self._env_vars}
        if capture_json:
            # Some tf commands don't support -json in args, we handle per-method
            pass

        logger.info("terraform.exec", cmd=cmd_str, working_dir=str(self.working_dir))
        start = time.monotonic()

        try:
            proc = subprocess.run(
                cmd,
                cwd=self.working_dir,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - start
            return TerraformResult(
                success=False,
                command=cmd_str,
                return_code=-1,
                stdout="",
                stderr=f"Command timed out after {timeout}s",
                duration_seconds=elapsed,
            )
        except FileNotFoundError:
            elapsed = time.monotonic() - start
            return TerraformResult(
                success=False,
                command=cmd_str,
                return_code=-1,
                stdout="",
                stderr=f"Binary not found: {self._binary}. "
                f"{'Install terraform-local (pip install terraform-local)' if self.use_localstack else 'Install terraform'}",
                duration_seconds=elapsed,
            )

        elapsed = time.monotonic() - start
        result = TerraformResult(
            success=proc.returncode == 0,
            command=cmd_str,
            return_code=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            duration_seconds=elapsed,
        )

        if result.success:
            logger.info("terraform.success", cmd=cmd_str, duration=f"{elapsed:.1f}s")
        else:
            logger.warning(
                "terraform.failed",
                cmd=cmd_str,
                rc=proc.returncode,
                stderr=proc.stderr[:200],
            )

        return result

    def init(self, backend_config: dict[str, str] | None = None) -> TerraformResult:
        """Run terraform init."""
        args = ["init", "-input=false", "-no-color"]
        if backend_config:
            for key, value in backend_config.items():
                args.append(f"-backend-config={key}={value}")
        return self._run(args)

    def plan(
        self,
        variables: dict[str, Any] | None = None,
        plan_file: str | None = None,
    ) -> TerraformResult:
        """Run terraform plan."""
        args = ["plan", "-input=false", "-no-color"]
        if variables:
            for key, value in variables.items():
                args.append(f"-var={key}={value}")
        if plan_file:
            args.append(f"-out={plan_file}")
        return self._run(args)

    def apply(
        self,
        variables: dict[str, Any] | None = None,
        auto_approve: bool = True,
        plan_file: str | None = None,
        timeout: int | None = 600,
    ) -> TerraformResult:
        """Run terraform apply."""
        args = ["apply", "-input=false", "-no-color"]
        if auto_approve:
            args.append("-auto-approve")
        if variables and not plan_file:
            for key, value in variables.items():
                args.append(f"-var={key}={value}")
        if plan_file:
            args.append(plan_file)
        return self._run(args, timeout=timeout)

    def destroy(
        self,
        variables: dict[str, Any] | None = None,
        auto_approve: bool = True,
        timeout: int | None = 600,
    ) -> TerraformResult:
        """Run terraform destroy."""
        args = ["destroy", "-input=false", "-no-color"]
        if auto_approve:
            args.append("-auto-approve")
        if variables:
            for key, value in variables.items():
                args.append(f"-var={key}={value}")
        return self._run(args, timeout=timeout)

    def output(self) -> dict[str, Any]:
        """Get Terraform outputs as a dictionary.

        Returns a dict mapping output names to their values.
        """
        result = self._run(["output", "-json", "-no-color"])
        if not result.success:
            raise TerraformError(result)

        try:
            raw_outputs = json.loads(result.stdout)
        except json.JSONDecodeError as e:
            raise TerraformError(result) from e

        # Terraform outputs are nested: {"key": {"value": ..., "type": ...}}
        return {key: val.get("value", val) for key, val in raw_outputs.items()}

    def state_pull(self) -> str:
        """Pull the current Terraform state as a JSON string."""
        result = self._run(["state", "pull"])
        if not result.success:
            raise TerraformError(result)
        return result.stdout

    def state_push(self, state_json: str) -> TerraformResult:
        """Push a Terraform state (used for state restore)."""
        # Write state to temp file, then push
        import tempfile

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".tfstate", delete=False, dir=self.working_dir
        ) as f:
            f.write(state_json)
            temp_path = f.name

        try:
            return self._run(["state", "push", temp_path])
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def validate(self) -> TerraformResult:
        """Run terraform validate."""
        return self._run(["validate", "-no-color"])
