"""Echo agent: a no-op reference agent for testing the harness.

This agent does nothing except read the input and return a "completed"
status. It's useful for verifying the evaluation pipeline works correctly
-- when run against a fault-injected instance, it should always score
UNRESOLVED since it takes no remediation actions.

Usage:
    echo '{"instance_id": "test"}' | python -m cloud_benchmark.agents.examples.echo_agent
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    input_data = json.loads(sys.stdin.read())

    output = {
        "instance_id": input_data.get("instance_id", "unknown"),
        "agent_id": "echo-agent",
        "status": "completed",
        "summary": "Echo agent: no actions taken (reference/no-op agent)",
        "actions_taken": [],
    }

    json.dump(output, sys.stdout)


if __name__ == "__main__":
    main()
