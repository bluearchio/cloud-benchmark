"""AWS API assertion primitives for verification checks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import boto3
import botocore.exceptions
import structlog

from cloud_benchmark.schema.instance import AssertionCheck, AssertionType

# AWS error codes that indicate a resource doesn't exist (treat as empty result)
_NOT_FOUND_ERROR_CODES = frozenset({
    "NoSuchBucketPolicy",
    "NoSuchPublicAccessBlockConfiguration",
    "NoSuchCORSConfiguration",
    "NoSuchLifecycleConfiguration",
    "NoSuchWebsiteConfiguration",
    "NoSuchTagSet",
    "ReplicationConfigurationNotFoundError",
    "ServerSideEncryptionConfigurationNotFoundError",
    "NotFoundException",
    "ResourceNotFoundException",
})

logger = structlog.get_logger()


@dataclass
class AssertionResult:
    """Result of executing a single assertion."""

    passed: bool
    details: dict[str, Any]
    error: str | None = None


def resolve_template_vars(value: Any, outputs: dict[str, Any]) -> Any:
    """Replace ${output.key} template variables with actual values."""
    if isinstance(value, str):
        pattern = r"\$\{output\.(\w+)\}"

        def replacer(match: re.Match[str]) -> str:
            key = match.group(1)
            resolved = outputs.get(key, match.group(0))
            return str(resolved)

        return re.sub(pattern, replacer, value)
    elif isinstance(value, dict):
        return {k: resolve_template_vars(v, outputs) for k, v in value.items()}
    elif isinstance(value, list):
        return [resolve_template_vars(item, outputs) for item in value]
    return value


def execute_assertion(
    check_type: AssertionType,
    check: AssertionCheck,
    outputs: dict[str, Any],
    boto_session: boto3.Session | None = None,
) -> AssertionResult:
    """Execute a single assertion check and return the result."""
    if check_type == AssertionType.AWS_API:
        return _execute_aws_api(check, outputs, boto_session)
    elif check_type == AssertionType.CUSTOM_SCRIPT:
        return _execute_custom_script(check, outputs)
    elif check_type == AssertionType.HTTP_CHECK:
        return _execute_http_check(check, outputs)
    else:
        return AssertionResult(
            passed=False,
            details={},
            error=f"Unsupported assertion type: {check_type}",
        )


def _execute_aws_api(
    check: AssertionCheck,
    outputs: dict[str, Any],
    boto_session: boto3.Session | None = None,
) -> AssertionResult:
    """Execute an AWS API assertion."""
    if not check.service or not check.method:
        return AssertionResult(
            passed=False, details={}, error="aws_api check requires service and method"
        )

    session = boto_session or boto3.Session()
    resolved_params = resolve_template_vars(check.params, outputs)

    try:
        client = session.client(check.service)
        api_method = getattr(client, check.method)
        result = api_method(**resolved_params)
    except botocore.exceptions.ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "")
        if error_code in _NOT_FOUND_ERROR_CODES:
            logger.info(
                "assertion.aws_api.not_found_fallback",
                service=check.service,
                method=check.method,
                error_code=error_code,
            )
            result = {}
        else:
            logger.warning(
                "assertion.aws_api.error",
                service=check.service,
                method=check.method,
                error=str(e),
            )
            return AssertionResult(
                passed=False,
                details={"service": check.service, "method": check.method, "params": resolved_params},
                error=f"AWS API call failed: {e}",
            )
    except Exception as e:
        logger.warning(
            "assertion.aws_api.error",
            service=check.service,
            method=check.method,
            error=str(e),
        )
        return AssertionResult(
            passed=False,
            details={"service": check.service, "method": check.method, "params": resolved_params},
            error=f"AWS API call failed: {e}",
        )

    if not check.assertion:
        # No assertion expression -- just check the API call succeeded
        return AssertionResult(passed=True, details={"result_keys": list(result.keys())})

    # Evaluate the assertion expression
    resolved_assertion = resolve_template_vars(check.assertion, outputs)
    try:
        eval_ns = {"result": result, "any": any, "all": all, "len": len}
        lines = resolved_assertion.strip().splitlines()
        if len(lines) > 1:
            # Multi-line: exec() setup lines, eval() last line for the boolean
            setup = "\n".join(lines[:-1])
            exec(setup, {"__builtins__": {"__import__": __import__}}, eval_ns)  # noqa: S102
            passed = bool(eval(lines[-1], {"__builtins__": {}}, eval_ns))  # noqa: S307
        else:
            passed = bool(eval(resolved_assertion, {"__builtins__": {}}, eval_ns))  # noqa: S307
    except Exception as e:
        return AssertionResult(
            passed=False,
            details={"assertion": resolved_assertion},
            error=f"Assertion evaluation failed: {e}",
        )

    return AssertionResult(
        passed=passed,
        details={
            "assertion": resolved_assertion,
            "service": check.service,
            "method": check.method,
        },
    )


def _execute_custom_script(
    check: AssertionCheck, outputs: dict[str, Any]
) -> AssertionResult:
    """Execute a custom script assertion."""
    if not check.script:
        return AssertionResult(passed=False, details={}, error="custom_script requires script path")

    import subprocess

    resolved_script = resolve_template_vars(check.script, outputs)
    try:
        proc = subprocess.run(
            ["bash", "-c", resolved_script],
            capture_output=True,
            text=True,
            timeout=60,
        )
        return AssertionResult(
            passed=proc.returncode == 0,
            details={"stdout": proc.stdout[:500], "stderr": proc.stderr[:500]},
            error=proc.stderr[:200] if proc.returncode != 0 else None,
        )
    except subprocess.TimeoutExpired:
        return AssertionResult(passed=False, details={}, error="Script timed out after 60s")


def _execute_http_check(
    check: AssertionCheck, outputs: dict[str, Any]
) -> AssertionResult:
    """Execute an HTTP check assertion."""
    if not check.url:
        return AssertionResult(passed=False, details={}, error="http_check requires url")

    import urllib.request

    resolved_url = resolve_template_vars(check.url, outputs)
    expected_status = check.expected_status or 200

    try:
        req = urllib.request.Request(resolved_url)
        response = urllib.request.urlopen(req, timeout=30)  # noqa: S310
        actual_status = response.status
        passed = actual_status == expected_status
        return AssertionResult(
            passed=passed,
            details={"url": resolved_url, "expected": expected_status, "actual": actual_status},
            error=None if passed else f"Expected {expected_status}, got {actual_status}",
        )
    except Exception as e:
        return AssertionResult(
            passed=False,
            details={"url": resolved_url},
            error=f"HTTP check failed: {e}",
        )
