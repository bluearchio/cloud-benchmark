"""Tests for TerraformExecutor."""

from unittest.mock import MagicMock, patch

import pytest

from cloud_benchmark.harness.terraform import TerraformExecutor, TerraformError


@pytest.fixture
def tf(tmp_path):
    """Create a TerraformExecutor with a temp working directory."""
    return TerraformExecutor(working_dir=tmp_path)


@pytest.fixture
def tf_local(tmp_path):
    """Create a TerraformExecutor configured for LocalStack."""
    return TerraformExecutor(working_dir=tmp_path, use_localstack=True)


class TestTerraformExecutor:
    def test_binary_selection(self, tmp_path):
        tf = TerraformExecutor(working_dir=tmp_path)
        assert tf._binary == "terraform"

        tf_local = TerraformExecutor(working_dir=tmp_path, use_localstack=True)
        assert tf_local._binary == "tflocal"

    @patch("subprocess.run")
    def test_init_success(self, mock_run, tf):
        mock_run.return_value = MagicMock(returncode=0, stdout="Initialized", stderr="")
        result = tf.init()
        assert result.success
        cmd = mock_run.call_args[0][0]
        assert cmd[0] == "terraform"
        assert "init" in cmd
        assert "-input=false" in cmd

    @patch("subprocess.run")
    def test_init_with_backend_config(self, mock_run, tf):
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        tf.init(backend_config={"key": "state.tfstate"})
        cmd = mock_run.call_args[0][0]
        assert "-backend-config=key=state.tfstate" in cmd

    @patch("subprocess.run")
    def test_apply_auto_approve(self, mock_run, tf):
        mock_run.return_value = MagicMock(returncode=0, stdout="Applied", stderr="")
        result = tf.apply(variables={"region": "us-east-1"})
        assert result.success
        cmd = mock_run.call_args[0][0]
        assert "-auto-approve" in cmd
        assert "-var=region=us-east-1" in cmd

    @patch("subprocess.run")
    def test_apply_failure(self, mock_run, tf):
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="Error: resource failed")
        result = tf.apply()
        assert not result.success
        assert result.return_code == 1

    @patch("subprocess.run")
    def test_destroy(self, mock_run, tf):
        mock_run.return_value = MagicMock(returncode=0, stdout="Destroyed", stderr="")
        result = tf.destroy()
        assert result.success
        cmd = mock_run.call_args[0][0]
        assert "destroy" in cmd
        assert "-auto-approve" in cmd

    @patch("subprocess.run")
    def test_output_parsing(self, mock_run, tf):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"vpc_id": {"value": "vpc-123", "type": "string"}, "instance_id": {"value": "i-abc", "type": "string"}}',
            stderr="",
        )
        outputs = tf.output()
        assert outputs == {"vpc_id": "vpc-123", "instance_id": "i-abc"}

    @patch("subprocess.run")
    def test_output_failure_raises(self, mock_run, tf):
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="No state")
        with pytest.raises(TerraformError):
            tf.output()

    @patch("subprocess.run")
    def test_localstack_uses_tflocal(self, mock_run, tf_local):
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        tf_local.init()
        cmd = mock_run.call_args[0][0]
        assert cmd[0] == "tflocal"

    @patch("subprocess.run")
    def test_validate(self, mock_run, tf):
        mock_run.return_value = MagicMock(returncode=0, stdout="Success!", stderr="")
        result = tf.validate()
        assert result.success
        cmd = mock_run.call_args[0][0]
        assert "validate" in cmd

    def test_binary_not_found(self, tmp_path):
        tf = TerraformExecutor(working_dir=tmp_path)
        tf._binary = "nonexistent-binary-xyz"
        result = tf.init()
        assert not result.success
        assert "not found" in result.stderr.lower()
