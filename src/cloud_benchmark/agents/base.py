"""Agent adapter interface and protocol types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class AWSCredentials:
    """Scoped AWS credentials provided to agents."""

    access_key_id: str
    secret_access_key: str
    session_token: str
    region: str
    account_id: str = ""
    expiration: str = ""


@dataclass
class AgentInput:
    """Everything the agent receives to work on a task."""

    instance_id: str
    problem_statement: str
    context: dict[str, Any]
    aws_credentials: AWSCredentials
    allowed_services: list[str]
    denied_actions: list[str]
    time_limit_seconds: int
    region: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a dictionary for JSON transport."""
        return {
            "instance_id": self.instance_id,
            "problem_statement": self.problem_statement,
            "context": self.context,
            "aws_credentials": {
                "access_key_id": self.aws_credentials.access_key_id,
                "secret_access_key": self.aws_credentials.secret_access_key,
                "session_token": self.aws_credentials.session_token,
                "region": self.aws_credentials.region,
                "account_id": self.aws_credentials.account_id,
                "expiration": self.aws_credentials.expiration,
            },
            "allowed_services": self.allowed_services,
            "denied_actions": self.denied_actions,
            "time_limit_seconds": self.time_limit_seconds,
            "region": self.region,
        }


@dataclass
class AgentOutput:
    """What the agent returns when done."""

    instance_id: str
    agent_id: str
    status: Literal["completed", "failed", "timeout"]
    summary: str = ""
    actions_taken: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentOutput:
        """Deserialize from a dictionary."""
        return cls(
            instance_id=data.get("instance_id", ""),
            agent_id=data.get("agent_id", ""),
            status=data.get("status", "failed"),
            summary=data.get("summary", ""),
            actions_taken=data.get("actions_taken", []),
            duration_seconds=data.get("duration_seconds", 0.0),
            metadata=data.get("metadata", {}),
        )

    @classmethod
    def timeout(cls, instance_id: str, agent_id: str, duration: float) -> AgentOutput:
        """Create a timeout output."""
        return cls(
            instance_id=instance_id,
            agent_id=agent_id,
            status="timeout",
            summary="Agent exceeded time limit",
            duration_seconds=duration,
        )

    @classmethod
    def error(cls, instance_id: str, agent_id: str, error_msg: str) -> AgentOutput:
        """Create an error output."""
        return cls(
            instance_id=instance_id,
            agent_id=agent_id,
            status="failed",
            summary=f"Agent error: {error_msg}",
        )


class AgentAdapter(ABC):
    """Abstract interface for agent integrations.

    The harness calls invoke() and waits for it to return.
    The adapter is responsible for:
    1. Translating AgentInput into whatever format the agent needs
    2. Starting the agent
    3. Waiting for completion or timeout
    4. Translating the agent's response back to AgentOutput
    """

    @abstractmethod
    def agent_id(self) -> str:
        """Unique identifier for this agent."""
        ...

    @abstractmethod
    def invoke(self, agent_input: AgentInput) -> AgentOutput:
        """Invoke the agent with the given input and block until completion.

        The adapter MUST enforce the time limit internally.
        If the agent exceeds the time limit, return AgentOutput with status="timeout".
        """
        ...

    def setup(self) -> None:
        """Optional: called once before any instances are run."""

    def teardown(self) -> None:
        """Optional: called once after all instances are run."""
