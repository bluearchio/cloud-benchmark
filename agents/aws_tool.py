"""Shared AWS tool logic for all benchmark agent backends.

Provides:
- create_boto_client(): Build a boto3 client from agent credentials
- execute_tool(): Execute an aws_api_call tool invocation
- build_system_prompt(): Generate the system prompt for the agent
- AWS_TOOL_SCHEMA: Tool definition in JSON Schema (agent-agnostic)
"""

from __future__ import annotations

import json
import os
from typing import Any

import boto3

# JSON Schema for the aws_api_call tool (used by all backends)
AWS_TOOL_SCHEMA = {
    "name": "aws_api_call",
    "description": (
        "Make an AWS API call using boto3. Specify the service name, "
        "method name, and parameters. Returns the API response as JSON."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "service": {
                "type": "string",
                "description": "AWS service name (e.g., ec2, s3, iam, lambda, sqs)",
            },
            "method": {
                "type": "string",
                "description": "The boto3 client method to call (e.g., describe_security_groups)",
            },
            "params": {
                "type": "object",
                "description": "Parameters to pass to the API call as keyword arguments",
            },
        },
        "required": ["service", "method"],
    },
}


def create_boto_client(service: str, credentials: dict[str, Any]) -> Any:
    """Create a boto3 client from agent credentials."""
    kwargs: dict[str, Any] = {
        "service_name": service,
        "aws_access_key_id": credentials.get("access_key_id", "test"),
        "aws_secret_access_key": credentials.get("secret_access_key", "test"),
        "region_name": credentials.get("region", "us-east-1"),
    }
    endpoint = credentials.get("endpoint_url") or os.environ.get("AWS_ENDPOINT_URL")
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    token = credentials.get("session_token")
    if token:
        kwargs["aws_session_token"] = token
    return boto3.client(**kwargs)


def execute_tool(
    tool_input: dict[str, Any],
    credentials: dict[str, Any],
    allowed_services: list[str],
) -> str:
    """Execute an aws_api_call and return the result as a JSON string."""
    service = tool_input.get("service", "")
    method = tool_input.get("method", "")
    params = tool_input.get("params", {})

    if service not in allowed_services:
        return json.dumps(
            {"error": f"Service '{service}' not in allowed services: {allowed_services}"}
        )

    try:
        client = create_boto_client(service, credentials)
        api_method = getattr(client, method)
        result = api_method(**params)

        # Remove ResponseMetadata for cleaner output
        if isinstance(result, dict):
            result.pop("ResponseMetadata", None)

        return json.dumps(result, default=str, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)})


def build_system_prompt(
    allowed_services: list[str],
    denied_actions: list[str],
    time_limit: int,
) -> str:
    """Build the system prompt for a benchmark agent."""
    return f"""You are an expert AWS infrastructure engineer diagnosing and fixing cloud infrastructure issues.

You have access to the following AWS services: {', '.join(allowed_services)}
The following actions are DENIED (do not use them): {', '.join(denied_actions)}
Time limit: {time_limit} seconds

Your goal: diagnose the root cause of the issue and fix it using AWS API calls.

Strategy:
1. First, investigate the current state using describe/get/list API calls
2. Identify the root cause
3. Apply the fix using the appropriate modify/create/update API calls
4. Verify your fix worked

Be efficient - use targeted API calls, don't explore broadly. Fix the issue with minimal changes."""


def build_user_message(input_data: dict[str, Any]) -> str:
    """Build the user message from agent input data."""
    instance_id = input_data.get("instance_id", "unknown")
    problem_statement = input_data.get("problem_statement", "")
    context = input_data.get("context", {})

    context_str = "\n".join(f"  {k}: {v}" for k, v in context.items())
    return f"""Instance: {instance_id}

Problem:
{problem_statement}

Context:
{context_str}

Please diagnose and fix this issue. Use the aws_api_call tool to investigate and resolve the problem."""


def prepare_credentials(input_data: dict[str, Any]) -> dict[str, Any]:
    """Extract credentials from input data, merging endpoint_url from env."""
    credentials = dict(input_data.get("aws_credentials", {}))
    endpoint_url = os.environ.get("AWS_ENDPOINT_URL", "")
    if endpoint_url:
        credentials["endpoint_url"] = endpoint_url
    return credentials
