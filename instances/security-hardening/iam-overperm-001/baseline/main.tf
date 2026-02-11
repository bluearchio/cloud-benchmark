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

# --- S3 Bucket (the resource the role should access) ---

resource "aws_s3_bucket" "app_data" {
  bucket        = "cb-app-data-${random_id.suffix.hex}"
  force_destroy = true

  tags = {
    Name            = "cb-app-data"
    cloud-benchmark = "iam-overperm-001"
  }
}

resource "random_id" "suffix" {
  byte_length = 4
}

# --- IAM Role with scoped permissions ---

resource "aws_iam_role" "app_role" {
  name = "cb-app-role"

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
    cloud-benchmark = "iam-overperm-001"
  }
}

# Scoped inline policy: only CloudWatch Logs + specific S3 bucket
resource "aws_iam_role_policy" "scoped_policy" {
  name = "cb-app-scoped-policy"
  role = aws_iam_role.app_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject"
        ]
        Resource = "${aws_s3_bucket.app_data.arn}/*"
      }
    ]
  })
}
