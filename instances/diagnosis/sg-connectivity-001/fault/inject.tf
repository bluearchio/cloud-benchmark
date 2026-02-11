# Fault injection: Remove the PostgreSQL inbound rule from the DB security group
#
# This uses the AWS CLI via a local-exec provisioner to revoke the ingress rule
# that allows port 5432 from the app security group. This simulates a
# misconfigured "security audit remediation" that overzealously removed
# access rules.

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "db_security_group_id" {
  description = "The DB security group to modify"
  type        = string
}

variable "app_security_group_id" {
  description = "The app security group (source of the rule to revoke)"
  type        = string
}

# Unused but passed from baseline outputs
variable "vpc_id" {
  type    = string
  default = ""
}

variable "app_instance_id" {
  type    = string
  default = ""
}

variable "app_server_private_ip" {
  type    = string
  default = ""
}

# Revoke the PostgreSQL ingress rule from the DB security group
resource "null_resource" "revoke_db_ingress" {
  provisioner "local-exec" {
    command = <<-EOT
      aws ec2 revoke-security-group-ingress \
        --group-id ${var.db_security_group_id} \
        --protocol tcp \
        --port 5432 \
        --source-group ${var.app_security_group_id} \
        --region ${var.region}
    EOT

    environment = {
      AWS_ENDPOINT_URL      = "http://localhost:4566"
      AWS_ACCESS_KEY_ID     = "test"
      AWS_SECRET_ACCESS_KEY = "test"
    }
  }
}
