"""Pydantic models for agent predictions (replay mode)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AgentPrediction(BaseModel):
    """A pre-recorded agent prediction for replay evaluation."""

    instance_id: str
    agent_id: str
    actions: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
