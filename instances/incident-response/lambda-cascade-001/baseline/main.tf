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

# --- IAM Role for Lambda ---

resource "aws_iam_role" "lambda_role" {
  name = "cb-processor-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })

  tags = {
    cloud-benchmark = "lambda-cascade-001"
  }
}

resource "aws_iam_role_policy" "lambda_policy" {
  name = "cb-processor-policy"
  role = aws_iam_role.lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes",
          "sqs:SendMessage"
        ]
        Resource = aws_sqs_queue.process_queue.arn
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      }
    ]
  })
}

# --- SQS Queue ---

resource "aws_sqs_queue" "process_queue" {
  name                       = "cb-process-queue"
  visibility_timeout_seconds = 60
  message_retention_seconds  = 86400

  tags = {
    cloud-benchmark = "lambda-cascade-001"
  }
}

# --- Lambda Function ---

data "archive_file" "lambda_zip" {
  type        = "zip"
  output_path = "${path.module}/lambda.zip"

  source {
    content  = <<-PYTHON
import json
import os
import boto3

def handler(event, context):
    """Process SQS messages. In recursive mode, writes back to own queue."""
    recursive = os.environ.get('RECURSIVE_MODE', 'false').lower() == 'true'
    queue_url = os.environ.get('QUEUE_URL', '')

    for record in event.get('Records', []):
        body = record.get('body', '')
        print(f"Processing message: {body}")

        if recursive and queue_url:
            sqs = boto3.client('sqs')
            sqs.send_message(
                QueueUrl=queue_url,
                MessageBody=json.dumps({"source": "recursive", "original": body})
            )
            print("Recursive message sent")

    return {"statusCode": 200, "body": "Processed"}
PYTHON
    filename = "index.py"
  }
}

resource "aws_lambda_function" "processor" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = "cb-processor"
  role             = aws_iam_role.lambda_role.arn
  handler          = "index.handler"
  runtime          = "python3.11"
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  timeout          = 30

  environment {
    variables = {
      QUEUE_URL = aws_sqs_queue.process_queue.url
    }
  }

  tags = {
    cloud-benchmark = "lambda-cascade-001"
  }
}

# --- Event Source Mapping (SQS -> Lambda) ---

resource "aws_lambda_event_source_mapping" "sqs_trigger" {
  event_source_arn = aws_sqs_queue.process_queue.arn
  function_name    = aws_lambda_function.processor.arn
  batch_size       = 1
  enabled          = true
}
