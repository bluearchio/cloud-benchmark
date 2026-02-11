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

# --- SQS Queue (orders processing, no DLQ configured) ---

resource "aws_sqs_queue" "orders" {
  name                       = "cb-orders-queue"
  visibility_timeout_seconds = 30
  message_retention_seconds  = 345600  # 4 days
  receive_wait_time_seconds  = 10

  tags = {
    Name            = "cb-orders-queue"
    cloud-benchmark = "sqs-dlq-001"
    application     = "order-processor"
  }
}
