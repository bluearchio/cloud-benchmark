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

# --- S3 Bucket ---

resource "aws_s3_bucket" "data_store" {
  bucket        = "cb-data-store-${random_id.suffix.hex}"
  force_destroy = true

  tags = {
    Name            = "cb-data-store"
    cloud-benchmark = "s3-policy-001"
  }
}

resource "random_id" "suffix" {
  byte_length = 4
}

# --- Restrictive bucket policy (baseline: only same-account access) ---

resource "aws_s3_bucket_policy" "restrictive" {
  bucket = aws_s3_bucket.data_store.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowAccountAccess"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::root" }
        Action    = ["s3:GetObject", "s3:PutObject"]
        Resource  = "${aws_s3_bucket.data_store.arn}/*"
      }
    ]
  })
}

# --- Public access block (baseline: fully blocked) ---

resource "aws_s3_bucket_public_access_block" "block" {
  bucket = aws_s3_bucket.data_store.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# --- Test object ---

resource "aws_s3_object" "test_data" {
  bucket  = aws_s3_bucket.data_store.id
  key     = "test-data/sample.txt"
  content = "This is test data for s3-policy-001 benchmark instance."

  depends_on = [aws_s3_bucket_policy.restrictive]
}
