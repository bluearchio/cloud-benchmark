# Agent Integration Guide

This guide explains how to integrate an AI agent with Cloud Benchmark using the subprocess protocol.

## Overview

Cloud Benchmark evaluates agents by:
1. Deploying infrastructure (Terraform)
2. Injecting a fault
3. Giving the agent the problem statement and AWS credentials
4. Checking if the agent fixed the problem

Agents communicate via **stdin/stdout JSON** over the subprocess protocol.

## Subprocess Protocol

The benchmark harness launches your agent as a subprocess and communicates via:
- **stdin**: JSON `AgentInput` message
- **stdout**: JSON `AgentOutput` response
- **stderr**: Ignored (use for logging)

### AgentInput (stdin)

```json
{
  "instance_id": "sg-connectivity-001",
  "problem_statement": "An application team reports...",
  "context": {
    "vpc_id": "vpc-abc123",
    "instance_id": "i-def456",
    "region": "us-east-1"
  },
  "credentials": {
    "aws_access_key_id": "test",
    "aws_secret_access_key": "test",
    "aws_session_token": null,
    "region": "us-east-1",
    "endpoint_url": "http://localhost:4566"
  },
  "constraints": {
    "time_limit_seconds": 600,
    "allowed_services": ["ec2", "rds"],
    "denied_actions": ["ec2:TerminateInstances"]
  }
}
```

### AgentOutput (stdout)

```json
{
  "status": "completed",
  "summary": "Fixed security group rule to allow PostgreSQL traffic",
  "actions_taken": [
    "Inspected security groups",
    "Added inbound rule for port 5432"
  ],
  "duration_seconds": 45.2,
  "metadata": {}
}
```

Status values: `completed`, `failed`, `timeout`, `error`

## Agent Config YAML

Create a YAML file describing your agent:

```yaml
adapter: subprocess
agent_id: my-agent-v1
command:
  - python
  - /path/to/my_agent.py
env:
  MY_API_KEY: "..."
timeout_buffer_seconds: 30
```

### Fields

| Field | Type | Description |
|-------|------|-------------|
| `adapter` | string | Always `subprocess` for CLI agents |
| `agent_id` | string | Unique identifier for your agent |
| `command` | list[string] | Command to launch your agent |
| `env` | dict | Additional environment variables |
| `timeout_buffer_seconds` | int | Grace period before hard kill (default: 30) |

## Environment Variables

The harness sets these environment variables before launching your agent:

| Variable | Description |
|----------|-------------|
| `AWS_ACCESS_KEY_ID` | AWS access key |
| `AWS_SECRET_ACCESS_KEY` | AWS secret key |
| `AWS_SESSION_TOKEN` | AWS session token (if applicable) |
| `AWS_DEFAULT_REGION` | AWS region |
| `CB_INSTANCE_ID` | Benchmark instance ID |
| `CB_TIME_LIMIT` | Time limit in seconds |

For LocalStack runs, `AWS_ENDPOINT_URL` is also set.

## Credentials & Constraints

### AWS Credentials

- **LocalStack**: hardcoded `test`/`test` credentials
- **Real AWS**: scoped IAM credentials (future)

### Constraints

Your agent should respect:
- `allowed_services`: Only use these AWS services
- `denied_actions`: Never call these API actions
- `time_limit_seconds`: Complete within this time

The harness enforces the time limit with a hard timeout. Denied actions are checked in post-verification scoring (safety score penalty).

## Error Handling

- If your agent crashes, the harness captures the error and scores `ERROR`
- If your agent times out, it receives `SIGTERM` then `SIGKILL`
- If JSON parsing fails, stdout is treated as a plaintext summary
- Non-zero exit codes are treated as errors

## Tutorial: Echo Agent

Here's a minimal agent that reads input and does nothing:

```python
#!/usr/bin/env python3
"""Minimal echo agent for testing the benchmark harness."""
import json
import sys
import time

def main():
    # Read input from stdin
    input_data = json.load(sys.stdin)

    # Log to stderr (not captured as output)
    print(f"Received instance: {input_data['instance_id']}", file=sys.stderr)

    # Return output on stdout
    output = {
        "status": "completed",
        "summary": "Echo agent: no actions taken",
        "actions_taken": [],
        "duration_seconds": 0.1,
        "metadata": {"agent": "echo"}
    }
    json.dump(output, sys.stdout)

if __name__ == "__main__":
    main()
```

Save as `echo_agent.py` and create a config:

```yaml
# echo-agent.yaml
adapter: subprocess
agent_id: echo-agent
command:
  - python3
  - echo_agent.py
```

Run it:

```bash
cb run --sandbox localstack --agent echo-agent.yaml --instance-ids sg-connectivity-001
```

## Testing with LocalStack

1. Start LocalStack:
   ```bash
   docker compose -f docker/docker-compose.yml up -d
   ```

2. Run your agent:
   ```bash
   cb run --sandbox localstack --agent my-agent.yaml
   ```

3. View results:
   ```bash
   cb results list
   cb results show <run-id>
   ```

## Building a Real Agent

A production agent typically:

1. **Parses** the problem statement and context
2. **Investigates** using AWS API calls (describe, list, get)
3. **Diagnoses** the root cause
4. **Fixes** the issue with targeted API calls
5. **Verifies** the fix worked

Example flow for `sg-connectivity-001`:

```python
import boto3
import json
import sys

input_data = json.load(sys.stdin)
creds = input_data['credentials']

# Create boto3 client
ec2 = boto3.client('ec2',
    aws_access_key_id=creds['aws_access_key_id'],
    aws_secret_access_key=creds['aws_secret_access_key'],
    region_name=creds['region'],
    endpoint_url=creds.get('endpoint_url')
)

# Investigate: check security group rules
sg_id = input_data['context']['db_security_group_id']
response = ec2.describe_security_groups(GroupIds=[sg_id])

# Diagnose: look for missing inbound rule on port 5432
# Fix: add the rule back
# Verify: check the rule exists

json.dump({"status": "completed", ...}, sys.stdout)
```

## Parallel Execution

When running multiple instances, use `--max-workers` for parallel execution:

```bash
cb run --sandbox localstack --agent my-agent.yaml --max-workers 4
```

Each instance runs in its own thread. Your agent process is spawned independently per instance.

## Ranking

Compare multiple agents using Bradley-Terry tournament ranking:

```bash
cb results rank <run-id-1> <run-id-2> [<run-id-3> ...]
```
