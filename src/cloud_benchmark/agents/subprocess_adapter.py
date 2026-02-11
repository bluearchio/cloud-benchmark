"""Subprocess agent adapter: runs agents as CLI processes."""

from __future__ import annotations

import json
import os
import subprocess
import time
from typing import Any

import structlog

from cloud_benchmark.agents.base import AgentAdapter, AgentInput, AgentOutput

logger = structlog.get_logger()


class SubprocessAdapter(AgentAdapter):
    """Invokes an agent as a subprocess.

    The agent receives:
    - Environment variables: AWS credentials + CB_INSTANCE_ID + CB_TIME_LIMIT
    - STDIN: JSON-serialized AgentInput
    - STDOUT: JSON-serialized AgentOutput

    Example agent config:
        adapter: subprocess
        agent_id: my-agent-v1
        command: ["python", "-m", "my_agent.main"]
        env:
            MY_AGENT_MODEL: "gpt-4"
    """

    def __init__(
        self,
        agent_id_str: str,
        command: list[str],
        env: dict[str, str] | None = None,
        timeout_buffer_seconds: int = 30,
    ):
        self._agent_id = agent_id_str
        self._command = command
        self._env = env or {}
        self._timeout_buffer = timeout_buffer_seconds

    def agent_id(self) -> str:
        return self._agent_id

    def invoke(self, agent_input: AgentInput) -> AgentOutput:
        """Run the agent as a subprocess."""
        # Build environment with AWS credentials and metadata
        env = {
            **os.environ,
            **self._env,
            "AWS_ACCESS_KEY_ID": agent_input.aws_credentials.access_key_id,
            "AWS_SECRET_ACCESS_KEY": agent_input.aws_credentials.secret_access_key,
            "AWS_SESSION_TOKEN": agent_input.aws_credentials.session_token,
            "AWS_DEFAULT_REGION": agent_input.aws_credentials.region,
            "CB_INSTANCE_ID": agent_input.instance_id,
            "CB_TIME_LIMIT": str(agent_input.time_limit_seconds),
        }

        # Pass LocalStack endpoint URL if set
        endpoint_url = getattr(agent_input.aws_credentials, "endpoint_url", "") or os.environ.get("AWS_ENDPOINT_URL", "")
        if endpoint_url:
            env["AWS_ENDPOINT_URL"] = endpoint_url

        # Resolve environment variable references in custom env
        for key, value in self._env.items():
            if value.startswith("${") and value.endswith("}"):
                ref_var = value[2:-1]
                env[key] = os.environ.get(ref_var, value)

        input_json = json.dumps(agent_input.to_dict())
        timeout = agent_input.time_limit_seconds + self._timeout_buffer

        logger.info(
            "agent.subprocess.start",
            agent_id=self._agent_id,
            instance_id=agent_input.instance_id,
            command=self._command,
            timeout=timeout,
        )

        start = time.monotonic()
        try:
            proc = subprocess.run(
                self._command,
                input=input_json,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - start
            logger.warning(
                "agent.subprocess.timeout",
                agent_id=self._agent_id,
                instance_id=agent_input.instance_id,
                elapsed=elapsed,
            )
            return AgentOutput.timeout(agent_input.instance_id, self._agent_id, elapsed)
        except FileNotFoundError:
            return AgentOutput.error(
                agent_input.instance_id,
                self._agent_id,
                f"Command not found: {self._command[0]}",
            )

        elapsed = time.monotonic() - start

        if proc.returncode != 0:
            logger.warning(
                "agent.subprocess.failed",
                agent_id=self._agent_id,
                instance_id=agent_input.instance_id,
                returncode=proc.returncode,
                stderr=proc.stderr[:500],
            )
            return AgentOutput(
                instance_id=agent_input.instance_id,
                agent_id=self._agent_id,
                status="failed",
                summary=f"Process exited with code {proc.returncode}: {proc.stderr[:200]}",
                duration_seconds=elapsed,
            )

        # Parse agent output from stdout
        try:
            output_data = json.loads(proc.stdout)
            output = AgentOutput.from_dict(output_data)
            output.duration_seconds = elapsed
            output.agent_id = self._agent_id
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning(
                "agent.subprocess.parse_error",
                agent_id=self._agent_id,
                error=str(e),
                stdout_preview=proc.stdout[:200],
            )
            # If we can't parse the output, treat as completed with raw stdout as summary
            output = AgentOutput(
                instance_id=agent_input.instance_id,
                agent_id=self._agent_id,
                status="completed",
                summary=proc.stdout[:500],
                duration_seconds=elapsed,
            )

        logger.info(
            "agent.subprocess.done",
            agent_id=self._agent_id,
            instance_id=agent_input.instance_id,
            status=output.status,
            elapsed=f"{elapsed:.1f}s",
        )
        return output
