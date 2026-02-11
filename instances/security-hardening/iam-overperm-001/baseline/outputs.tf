output "role_name" {
  description = "IAM role name"
  value       = aws_iam_role.app_role.name
}

output "role_arn" {
  description = "IAM role ARN"
  value       = aws_iam_role.app_role.arn
}

output "bucket_name" {
  description = "S3 bucket name"
  value       = aws_s3_bucket.app_data.id
}
