"""Tests for the doctor CLI command."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import click.testing
import pytest

from cloud_benchmark.cli.doctor import (
    _check_binary,
    _check_docker,
    _check_env_var,
    _check_import,
    _check_localstack,
    _check_python,
    _format_line,
    doctor,
)


class TestCheckPython:
    def test_current_python_passes(self):
        """Current test environment should be >= 3.11."""
        passed, detail = _check_python()
        assert passed is True
        assert "3." in detail

    @patch("cloud_benchmark.cli.doctor.sys")
    def test_old_python_fails(self, mock_sys):
        mock_sys.version_info = (3, 9, 1)
        passed, detail = _check_python()
        assert passed is False
        assert detail == "3.9.1"

    @patch("cloud_benchmark.cli.doctor.sys")
    def test_exact_311_passes(self, mock_sys):
        mock_sys.version_info = (3, 11, 0)
        passed, detail = _check_python()
        assert passed is True
        assert detail == "3.11.0"


class TestCheckDocker:
    @patch("cloud_benchmark.cli.doctor.subprocess.run")
    def test_docker_running(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)
        passed, detail = _check_docker()
        assert passed is True
        assert detail == "running"

    @patch("cloud_benchmark.cli.doctor.subprocess.run")
    def test_docker_not_running(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1)
        passed, detail = _check_docker()
        assert passed is False
        assert detail == "not running"

    @patch("cloud_benchmark.cli.doctor.subprocess.run", side_effect=FileNotFoundError)
    def test_docker_not_installed(self, mock_run):
        passed, detail = _check_docker()
        assert passed is False
        assert detail == "not installed"

    @patch(
        "cloud_benchmark.cli.doctor.subprocess.run",
        side_effect=__import__("subprocess").TimeoutExpired(cmd="docker", timeout=10),
    )
    def test_docker_timeout(self, mock_run):
        passed, detail = _check_docker()
        assert passed is False
        assert detail == "timed out"


class TestCheckLocalStack:
    @patch("cloud_benchmark.cli.doctor.urllib.request.urlopen")
    def test_localstack_running(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = mock_resp
        passed, detail = _check_localstack()
        assert passed is True
        assert detail == "running"

    @patch(
        "cloud_benchmark.cli.doctor.urllib.request.urlopen",
        side_effect=__import__("urllib").error.URLError("Connection refused"),
    )
    def test_localstack_not_running(self, mock_urlopen):
        passed, detail = _check_localstack()
        assert passed is False
        assert detail == "not running"


class TestCheckBinary:
    @patch("cloud_benchmark.cli.doctor.shutil.which", return_value="/usr/local/bin/tflocal")
    def test_binary_found(self, mock_which):
        passed, detail = _check_binary("tflocal")
        assert passed is True
        assert detail == "found"

    @patch("cloud_benchmark.cli.doctor.shutil.which", return_value=None)
    def test_binary_not_found(self, mock_which):
        passed, detail = _check_binary("tflocal")
        assert passed is False
        assert detail == "not found"


class TestCheckImport:
    @patch("cloud_benchmark.cli.doctor.importlib.import_module")
    def test_module_installed(self, mock_import):
        passed, detail = _check_import("anthropic")
        assert passed is True
        assert detail == "installed"

    @patch(
        "cloud_benchmark.cli.doctor.importlib.import_module",
        side_effect=ImportError("No module"),
    )
    def test_module_not_installed(self, mock_import):
        passed, detail = _check_import("anthropic")
        assert passed is False
        assert "not installed" in detail
        assert "pip install cloud-benchmark[agents]" in detail


class TestCheckEnvVar:
    @patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-ant-12345"})
    def test_env_var_set(self):
        passed, detail = _check_env_var("ANTHROPIC_API_KEY")
        assert passed is True
        assert detail == "set"

    @patch.dict("os.environ", {}, clear=True)
    def test_env_var_not_set(self):
        passed, detail = _check_env_var("ANTHROPIC_API_KEY")
        assert passed is False
        assert detail == "not set"

    @patch.dict("os.environ", {"ANTHROPIC_API_KEY": ""})
    def test_env_var_empty_string(self):
        """Empty string should count as not set."""
        passed, detail = _check_env_var("ANTHROPIC_API_KEY")
        assert passed is False
        assert detail == "not set"


class TestFormatLine:
    def test_pass_format(self):
        line = _format_line("Python 3.11+", True, "3.13.9")
        assert "\u2713" in line
        assert "Python 3.11+" in line
        assert "3.13.9" in line

    def test_fail_format(self):
        line = _format_line("Docker", False, "not running")
        assert "\u2717" in line
        assert "Docker" in line
        assert "not running" in line

    def test_dot_leader_present(self):
        line = _format_line("test", True, "ok")
        assert "..." in line


class TestDoctorCommand:
    """Integration tests using Click's test runner."""

    def _invoke(self, **patches) -> click.testing.Result:
        """Invoke the doctor command with specified patches."""
        runner = click.testing.CliRunner()
        with (
            patch("cloud_benchmark.cli.doctor._check_python", return_value=(True, "3.13.9")),
            patch("cloud_benchmark.cli.doctor._check_docker", return_value=(True, "running")),
            patch(
                "cloud_benchmark.cli.doctor._check_localstack", return_value=(True, "running")
            ),
            patch("cloud_benchmark.cli.doctor._check_binary", return_value=(True, "found")),
            patch("cloud_benchmark.cli.doctor._check_import", return_value=(True, "installed")),
            patch("cloud_benchmark.cli.doctor._check_env_var", return_value=(True, "set")),
        ):
            # Apply any overrides
            active_patches = []
            for key, value in patches.items():
                p = patch(f"cloud_benchmark.cli.doctor.{key}", return_value=value)
                p.start()
                active_patches.append(p)
            try:
                result = runner.invoke(doctor)
            finally:
                for p in active_patches:
                    p.stop()
        return result

    def test_all_pass_exit_code_0(self):
        result = self._invoke()
        assert result.exit_code == 0
        assert "10/10 checks passed" in result.output

    def test_header_present(self):
        result = self._invoke()
        assert "Cloud Benchmark Doctor" in result.output
        assert "======================" in result.output

    def test_critical_python_fail_exit_code_1(self):
        result = self._invoke(_check_python=(False, "3.9.1"))
        assert result.exit_code == 1
        assert "9/10 checks passed" in result.output

    def test_critical_docker_fail_exit_code_1(self):
        result = self._invoke(_check_docker=(False, "not installed"))
        assert result.exit_code == 1

    def test_non_critical_fail_exit_code_0(self):
        result = self._invoke(_check_localstack=(False, "not running"))
        assert result.exit_code == 0
        assert "9/10 checks passed" in result.output

    def test_output_contains_check_marks(self):
        result = self._invoke()
        assert "\u2713" in result.output

    def test_output_contains_x_marks_on_failure(self):
        result = self._invoke(_check_localstack=(False, "not running"))
        assert "\u2717" in result.output

    def test_summary_line(self):
        result = self._invoke(
            _check_localstack=(False, "not running"),
            _check_env_var=(False, "not set"),
        )
        # localstack fails + both env var calls fail = 3 failures, but
        # _check_env_var is called twice (for 2 env vars) so both fail = 2
        # _check_binary is called twice (tflocal, terraform) = both pass
        # _check_import is called 3 times = all pass
        # Total: 10 checks, failures = localstack + 2 env vars = 3 -> 7/10
        assert "7/10 checks passed" in result.output
