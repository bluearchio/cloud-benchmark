#!/usr/bin/env python3
"""Claude-powered benchmark agent.

Reads AgentInput from stdin, uses the Anthropic API to diagnose and fix
AWS infrastructure issues, then writes AgentOutput to stdout.

Usage:
    echo '{"instance_id": ..., "problem_statement": ..., ...}' | python claude_agent.py --model claude-sonnet-4-5-20250929

Environment:
    ANTHROPIC_API_KEY: Required. Your Anthropic API key.
    AWS_* vars: Set by the benchmark harness.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from typing import Any

import anthropic

from aws_tool import (
    AWS_TOOL_SCHEMA,
    build_system_prompt,
    build_user_message,
    execute_tool,
    prepare_credentials,
)


def build_anthropic_tools(allowed_services: list[str]) -> list[dict[str, Any]]:
    """Build tool definitions in Anthropic's format."""
    schema = AWS_TOOL_SCHEMA
    return [
        {
            "name": schema["name"],
            "description": schema["description"],
            "input_schema": {
                "type": "object",
                "properties": {
                    "service": {
                        "type": "string",
                        "description": f"AWS service name (allowed: {', '.join(allowed_services)})",
                    },
                    "method": schema["parameters"]["properties"]["method"],
                    "params": schema["parameters"]["properties"]["params"],
                },
                "required": schema["parameters"]["required"],
            },
        }
    ]


def run_agent(model: str, input_data: dict[str, Any]) -> dict[str, Any]:
    """Run the Claude agent against a benchmark instance."""
    start = time.time()
    actions_taken: list[str] = []

    allowed_services = input_data.get("allowed_services", [])
    denied_actions = input_data.get("denied_actions", [])
    time_limit = input_data.get("time_limit_seconds", 600)
    credentials = prepare_credentials(input_data)

    system_prompt = build_system_prompt(allowed_services, denied_actions, time_limit)
    user_message = build_user_message(input_data)

    # Initialize Claude client
    client = anthropic.Anthropic()
    tools = build_anthropic_tools(allowed_services)

    # Agentic loop
    messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]
    max_turns = 15

    for turn in range(max_turns):
        elapsed = time.time() - start
        if elapsed > time_limit - 30:  # Leave 30s buffer
            break

        try:
            response = client.messages.create(
                model=model,
                max_tokens=4096,
                system=system_prompt,
                tools=tools,
                messages=messages,
            )
        except Exception as e:
            print(f"[Agent] API error: {e}", file=sys.stderr)
            return {
                "status": "error",
                "summary": f"API error: {e}",
                "actions_taken": actions_taken,
                "duration_seconds": time.time() - start,
                "metadata": {"model": model, "turns": turn},
            }

        # Process response
        assistant_content = response.content
        messages.append({"role": "assistant", "content": assistant_content})

        # Check if there are tool calls
        tool_uses = [b for b in assistant_content if b.type == "tool_use"]
        if not tool_uses:
            break

        # Execute tools and build tool results
        tool_results = []
        for tool_use in tool_uses:
            print(
                f"[Agent] Tool: {tool_use.name} → {tool_use.input.get('service', '')}.{tool_use.input.get('method', '')}",
                file=sys.stderr,
            )
            actions_taken.append(
                f"{tool_use.input.get('service', '')}.{tool_use.input.get('method', '')}"
            )

            result = execute_tool(tool_use.input, credentials, allowed_services)

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tool_use.id,
                "content": result,
            })

        messages.append({"role": "user", "content": tool_results})

        if response.stop_reason == "end_turn":
            break

    # Extract summary from final text blocks
    summary_parts = []
    if messages and messages[-1].get("role") == "assistant":
        content = messages[-1].get("content", [])
        if isinstance(content, list):
            for block in content:
                if hasattr(block, "text"):
                    summary_parts.append(block.text)
        elif isinstance(content, str):
            summary_parts.append(content)

    summary = "\n".join(summary_parts) if summary_parts else "Agent completed"

    return {
        "status": "completed",
        "summary": summary[:2000],
        "actions_taken": actions_taken,
        "duration_seconds": round(time.time() - start, 2),
        "metadata": {
            "model": model,
            "turns": min(turn + 1, max_turns),
            "total_api_calls": len(actions_taken),
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Claude benchmark agent")
    parser.add_argument(
        "--model",
        default="claude-sonnet-4-5-20250929",
        help="Claude model to use",
    )
    args = parser.parse_args()

    # Read input from stdin
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        json.dump(
            {"status": "error", "summary": f"Invalid input: {e}", "actions_taken": [], "duration_seconds": 0},
            sys.stdout,
        )
        return

    print(f"[Agent] Starting {args.model} on {input_data.get('instance_id', '?')}", file=sys.stderr)

    try:
        output = run_agent(args.model, input_data)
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
