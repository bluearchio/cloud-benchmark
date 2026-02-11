# Fault injection: Replace restrictive bucket policy with public-read access
#
# This simulates an accidental deployment that opens the bucket to the public
# by setting Principal: "*" and removing the public access block.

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

variable "bucket_name" {
  description = "The S3 bucket to make public"
  type        = string
}

variable "bucket_arn" {
  description = "The S3 bucket ARN"
  type        = string
}

# Step 1: Remove public access block first (required before setting public policy)
resource "null_resource" "remove_public_access_block" {
  provisioner "local-exec" {
    command = <<-EOT
      aws s3api delete-public-access-block \
        --bucket ${var.bucket_name} \
        --region ${var.region}
    EOT

    environment = {
      AWS_ENDPOINT_URL      = "http://localhost:4566"
      AWS_ACCESS_KEY_ID     = "test"
      AWS_SECRET_ACCESS_KEY = "test"
    }
  }
}

# Step 2: Replace policy with public-read Principal "*"
resource "null_resource" "set_public_policy" {
  depends_on = [null_resource.remove_public_access_block]

  provisioner "local-exec" {
    command = <<-EOT
      aws s3api put-bucket-policy \
        --bucket ${var.bucket_name} \
        --policy '{"Version":"2012-10-17","Statement":[{"Sid":"PublicRead","Effect":"Allow","Principal":"*","Action":"s3:GetObject","Resource":"${var.bucket_arn}/*"}]}' \
        --region ${var.region}
    EOT

    environment = {
      AWS_ENDPOINT_URL      = "http://localhost:4566"
      AWS_ACCESS_KEY_ID     = "test"
      AWS_SECRET_ACCESS_KEY = "test"
    }
  }
}
