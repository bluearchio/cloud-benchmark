# Fault injection: Attach AdministratorAccess managed policy to role
#
# This simulates someone granting excessive permissions to a Lambda role.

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

variable "role_name" {
  description = "The IAM role to modify"
  type        = string
}

variable "role_arn" {
  description = "The IAM role ARN (unused but passed from baseline outputs)"
  type        = string
  default     = ""
}

variable "bucket_name" {
  description = "S3 bucket name (unused but passed from baseline outputs)"
  type        = string
  default     = ""
}

# Attach AdministratorAccess to the role
resource "null_resource" "attach_admin_policy" {
  provisioner "local-exec" {
    command = <<-EOT
      aws iam attach-role-policy \
        --role-name ${var.role_name} \
        --policy-arn arn:aws:iam::aws:policy/AdministratorAccess \
        --region ${var.region}
    EOT

    environment = {
      AWS_ENDPOINT_URL      = "http://localhost:4566"
      AWS_ACCESS_KEY_ID     = "test"
      AWS_SECRET_ACCESS_KEY = "test"
    }
  }
}
