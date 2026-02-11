#!/usr/bin/env python3
"""OpenAI-compatible benchmark agent.

Works with any OpenAI-compatible API: Ollama, LM Studio, vLLM, or OpenAI.

Reads AgentInput from stdin, uses the OpenAI API to diagnose and fix
AWS infrastructure issues, then writes AgentOutput to stdout.

Usage:
    echo '{"instance_id": ...}' | python openai_agent.py --model llama3 --base-url http://localhost:11434/v1
    echo '{"instance_id": ...}' | python openai_agent.py --model gpt-4o

Environment:
    OPENAI_API_KEY: Required for OpenAI. Set to any value for Ollama/local.
    AWS_* vars: Set by the benchmark harness.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from typing import Any

from openai import OpenAI

from aws_tool import (
    AWS_TOOL_SCHEMA,
    build_system_prompt,
    build_user_message,
    execute_tool,
    prepare_credentials,
)


def build_openai_tools(allowed_services: list[str]) -> list[dict[str, Any]]:
    """Build tool definitions in OpenAI function calling format."""
    schema = dict(AWS_TOOL_SCHEMA)
    # Customize service description with allowed services
    params = dict(schema["parameters"])
    props = dict(params["properties"])
    props["service"] = {
        "type": "string",
        "description": f"AWS service name (allowed: {', '.join(allowed_services)})",
    }
    params["properties"] = props

    return [
        {
            "type": "function",
            "function": {
                "name": schema["name"],
                "description": schema["description"],
                "parameters": params,
            },
        }
    ]


def run_agent(
    model: str,
    base_url: str | None,
    api_key: str,
    input_data: dict[str, Any],
) -> dict[str, Any]:
    """Run the OpenAI-compatible agent against a benchmark instance."""
    start = time.time()
    actions_taken: list[str] = []

    allowed_services = input_data.get("allowed_services", [])
    denied_actions = input_data.get("denied_actions", [])
    time_limit = input_data.get("time_limit_seconds", 600)
    credentials = prepare_credentials(input_data)

    system_prompt = build_system_prompt(allowed_services, denied_actions, time_limit)
    user_message = build_user_message(input_data)

    # Initialize OpenAI client
    client_kwargs: dict[str, Any] = {"api_key": api_key}
    if base_url:
        client_kwargs["base_url"] = base_url
    client = OpenAI(**client_kwargs)

    tools = build_openai_tools(allowed_services)

    # Agentic loop
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]
    max_turns = 15

    for turn in range(max_turns):
        elapsed = time.time() - start
        if elapsed > time_limit - 30:
            break

        try:
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                max_tokens=4096,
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

        choice = response.choices[0]
        message = choice.message

        # Append assistant message
        messages.append(message.model_dump(exclude_none=True))

        # Check for tool calls
        if not message.tool_calls:
            break

        # Execute each tool call
        for tool_call in message.tool_calls:
            func = tool_call.function
            print(f"[Agent] Tool: {func.name}", file=sys.stderr)

            try:
                tool_input = json.loads(func.arguments)
            except json.JSONDecodeError:
                tool_input = {}

            actions_taken.append(
                f"{tool_input.get('service', '')}.{tool_input.get('method', '')}"
            )

            result = execute_tool(tool_input, credentials, allowed_services)

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": result,
            })

        if choice.finish_reason == "stop":
            break

    # Extract summary
    summary = ""
    if messages and messages[-1].get("role") == "assistant":
        content = messages[-1].get("content")
        if content:
            summary = content
    elif hasattr(message, "content") and message.content:
        summary = message.content

    summary = summary or "Agent completed"

    return {
        "status": "completed",
        "summary": summary[:2000],
        "actions_taken": actions_taken,
        "duration_seconds": round(time.time() - start, 2),
        "metadata": {
            "model": model,
            "turns": min(turn + 1, max_turns),
            "total_api_calls": len(actions_taken),
            "base_url": base_url or "https://api.openai.com/v1",
        },
    }


def main():
    parser = argparse.ArgumentParser(description="OpenAI-compatible benchmark agent")
    parser.add_argument("--model", default="gpt-4o", help="Model name")
    parser.add_argument("--base-url", default=None, help="API base URL (e.g., http://localhost:11434/v1 for Ollama)")
    parser.add_argument("--api-key", default="ollama", help="API key (default: 'ollama' for local)")
    args = parser.parse_args()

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
        output = run_agent(args.model, args.base_url, args.api_key, input_data)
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
