output "bucket_name" {
  description = "S3 bucket name"
  value       = aws_s3_bucket.data_store.id
}

output "bucket_arn" {
  description = "S3 bucket ARN"
  value       = aws_s3_bucket.data_store.arn
}
