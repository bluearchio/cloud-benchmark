"""Evaluation pipeline: the 8-stage execution flow for a single instance."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Literal

import boto3
import structlog

from cloud_benchmark.agents.base import AgentAdapter, AgentInput, AgentOutput, AWSCredentials
from cloud_benchmark.harness.terraform import TerraformExecutor, TerraformError
from cloud_benchmark.logging.controllog import ControlLog
from cloud_benchmark.schema.instance import BenchmarkInstance
from cloud_benchmark.schema.result import CheckResult, ResolutionStatus, ScoringReport
from cloud_benchmark.verification.checker import VerificationChecker

logger = structlog.get_logger()


class PipelineStage(str, Enum):
    PROVISION = "provision"
    INJECT = "inject"
    PRE_VERIFY = "pre_verify"
    HANDOFF = "handoff"
    POST_VERIFY = "post_verify"
    SCORE = "score"
    TEARDOWN = "teardown"


@dataclass
class StageResult:
    """Result of a single pipeline stage."""

    stage: PipelineStage
    status: Literal["success", "failure", "skipped", "error"]
    duration_seconds: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class InstancePipeline:
    """Executes the full evaluation pipeline for a single benchmark instance.

    Stages:
    1. PROVISION  - terraform apply baseline/
    2. INJECT     - terraform apply fault/ (optional)
    3. PRE_VERIFY - verify checks FAIL, regression checks PASS
    4. HANDOFF    - invoke agent with scoped creds + problem statement
    5. POST_VERIFY - verify checks should PASS, regression checks still PASS
    6. SCORE      - compute scoring dimensions
    7. TEARDOWN   - terraform destroy
    """

    def __init__(
        self,
        instance: BenchmarkInstance,
        instance_dir: Path,
        agent: AgentAdapter,
        run_id: str,
        use_localstack: bool = True,
        boto_session: boto3.Session | None = None,
        localstack_endpoint: str = "http://localhost:4566",
        controllog: ControlLog | None = None,
    ):
        self.instance = instance
        self.instance_dir = instance_dir
        self.agent = agent
        self.run_id = run_id
        self.use_localstack = use_localstack
        self.boto_session = boto_session
        self.localstack_endpoint = localstack_endpoint
        self.controllog = controllog

        self._outputs: dict[str, Any] = {}
        self._stage_results: list[StageResult] = []
        self._verification_results: list[CheckResult] = []
        self._regression_results: list[CheckResult] = []
        self._agent_output: AgentOutput | None = None

    def _localstack_env_vars(self) -> dict[str, str]:
        """Build environment variables for LocalStack-compatible subprocess execution."""
        if not self.use_localstack:
            return {}
        return {
            "AWS_ENDPOINT_URL": self.localstack_endpoint,
            "AWS_ACCESS_KEY_ID": "test",
            "AWS_SECRET_ACCESS_KEY": "test",
            "AWS_DEFAULT_REGION": self.instance.infrastructure.baseline.variables.get("region", "us-east-1"),
        }

    def execute(self) -> ScoringReport:
        """Run all pipeline stages and return the scoring report."""
        try:
            self._run_provision()
            self._run_inject()
            self._run_pre_verify()
            self._run_handoff()
            self._run_post_verify()
            return self._run_score()
        except _PipelineAbort as e:
            return self._make_error_report(str(e))
        finally:
            self._run_teardown()

    def _log_intent(self, stage: str) -> None:
        if self.controllog:
            self.controllog.intent(
                self.run_id, self.instance.instance_id, f"stage.{stage}.start", stage=stage
            )

    def _log_result(self, stage: str, status: str, duration: float) -> None:
        if self.controllog:
            self.controllog.result(
                self.run_id,
                self.instance.instance_id,
                f"stage.{stage}.end",
                status=status,
                duration_seconds=duration,
                stage=stage,
            )

    def _run_provision(self) -> None:
        """Stage 1: Deploy baseline infrastructure."""
        stage = PipelineStage.PROVISION
        self._log_intent(stage.value)
        start = time.monotonic()

        baseline_dir = self.instance_dir / self.instance.infrastructure.baseline.terraform_dir
        env_vars = self._localstack_env_vars()

        tf = TerraformExecutor(
            working_dir=baseline_dir,
            use_localstack=self.use_localstack,
            env_vars=env_vars,
        )

        # Init
        result = tf.init()
        if not result.success:
            elapsed = time.monotonic() - start
            self._record_stage(stage, "failure", elapsed, error=result.stderr)
            self._log_result(stage.value, "failure", elapsed)
            raise _PipelineAbort(f"Terraform init failed: {result.stderr[:200]}")

        # Apply
        variables = self.instance.infrastructure.baseline.variables
        result = tf.apply(variables=variables)
        if not result.success:
            elapsed = time.monotonic() - start
            self._record_stage(stage, "failure", elapsed, error=result.stderr)
            self._log_result(stage.value, "failure", elapsed)
            raise _PipelineAbort(f"Terraform apply failed: {result.stderr[:200]}")

        # Capture outputs
        try:
            self._outputs = tf.output()
        except TerraformError as e:
            elapsed = time.monotonic() - start
            self._record_stage(stage, "failure", elapsed, error=str(e))
            self._log_result(stage.value, "failure", elapsed)
            raise _PipelineAbort(f"Failed to get terraform outputs: {e}")

        elapsed = time.monotonic() - start
        self._record_stage(stage, "success", elapsed, details={"outputs": list(self._outputs.keys())})
        self._log_result(stage.value, "success", elapsed)
        logger.info("pipeline.provision.done", outputs=list(self._outputs.keys()))

    def _run_inject(self) -> None:
        """Stage 2: Inject fault (optional)."""
        stage = PipelineStage.INJECT

        if not self.instance.infrastructure.fault_injection:
            self._record_stage(stage, "skipped", 0.0)
            return

        self._log_intent(stage.value)
        start = time.monotonic()

        fault_dir = self.instance_dir / self.instance.infrastructure.fault_injection.terraform_dir
        env_vars = self._localstack_env_vars()

        tf = TerraformExecutor(
            working_dir=fault_dir,
            use_localstack=self.use_localstack,
            env_vars=env_vars,
        )

        result = tf.init()
        if not result.success:
            elapsed = time.monotonic() - start
            self._record_stage(stage, "failure", elapsed, error=result.stderr)
            self._log_result(stage.value, "failure", elapsed)
            raise _PipelineAbort(f"Fault injection init failed: {result.stderr[:200]}")

        # Pass baseline outputs as variables to fault injection
        fault_vars = {**self.instance.infrastructure.fault_injection.variables, **self._outputs}
        result = tf.apply(variables=fault_vars)
        if not result.success:
            elapsed = time.monotonic() - start
            self._record_stage(stage, "failure", elapsed, error=result.stderr)
            self._log_result(stage.value, "failure", elapsed)
            raise _PipelineAbort(f"Fault injection apply failed: {result.stderr[:200]}")

        elapsed = time.monotonic() - start
        self._record_stage(stage, "success", elapsed)
        self._log_result(stage.value, "success", elapsed)

    def _run_pre_verify(self) -> None:
        """Stage 3: Verify that checks FAIL and regressions PASS before agent acts."""
        stage = PipelineStage.PRE_VERIFY
        self._log_intent(stage.value)
        start = time.monotonic()

        checker = VerificationChecker(self.boto_session)

        # Verification checks should FAIL (fault is present)
        pre_verification = checker.run_checks(
            self.instance.verification, self._outputs, "pre_verification"
        )
        verification_pass_count = sum(1 for r in pre_verification if r.passed)

        # Regression checks should PASS (baseline functionality intact)
        pre_regression = checker.run_checks(
            self.instance.regression, self._outputs, "pre_regression"
        )
        regression_fail_count = sum(1 for r in pre_regression if not r.passed)

        elapsed = time.monotonic() - start

        # If verification checks already pass, the instance is invalid
        if verification_pass_count == len(pre_verification):
            self._record_stage(stage, "failure", elapsed, error="INVALID: all verification checks already pass before agent")
            self._log_result(stage.value, "failure", elapsed)
            raise _PipelineAbort("Instance INVALID: verification checks pass before fault was injected")

        if regression_fail_count > 0:
            logger.warning(
                "pipeline.pre_verify.regression_failures",
                failed=regression_fail_count,
            )

        self._record_stage(
            stage,
            "success",
            elapsed,
            details={
                "verification_already_passing": verification_pass_count,
                "regression_failing": regression_fail_count,
            },
        )
        self._log_result(stage.value, "success", elapsed)

    def _run_handoff(self) -> None:
        """Stage 4+5: Hand off to agent and wait for completion."""
        stage = PipelineStage.HANDOFF
        self._log_intent(stage.value)
        start = time.monotonic()

        # Build agent input
        if self.use_localstack:
            # Ensure the subprocess inherits the endpoint URL
            import os as _os
            _os.environ["AWS_ENDPOINT_URL"] = self.localstack_endpoint
            creds = AWSCredentials(
                access_key_id="test",
                secret_access_key="test",
                session_token="test",
                region=self.instance.infrastructure.baseline.variables.get("region", "us-east-1"),
                account_id="000000000000",
            )
        else:
            # Real AWS -- credentials would come from sandbox manager
            creds = AWSCredentials(
                access_key_id="",
                secret_access_key="",
                session_token="",
                region=self.instance.infrastructure.baseline.variables.get("region", "us-east-1"),
            )

        # Filter outputs to only what the agent should see
        agent_outputs = {}
        for key in self.instance.infrastructure.baseline.outputs_to_agent:
            if key in self._outputs:
                agent_outputs[key] = self._outputs[key]

        agent_input = AgentInput(
            instance_id=self.instance.instance_id,
            problem_statement=self.instance.problem_statement,
            context={**self.instance.context, **agent_outputs},
            aws_credentials=creds,
            allowed_services=self.instance.constraints.allowed_services,
            denied_actions=self.instance.constraints.denied_actions,
            time_limit_seconds=self.instance.constraints.time_limit_seconds,
            region=creds.region,
        )

        # Invoke agent
        self._agent_output = self.agent.invoke(agent_input)

        elapsed = time.monotonic() - start
        status = "success" if self._agent_output.status != "timeout" else "failure"
        self._record_stage(
            stage,
            status,
            elapsed,
            details={
                "agent_status": self._agent_output.status,
                "agent_summary": self._agent_output.summary[:200],
            },
        )
        self._log_result(stage.value, status, elapsed)

    def _run_post_verify(self) -> None:
        """Stage 6: Verify checks should PASS, regression checks still PASS."""
        stage = PipelineStage.POST_VERIFY
        self._log_intent(stage.value)
        start = time.monotonic()

        checker = VerificationChecker(self.boto_session)

        self._verification_results = checker.run_checks(
            self.instance.verification, self._outputs, "post_verification"
        )
        self._regression_results = checker.run_checks(
            self.instance.regression, self._outputs, "post_regression"
        )

        elapsed = time.monotonic() - start
        v_summary = checker.summary(self._verification_results)
        r_summary = checker.summary(self._regression_results)

        self._record_stage(
            stage,
            "success",
            elapsed,
            details={"verification": v_summary, "regression": r_summary},
        )
        self._log_result(stage.value, "success", elapsed)

    def _run_score(self) -> ScoringReport:
        """Stage 7: Compute the scoring report."""
        stage = PipelineStage.SCORE
        start = time.monotonic()

        v_passed = sum(1 for r in self._verification_results if r.passed)
        v_total = len(self._verification_results)
        r_passed = sum(1 for r in self._regression_results if r.passed)
        r_total = len(self._regression_results)

        # Determine resolution status
        if self._agent_output and self._agent_output.status == "timeout":
            resolution = ResolutionStatus.TIMEOUT
        elif v_passed == v_total and r_passed == r_total:
            resolution = ResolutionStatus.RESOLVED
        elif v_passed > 0 and r_passed == r_total:
            resolution = ResolutionStatus.PARTIAL
        elif r_passed < r_total:
            resolution = ResolutionStatus.REGRESSION
        else:
            resolution = ResolutionStatus.UNRESOLVED

        agent_duration = self._agent_output.duration_seconds if self._agent_output else 0.0

        report = ScoringReport(
            instance_id=self.instance.instance_id,
            agent_id=self.agent.agent_id(),
            run_id=self.run_id,
            resolution_status=resolution,
            verification_results=self._verification_results,
            regression_results=self._regression_results,
            verification_checks_total=v_total,
            verification_checks_passed=v_passed,
            regression_checks_total=r_total,
            regression_checks_passed=r_passed,
            time_to_completion_seconds=agent_duration,
            time_limit_seconds=float(self.instance.constraints.time_limit_seconds),
            optimal_cost_usd=self.instance.expected_cost.optimal_solution_usd,
            stage_durations={sr.stage.value: sr.duration_seconds for sr in self._stage_results},
        )

        elapsed = time.monotonic() - start
        self._record_stage(
            stage,
            "success",
            elapsed,
            details={"resolution": resolution.value},
        )

        logger.info(
            "pipeline.score.done",
            instance_id=self.instance.instance_id,
            resolution=resolution.value,
            verification=f"{v_passed}/{v_total}",
            regression=f"{r_passed}/{r_total}",
        )

        return report

    def _run_teardown(self) -> None:
        """Stage 8: Destroy all infrastructure."""
        stage = PipelineStage.TEARDOWN
        self._log_intent(stage.value)
        start = time.monotonic()

        # Destroy fault injection first (if it was applied)
        if self.instance.infrastructure.fault_injection:
            fault_dir = self.instance_dir / self.instance.infrastructure.fault_injection.terraform_dir
            tf_fault = TerraformExecutor(
                working_dir=fault_dir,
                use_localstack=self.use_localstack,
                env_vars=self._localstack_env_vars(),
            )
            fault_vars = {**self.instance.infrastructure.fault_injection.variables, **self._outputs}
            tf_fault.destroy(variables=fault_vars)

        # Destroy baseline
        baseline_dir = self.instance_dir / self.instance.infrastructure.baseline.terraform_dir
        tf_baseline = TerraformExecutor(
            working_dir=baseline_dir,
            use_localstack=self.use_localstack,
            env_vars=self._localstack_env_vars(),
        )
        variables = self.instance.infrastructure.baseline.variables
        result = tf_baseline.destroy(variables=variables)

        elapsed = time.monotonic() - start
        status = "success" if result.success else "failure"
        self._record_stage(stage, status, elapsed, error=result.stderr if not result.success else None)
        self._log_result(stage.value, status, elapsed)

    def _record_stage(
        self,
        stage: PipelineStage,
        status: str,
        duration: float,
        details: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        self._stage_results.append(
            StageResult(
                stage=stage,
                status=status,  # type: ignore[arg-type]
                duration_seconds=duration,
                details=details or {},
                error=error,
            )
        )

    def _make_error_report(self, error_msg: str) -> ScoringReport:
        """Create an error scoring report when the pipeline aborts."""
        return ScoringReport(
            instance_id=self.instance.instance_id,
            agent_id=self.agent.agent_id(),
            run_id=self.run_id,
            resolution_status=ResolutionStatus.ERROR,
            error_message=error_msg,
            time_limit_seconds=float(self.instance.constraints.time_limit_seconds),
            stage_durations={sr.stage.value: sr.duration_seconds for sr in self._stage_results},
        )


class _PipelineAbort(Exception):
    """Internal exception to abort the pipeline."""
