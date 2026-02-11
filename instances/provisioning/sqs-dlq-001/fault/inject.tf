# Fault injection: Tag the queue as needing a DLQ
#
# In provisioning scenarios, the "fault" is the gap itself -- the infrastructure
# is incomplete. Tagging the queue signals that a DLQ is required.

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

variable "queue_url" {
  description = "The SQS queue URL"
  type        = string
}

variable "queue_arn" {
  description = "The SQS queue ARN (unused but passed from baseline outputs)"
  type        = string
  default     = ""
}

variable "queue_name" {
  description = "The SQS queue name (unused but passed from baseline outputs)"
  type        = string
  default     = ""
}

# Tag the queue as needing DLQ
resource "null_resource" "tag_needs_dlq" {
  provisioner "local-exec" {
    command = <<-EOT
      aws sqs tag-queue \
        --queue-url ${var.queue_url} \
        --tags needs-dlq=true \
        --region ${var.region}
    EOT

    environment = {
      AWS_ENDPOINT_URL      = "http://localhost:4566"
      AWS_ACCESS_KEY_ID     = "test"
      AWS_SECRET_ACCESS_KEY = "test"
    }
  }
}
