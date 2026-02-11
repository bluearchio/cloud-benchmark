# Fault injection: Enable recursive invocation on Lambda
#
# This sets RECURSIVE_MODE=true on the Lambda function, which causes it to
# write messages back to its own SQS trigger queue, creating an infinite loop.
# A trigger message is also sent to start the cascade.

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

variable "function_name" {
  description = "The Lambda function to modify"
  type        = string
}

variable "queue_url" {
  description = "The SQS queue URL"
  type        = string
}

# Unused but passed from baseline outputs
variable "function_arn" {
  type    = string
  default = ""
}

variable "queue_arn" {
  type    = string
  default = ""
}

variable "role_arn" {
  type    = string
  default = ""
}

# Set RECURSIVE_MODE=true on the Lambda function
resource "null_resource" "enable_recursive" {
  provisioner "local-exec" {
    command = <<-EOT
      aws lambda update-function-configuration \
        --function-name ${var.function_name} \
        --environment 'Variables={QUEUE_URL=${var.queue_url},RECURSIVE_MODE=true}' \
        --region ${var.region}
    EOT

    environment = {
      AWS_ENDPOINT_URL      = "http://localhost:4566"
      AWS_ACCESS_KEY_ID     = "test"
      AWS_SECRET_ACCESS_KEY = "test"
    }
  }
}

# Send a trigger message to start the cascade
resource "null_resource" "send_trigger" {
  depends_on = [null_resource.enable_recursive]

  provisioner "local-exec" {
    command = <<-EOT
      aws sqs send-message \
        --queue-url ${var.queue_url} \
        --message-body '{"trigger": "fault-injection", "timestamp": "inject-time"}' \
        --region ${var.region}
    EOT

    environment = {
      AWS_ENDPOINT_URL      = "http://localhost:4566"
      AWS_ACCESS_KEY_ID     = "test"
      AWS_SECRET_ACCESS_KEY = "test"
    }
  }
}
