"""Verification checker: runs verification and regression checks against live state."""

from __future__ import annotations

from typing import Any

import boto3
import structlog

from cloud_benchmark.schema.instance import VerificationCheck
from cloud_benchmark.schema.result import CheckResult
from cloud_benchmark.verification.assertions import execute_assertion

logger = structlog.get_logger()


class VerificationChecker:
    """Executes verification and regression checks against live AWS infrastructure."""

    def __init__(self, boto_session: boto3.Session | None = None):
        self._session = boto_session

    def run_checks(
        self,
        checks: list[VerificationCheck],
        outputs: dict[str, Any],
        check_category: str = "verification",
    ) -> list[CheckResult]:
        """Run a list of checks and return results.

        Args:
            checks: List of verification checks to execute.
            outputs: Terraform outputs for template variable resolution.
            check_category: Label for logging ("verification" or "regression").

        Returns:
            List of CheckResult with pass/fail for each check.
        """
        results = []

        for check in checks:
            logger.info(
                f"check.{check_category}.start",
                check_id=check.id,
                check_type=check.type.value,
            )

            assertion_result = execute_assertion(
                check_type=check.type,
                check=check.check,
                outputs=outputs,
                boto_session=self._session,
            )

            result = CheckResult(
                check_id=check.id,
                description=check.description,
                passed=assertion_result.passed,
                error=assertion_result.error,
                details=assertion_result.details,
            )

            logger.info(
                f"check.{check_category}.result",
                check_id=check.id,
                passed=result.passed,
                error=result.error,
            )

            results.append(result)

        return results

    def all_passed(self, results: list[CheckResult]) -> bool:
        """Check if all results passed."""
        return all(r.passed for r in results)

    def all_failed(self, results: list[CheckResult]) -> bool:
        """Check if all results failed."""
        return all(not r.passed for r in results)

    def summary(self, results: list[CheckResult]) -> dict[str, int]:
        """Get a summary of check results."""
        passed = sum(1 for r in results if r.passed)
        return {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
        }
