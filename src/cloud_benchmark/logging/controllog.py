"""Double-entry event log for evaluation runs.

Inspired by the based-eval controllog pattern. Every significant event
is logged as a pair: an intent record (before) and a result record (after).
This provides crash-recovery semantics: if the harness crashes, you can
identify which stages completed (have both intent and result) and which
were interrupted (intent only).
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger()


class ControlLog:
    """Double-entry event logger that writes to a JSONL file.

    Thread-safe: all writes are serialized via a lock.
    """

    def __init__(self, log_path: str | Path):
        self._path = Path(log_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def intent(
        self,
        run_id: str,
        instance_id: str,
        event: str,
        **kwargs: Any,
    ) -> None:
        """Log an intent record (before an action)."""
        self._write(
            entry_type="intent",
            run_id=run_id,
            instance_id=instance_id,
            event=event,
            **kwargs,
        )

    def result(
        self,
        run_id: str,
        instance_id: str,
        event: str,
        status: str,
        duration_seconds: float = 0.0,
        **kwargs: Any,
    ) -> None:
        """Log a result record (after an action)."""
        self._write(
            entry_type="result",
            run_id=run_id,
            instance_id=instance_id,
            event=event,
            status=status,
            duration_seconds=duration_seconds,
            **kwargs,
        )

    def _write(self, **fields: Any) -> None:
        """Write a single log entry as a JSONL line. Thread-safe."""
        entry = {
            "ts": datetime.now(UTC).isoformat(),
            **fields,
        }
        with self._lock:
            with open(self._path, "a") as f:
                f.write(json.dumps(entry, default=str) + "\n")
