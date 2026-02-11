"""LocalStack container lifecycle management."""

from __future__ import annotations

import subprocess
import time

import boto3
import structlog

logger = structlog.get_logger()


class LocalStackManager:
    """Manages LocalStack container lifecycle for evaluation runs."""

    def __init__(
        self,
        endpoint_url: str = "http://localhost:4566",
        compose_file: str = "docker/docker-compose.yml",
        region: str = "us-east-1",
    ):
        self.endpoint_url = endpoint_url
        self.compose_file = compose_file
        self.region = region

    def is_running(self) -> bool:
        """Check if LocalStack is reachable."""
        import urllib.request

        try:
            req = urllib.request.Request(f"{self.endpoint_url}/_localstack/health")
            response = urllib.request.urlopen(req, timeout=5)  # noqa: S310
            return response.status == 200
        except Exception:
            return False

    def start(self, wait: bool = True, timeout: int = 60) -> None:
        """Start LocalStack via docker-compose."""
        if self.is_running():
            logger.info("localstack.already_running")
            return

        logger.info("localstack.starting", compose_file=self.compose_file)
        subprocess.run(
            ["docker", "compose", "-f", self.compose_file, "up", "-d"],
            check=True,
            capture_output=True,
        )

        if wait:
            self._wait_for_ready(timeout)

    def stop(self) -> None:
        """Stop LocalStack via docker-compose."""
        logger.info("localstack.stopping")
        subprocess.run(
            ["docker", "compose", "-f", self.compose_file, "down"],
            check=True,
            capture_output=True,
        )

    def reset(self) -> None:
        """Reset LocalStack state (stop and restart)."""
        self.stop()
        self.start()

    def _wait_for_ready(self, timeout: int = 60) -> None:
        """Wait for LocalStack to be ready."""
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            if self.is_running():
                logger.info("localstack.ready")
                return
            time.sleep(2)
        raise TimeoutError(f"LocalStack did not become ready within {timeout}s")

    def create_session(self) -> boto3.Session:
        """Create a boto3 session configured for LocalStack."""
        return boto3.Session(
            aws_access_key_id="test",
            aws_secret_access_key="test",
            region_name=self.region,
        )

    def get_credentials(self) -> dict[str, str]:
        """Get dummy AWS credentials for LocalStack."""
        return {
            "access_key_id": "test",
            "secret_access_key": "test",
            "session_token": "test",
            "region": self.region,
            "account_id": "000000000000",
        }

    def get_endpoint_url(self) -> str:
        """Get the LocalStack endpoint URL."""
        return self.endpoint_url
