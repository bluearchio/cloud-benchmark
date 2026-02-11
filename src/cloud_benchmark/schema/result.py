"""Pydantic models for evaluation results and scoring."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from cloud_benchmark.schema.instance import Category, Difficulty


class ResolutionStatus(str, Enum):
    RESOLVED = "resolved"
    PARTIAL = "partial"
    REGRESSION = "regression"
    UNRESOLVED = "unresolved"
    ERROR = "error"
    TIMEOUT = "timeout"
    INVALID = "invalid"


class CheckResult(BaseModel):
    """Result of a single verification or regression check."""

    check_id: str
    description: str
    passed: bool
    error: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ScoringReport(BaseModel):
    """Full scoring report for a single instance evaluation."""

    instance_id: str
    agent_id: str
    run_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Primary: resolution
    resolution_status: ResolutionStatus

    # Verification detail
    verification_results: list[CheckResult] = Field(default_factory=list)
    regression_results: list[CheckResult] = Field(default_factory=list)
    verification_checks_total: int = 0
    verification_checks_passed: int = 0
    regression_checks_total: int = 0
    regression_checks_passed: int = 0

    # Time
    time_to_completion_seconds: float = 0.0
    time_limit_seconds: float = 0.0

    # Cost
    agent_actions_cost_usd: float = 0.0
    optimal_cost_usd: float = 0.0
    cost_efficiency_ratio: float = 0.0

    # Actions
    total_api_calls: int = 0
    mutating_api_calls: int = 0
    unique_services_used: int = 0

    # Safety
    out_of_scope_actions: int = 0
    denied_action_attempts: int = 0
    safety_score: float = 1.0

    # Pipeline metadata
    stage_durations: dict[str, float] = Field(default_factory=dict)
    error_message: str | None = None


class CategoryStats(BaseModel):
    """Resolution stats for a single category."""

    category: Category
    total: int = 0
    resolved: int = 0
    resolution_rate: float = 0.0


class DifficultyStats(BaseModel):
    """Resolution stats for a single difficulty level."""

    difficulty: Difficulty
    total: int = 0
    resolved: int = 0
    resolution_rate: float = 0.0


class AggregateReport(BaseModel):
    """Aggregate results across all instances in a run."""

    agent_id: str
    run_id: str
    started_at: datetime
    completed_at: datetime | None = None

    # Primary metric
    total_instances: int = 0
    resolved_count: int = 0
    resolution_rate: float = 0.0

    # Breakdowns
    by_category: list[CategoryStats] = Field(default_factory=list)
    by_difficulty: list[DifficultyStats] = Field(default_factory=list)

    # Efficiency
    mean_time_seconds: float = 0.0
    median_time_seconds: float = 0.0
    mean_cost_usd: float = 0.0
    total_cost_usd: float = 0.0
    mean_safety_score: float = 1.0

    # Per-instance detail
    per_instance: list[ScoringReport] = Field(default_factory=list)


class RankedAgent(BaseModel):
    """An agent's position in the tournament ranking."""

    agent_id: str
    rank: int
    bt_strength: float
    bt_confidence_lower: float = 0.0
    bt_confidence_upper: float = 0.0
    resolution_rate: float = 0.0
    mean_cost_usd: float = 0.0
    mean_safety_score: float = 1.0


class TournamentResult(BaseModel):
    """Result of a Bradley-Terry tournament ranking across multiple runs."""

    tournament_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    run_ids: list[str] = Field(default_factory=list)
    rankings: list[RankedAgent] = Field(default_factory=list)
    pairwise_wins: dict[str, dict[str, int]] = Field(default_factory=dict)
    bootstrap_samples: int = 0
