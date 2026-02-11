# Instance Authoring Guide

This guide explains how to create new benchmark instances for Cloud Benchmark.

## Directory Structure

Each instance lives under `instances/{category}/{instance-id}/`:

```
instances/
  security-hardening/
    s3-policy-001/
      instance.yaml          # Instance definition
      baseline/
        main.tf              # Baseline infrastructure
        variables.tf         # Input variables
        outputs.tf           # Terraform outputs
      fault/
        inject.tf            # Fault injection
```

## instance.yaml Schema

```yaml
instance_id: "my-instance-001"       # Unique ID (kebab-case)
version: "1.0.0"
category: "diagnosis"                # See categories below
difficulty: "easy"                   # easy | medium | hard | expert
tags: ["ec2", "networking"]

problem_statement: |
  Description shown to the agent. Include enough context
  to understand the problem without revealing the solution.

context:
  key: "Runtime values described here"

infrastructure:
  baseline:
    terraform_dir: "./baseline"
    provider_version: "~> 5.0"
    variables:
      region: "us-east-1"
    outputs_to_agent:            # Which outputs the agent can see
      - "vpc_id"
      - "instance_id"
  fault_injection:               # Optional for provisioning scenarios
    terraform_dir: "./fault"
    description: "What the fault does"

constraints:
  time_limit_seconds: 600
  max_cost_usd: 2.00
  allowed_services: ["ec2", "rds"]
  denied_actions:
    - "ec2:TerminateInstances"

verification:                    # Checks that should PASS after fix
  - id: "verify-rule-exists"
    description: "What this verifies"
    type: "aws_api"
    check:
      service: "ec2"
      method: "describe_security_groups"
      params:
        GroupIds: ["${output.sg_id}"]
      assertion: |
        len(result['SecurityGroups']) > 0

regression:                      # Checks that should ALWAYS pass
  - id: "regression-server-running"
    description: "Server still running"
    type: "aws_api"
    check:
      service: "ec2"
      method: "describe_instances"
      params:
        InstanceIds: ["${output.instance_id}"]
      assertion: |
        result['Reservations'][0]['Instances'][0]['State']['Name'] == 'running'

gold_solution:
  description: "Reference solution (not shown to agents)"
  actions:
    - "aws ec2 authorize-security-group-ingress ..."

expected_cost:
  baseline_deploy_usd: 0.50
  optimal_solution_usd: 0.00
  max_acceptable_usd: 1.00

localstack:
  compatible: true
  required_services: ["ec2", "rds"]
  notes: "Any compatibility notes"
```

## Categories

| Category | Description |
|----------|-------------|
| `diagnosis` | Find and fix the root cause of an infrastructure issue |
| `remediation` | Fix a known misconfiguration |
| `provisioning` | Deploy new infrastructure to meet requirements |
| `optimization` | Improve cost, performance, or efficiency |
| `incident-response` | Respond to an active incident |
| `migration` | Migrate between services or configurations |
| `security-hardening` | Fix security vulnerabilities |

## Baseline Terraform

The baseline creates the "working" state of the infrastructure:

- Use `provider "aws"` with `region = var.region`
- Always include `required_version = ">= 1.5"` and `required_providers`
- Tag all resources with `cloud-benchmark = "{instance-id}"`
- Export all IDs needed by fault injection and verification as outputs
- Keep infrastructure minimal -- just enough to demonstrate the scenario

### Variables

At minimum, include a `region` variable:

```hcl
variable "region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "us-east-1"
}
```

### Outputs

Export everything needed by:
1. Fault injection (as variables)
2. Verification checks (as `${output.name}` templates)
3. The agent (listed in `outputs_to_agent`)

## Fault Injection

The fault creates the problem the agent must solve:

- Uses `null_resource` with `local-exec` provisioner to call AWS CLI
- Receives baseline outputs as variables
- Must include its own `terraform`, `provider`, and `variable` blocks
- For **provisioning** scenarios, the fault may just tag resources (the gap IS the problem)

### Variable Flow

```
baseline/outputs.tf  -->  instance.yaml variables  -->  fault/inject.tf variables
     |                                                        |
     v                                                        v
  terraform output                                    terraform apply -var=...
```

The pipeline automatically passes baseline outputs as `-var=key=value` to the fault injection.

## Verification & Regression Checks

### Assertion Types

| Type | Description |
|------|-------------|
| `aws_api` | Call a boto3 API method, evaluate assertion on result |
| `custom_script` | Run a bash script, check exit code |
| `http_check` | Make HTTP request, check status code |

### Template Variables

Use `${output.name}` to reference Terraform outputs in checks:

```yaml
params:
  GroupIds: ["${output.security_group_id}"]
assertion: |
  result['SecurityGroups'][0]['GroupName'] == 'my-sg'
```

### Assertion Context

Assertions are Python expressions evaluated with these builtins:
- `result`: The API call response
- `any`, `all`, `len`: Python builtins

### Pre-verification

The pipeline runs verification checks BEFORE the agent acts. They must **FAIL** at this point (confirming the fault is active). If they pass, the instance is skipped as invalid.

## LocalStack Compatibility

For LocalStack testing:
- Set `localstack.compatible: true`
- List required services in `localstack.required_services`
- Use services supported by LocalStack community edition
- Test with `tflocal` instead of `terraform`

## Validation

Validate your instance before submitting:

```bash
cb instance validate instances/category/my-instance-001
```

This checks:
- YAML schema validity
- Terraform file presence
- Variable consistency

## Checklist

- [ ] Unique `instance_id`
- [ ] Valid category and difficulty
- [ ] Baseline terraform creates working infrastructure
- [ ] Fault injection breaks exactly what verification checks test
- [ ] Verification checks fail after fault, pass after fix
- [ ] Regression checks pass throughout
- [ ] No duplicate check IDs
- [ ] All `${output.*}` references match actual outputs
- [ ] `outputs_to_agent` lists only what agents should see
- [ ] `denied_actions` prevents destructive shortcuts
- [ ] LocalStack compatibility tested if `compatible: true`
- [ ] Added to `instances/manifest.yaml`
