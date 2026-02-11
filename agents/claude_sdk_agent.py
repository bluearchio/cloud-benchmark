#!/usr/bin/env python3
"""Claude Agent SDK benchmark agent.

Uses the claude-agent-sdk package with a custom MCP tool for AWS API calls.
The SDK manages the agentic loop automatically.

Reads AgentInput from stdin, writes AgentOutput to stdout.

Usage:
    echo '{"instance_id": ...}' | python claude_sdk_agent.py --model claude-sonnet-4-5-20250929

Environment:
    ANTHROPIC_API_KEY: Required. Your Anthropic API key.
    AWS_* vars: Set by the benchmark harness.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import traceback
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    TextBlock,
    create_sdk_mcp_server,
    query,
    tool,
)

from aws_tool import (
    build_system_prompt,
    build_user_message,
    execute_tool,
    prepare_credentials,
)

# Module-level state set before the agentic loop runs
_credentials: dict[str, Any] = {}
_allowed_services: list[str] = []
_actions_taken: list[str] = []


@tool(
    "aws_api_call",
    "Make an AWS API call using boto3. Specify the service name, method name, and parameters. Returns the API response as JSON.",
    {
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
)
async def aws_api_call(args: dict[str, Any]) -> dict[str, Any]:
    """Execute an AWS API call tool invocation."""
    service = args.get("service", "")
    method = args.get("method", "")
    print(f"[Agent] Tool: aws_api_call → {service}.{method}", file=sys.stderr)
    _actions_taken.append(f"{service}.{method}")

    result = execute_tool(args, _credentials, _allowed_services)
    return {"content": [{"type": "text", "text": result}]}


# Create the MCP server with our single tool
aws_server = create_sdk_mcp_server(
    name="aws",
    version="1.0.0",
    tools=[aws_api_call],
)


async def run_agent_async(model: str, input_data: dict[str, Any]) -> dict[str, Any]:
    """Run the Claude Agent SDK agent against a benchmark instance."""
    global _credentials, _allowed_services, _actions_taken

    start = time.time()
    _actions_taken = []

    _allowed_services = input_data.get("allowed_services", [])
    denied_actions = input_data.get("denied_actions", [])
    time_limit = input_data.get("time_limit_seconds", 600)
    _credentials = prepare_credentials(input_data)

    system_prompt = build_system_prompt(_allowed_services, denied_actions, time_limit)
    user_message = build_user_message(input_data)

    prompt = f"{system_prompt}\n\n---\n\n{user_message}"

    options = ClaudeAgentOptions(
        model=model,
        mcp_servers={"aws": aws_server},
        allowed_tools=["mcp__aws__aws_api_call"],
        max_turns=15,
    )

    # Collect text output
    summary_parts: list[str] = []

    try:
        async for message in query(prompt=prompt, options=options):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        summary_parts.append(block.text)
    except Exception as e:
        print(f"[Agent] SDK error: {e}", file=sys.stderr)
        return {
            "status": "error",
            "summary": f"SDK error: {e}",
            "actions_taken": _actions_taken,
            "duration_seconds": round(time.time() - start, 2),
            "metadata": {"model": model},
        }

    summary = "\n".join(summary_parts) if summary_parts else "Agent completed"

    return {
        "status": "completed",
        "summary": summary[:2000],
        "actions_taken": _actions_taken,
        "duration_seconds": round(time.time() - start, 2),
        "metadata": {
            "model": model,
            "total_api_calls": len(_actions_taken),
            "backend": "claude-agent-sdk",
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Claude Agent SDK benchmark agent")
    parser.add_argument(
        "--model",
        default="claude-sonnet-4-5-20250929",
        help="Claude model to use",
    )
    args = parser.parse_args()

    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        json.dump(
            {"status": "error", "summary": f"Invalid input: {e}", "actions_taken": [], "duration_seconds": 0},
            sys.stdout,
        )
        return

    print(f"[Agent] Starting {args.model} (SDK) on {input_data.get('instance_id', '?')}", file=sys.stderr)

    try:
        output = asyncio.run(run_agent_async(args.model, input_data))
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        output = {
            "status": "error",
            "summary": f"Unhandled error: {e}",
            "actions_taken": [],
            "duration_seconds": 0,
            "metadata": {"model": args.model},
        }

    json.dump(output, sys.stdout)
    print(f"[Agent] Done: {output.get('status')}", file=sys.stderr)


if __name__ == "__main__":
    main()
