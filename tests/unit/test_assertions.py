"""Tests for AWS API assertion primitives."""

from __future__ import annotations

from unittest.mock import MagicMock

import botocore.exceptions

from cloud_benchmark.schema.instance import AssertionCheck, AssertionType
from cloud_benchmark.verification.assertions import (
    AssertionResult,
    execute_assertion,
    _execute_aws_api,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_check(**overrides) -> AssertionCheck:
    """Create a minimal AssertionCheck with overrides."""
    defaults = {
        "service": "s3",
        "method": "get_bucket_policy",
        "params": {"Bucket": "test-bucket"},
        "assertion": None,
    }
    defaults.update(overrides)
    return AssertionCheck(**defaults)


def _make_mock_session(api_return_value=None, side_effect=None):
    """Create a mock boto3 Session with a configured client."""
    mock_session = MagicMock()
    mock_client = MagicMock()
    mock_session.client.return_value = mock_client

    if side_effect is not None:
        mock_client.get_bucket_policy.side_effect = side_effect
        mock_client.describe_security_groups.side_effect = side_effect
    elif api_return_value is not None:
        mock_client.get_bucket_policy.return_value = api_return_value
        mock_client.describe_security_groups.return_value = api_return_value

    return mock_session, mock_client


# ---------------------------------------------------------------------------
# Single-line assertion (no regression)
# ---------------------------------------------------------------------------

class TestSingleLineAssertion:
    def test_single_line_assertion_passes(self):
        check = _make_check(
            service="ec2",
            method="describe_security_groups",
            assertion="len(result.get('SecurityGroups', [])) > 0",
        )
        mock_session, mock_client = _make_mock_session()
        mock_client.describe_security_groups.return_value = {
            "SecurityGroups": [{"GroupId": "sg-123"}]
        }

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True
        assert result.error is None

    def test_single_line_assertion_fails(self):
        check = _make_check(
            service="ec2",
            method="describe_security_groups",
            assertion="len(result.get('SecurityGroups', [])) == 0",
        )
        mock_session, mock_client = _make_mock_session()
        mock_client.describe_security_groups.return_value = {
            "SecurityGroups": [{"GroupId": "sg-123"}]
        }

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert result.error is None

    def test_no_assertion_returns_true_on_success(self):
        check = _make_check(assertion=None)
        mock_session, mock_client = _make_mock_session()
        mock_client.get_bucket_policy.return_value = {"Policy": "{}"}

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True
        assert "result_keys" in result.details


# ---------------------------------------------------------------------------
# Multi-line assertion with import + eval
# ---------------------------------------------------------------------------

class TestMultiLineAssertion:
    def test_multiline_assertion_with_import(self):
        """Multi-line assertion: import json in setup, eval last line."""
        check = _make_check(
            assertion="import json\npolicy = json.loads(result['Policy'])\nlen(policy.get('Statement', [])) > 0",
        )
        mock_session, mock_client = _make_mock_session()
        mock_client.get_bucket_policy.return_value = {
            "Policy": '{"Statement": [{"Effect": "Allow"}]}'
        }

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True
        assert result.error is None

    def test_multiline_assertion_fails_correctly(self):
        """Multi-line assertion that evaluates to False."""
        check = _make_check(
            assertion="import json\npolicy = json.loads(result['Policy'])\nlen(policy.get('Statement', [])) == 0",
        )
        mock_session, mock_client = _make_mock_session()
        mock_client.get_bucket_policy.return_value = {
            "Policy": '{"Statement": [{"Effect": "Deny"}]}'
        }

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert result.error is None

    def test_multiline_assertion_with_variable_setup(self):
        """Multi-line assertion using intermediate variables without import."""
        check = _make_check(
            service="ec2",
            method="describe_security_groups",
            assertion="groups = result.get('SecurityGroups', [])\nlen(groups) >= 2",
        )
        mock_session, mock_client = _make_mock_session()
        mock_client.describe_security_groups.return_value = {
            "SecurityGroups": [{"GroupId": "sg-1"}, {"GroupId": "sg-2"}]
        }

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True

    def test_multiline_assertion_eval_error_returns_failure(self):
        """Multi-line assertion where the eval raises an exception."""
        check = _make_check(
            assertion="import json\njson.loads('not json at all {')",
        )
        mock_session, mock_client = _make_mock_session()
        mock_client.get_bucket_policy.return_value = {"Policy": "{}"}

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert result.error is not None
        assert "Assertion evaluation failed" in result.error


# ---------------------------------------------------------------------------
# Not-found error codes -> empty result fallback
# ---------------------------------------------------------------------------

class TestNotFoundErrorCodeFallback:
    def _make_client_error(self, error_code: str) -> botocore.exceptions.ClientError:
        return botocore.exceptions.ClientError(
            error_response={"Error": {"Code": error_code, "Message": "Not found"}},
            operation_name="GetBucketPolicy",
        )

    def test_no_such_bucket_policy_returns_empty_result(self):
        """NoSuchBucketPolicy should fall back to empty dict, not fail."""
        check = _make_check(
            assertion="result.get('Policy') is None",
        )
        error = self._make_client_error("NoSuchBucketPolicy")
        mock_session, mock_client = _make_mock_session(side_effect=error)

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True
        assert result.error is None

    def test_resource_not_found_exception_returns_empty(self):
        check = _make_check(assertion="result == {}")
        error = self._make_client_error("ResourceNotFoundException")
        mock_session, mock_client = _make_mock_session(side_effect=error)

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True
        assert result.error is None

    def test_no_such_public_access_block_returns_empty(self):
        check = _make_check(assertion="result == {}")
        error = self._make_client_error("NoSuchPublicAccessBlockConfiguration")
        mock_session, mock_client = _make_mock_session(side_effect=error)

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True

    def test_not_found_without_assertion_passes(self):
        """Not-found with no assertion expression should still pass."""
        check = _make_check(assertion=None)
        error = self._make_client_error("NoSuchBucketPolicy")
        mock_session, mock_client = _make_mock_session(side_effect=error)

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is True


# ---------------------------------------------------------------------------
# Non-not-found ClientError still fails
# ---------------------------------------------------------------------------

class TestNonNotFoundClientError:
    def test_access_denied_fails(self):
        error = botocore.exceptions.ClientError(
            error_response={"Error": {"Code": "AccessDenied", "Message": "Access Denied"}},
            operation_name="GetBucketPolicy",
        )
        check = _make_check()
        mock_session, mock_client = _make_mock_session(side_effect=error)

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert result.error is not None
        assert "AWS API call failed" in result.error

    def test_throttling_error_fails(self):
        error = botocore.exceptions.ClientError(
            error_response={"Error": {"Code": "Throttling", "Message": "Rate exceeded"}},
            operation_name="GetBucketPolicy",
        )
        check = _make_check()
        mock_session, mock_client = _make_mock_session(side_effect=error)

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert "AWS API call failed" in result.error

    def test_error_details_contain_service_and_method(self):
        error = botocore.exceptions.ClientError(
            error_response={"Error": {"Code": "AccessDenied", "Message": "Denied"}},
            operation_name="GetBucketPolicy",
        )
        check = _make_check(service="s3", method="get_bucket_policy")
        mock_session, mock_client = _make_mock_session(side_effect=error)

        result = _execute_aws_api(check, {}, mock_session)

        assert result.details["service"] == "s3"
        assert result.details["method"] == "get_bucket_policy"


# ---------------------------------------------------------------------------
# Regular (non-ClientError) exceptions still fail
# ---------------------------------------------------------------------------

class TestRegularExceptionFails:
    def test_connection_error_fails(self):
        check = _make_check()
        mock_session, mock_client = _make_mock_session(
            side_effect=ConnectionError("Connection refused")
        )

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert result.error is not None
        assert "AWS API call failed" in result.error

    def test_attribute_error_fails(self):
        check = _make_check(method="nonexistent_method")
        mock_session = MagicMock()
        mock_client = MagicMock()
        mock_session.client.return_value = mock_client
        mock_client.nonexistent_method.side_effect = AttributeError("no such method")

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert "AWS API call failed" in result.error

    def test_value_error_in_assertion_returns_failure(self):
        """An exception during assertion eval should be caught."""
        check = _make_check(
            assertion="int('not_a_number')",
        )
        mock_session, mock_client = _make_mock_session()
        mock_client.get_bucket_policy.return_value = {"Policy": "{}"}

        result = _execute_aws_api(check, {}, mock_session)

        assert result.passed is False
        assert "Assertion evaluation failed" in result.error


# ---------------------------------------------------------------------------
# execute_assertion dispatch
# ---------------------------------------------------------------------------

class TestExecuteAssertionDispatch:
    def test_unsupported_type_returns_error(self):
        check = _make_check()
        result = execute_assertion(
            check_type=AssertionType.SSM_COMMAND,
            check=check,
            outputs={},
        )
        assert result.passed is False
        assert "Unsupported assertion type" in result.error

    def test_missing_service_returns_error(self):
        check = AssertionCheck(method="get_bucket_policy")
        result = execute_assertion(
            check_type=AssertionType.AWS_API,
            check=check,
            outputs={},
        )
        assert result.passed is False
        assert "requires service and method" in result.error

    def test_missing_method_returns_error(self):
        check = AssertionCheck(service="s3")
        result = execute_assertion(
            check_type=AssertionType.AWS_API,
            check=check,
            outputs={},
        )
        assert result.passed is False
        assert "requires service and method" in result.error
