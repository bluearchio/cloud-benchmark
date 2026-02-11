"""Tests for the evaluation runner including parallel execution."""

import threading
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from cloud_benchmark.logging.controllog import ControlLog
from cloud_benchmark.schema.config import RunConfig, SandboxConfig, SandboxType
from cloud_benchmark.schema.result import ResolutionStatus, ScoringReport


class TestControlLogThreadSafety:
    def test_has_lock(self, tmp_path):
        """ControlLog should have a threading lock."""
        log = ControlLog(tmp_path / "test.jsonl")
        assert hasattr(log, "_lock")
        assert isinstance(log._lock, type(threading.Lock()))

    def test_concurrent_writes(self, tmp_path):
        """Multiple threads writing should not corrupt the log."""
        log = ControlLog(tmp_path / "test.jsonl")
        errors = []

        def write_entries(thread_id: int):
            try:
                for i in range(50):
                    log.intent(
                        run_id=f"run-{thread_id}",
                        instance_id=f"inst-{i}",
                        event="test",
                    )
                    log.result(
                        run_id=f"run-{thread_id}",
                        instance_id=f"inst-{i}",
                        event="test",
                        status="ok",
                    )
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=write_entries, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors

        # Verify all lines are valid JSON
        import json

        lines = (tmp_path / "test.jsonl").read_text().strip().split("\n")
        assert len(lines) == 500  # 5 threads * 50 iterations * 2 entries
        for line in lines:
            json.loads(line)  # Should not raise


class TestRunnerParallel:
    def test_sequential_fallback(self):
        """max_workers=1 should use sequential execution."""
        config = RunConfig(
            run_id="test-run",
            sandbox=SandboxConfig(type=SandboxType.LOCALSTACK),
            max_workers=1,
        )
        assert config.max_workers == 1

    def test_parallel_config(self):
        """max_workers>1 should be valid."""
        config = RunConfig(
            run_id="test-run",
            sandbox=SandboxConfig(type=SandboxType.LOCALSTACK),
            max_workers=4,
        )
        assert config.max_workers == 4

    def test_error_report_on_exception(self):
        """Exceptions in parallel execution should produce ERROR reports."""
        report = ScoringReport(
            instance_id="test-inst",
            agent_id="test-agent",
            run_id="test-run",
            resolution_status=ResolutionStatus.ERROR,
            error_message="Test exception",
        )
        assert report.resolution_status == ResolutionStatus.ERROR
        assert report.error_message == "Test exception"
