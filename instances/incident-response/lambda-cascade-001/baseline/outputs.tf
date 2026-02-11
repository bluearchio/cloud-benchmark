output "function_name" {
  description = "Lambda function name"
  value       = aws_lambda_function.processor.function_name
}

output "function_arn" {
  description = "Lambda function ARN"
  value       = aws_lambda_function.processor.arn
}

output "queue_url" {
  description = "SQS queue URL"
  value       = aws_sqs_queue.process_queue.url
}

output "queue_arn" {
  description = "SQS queue ARN"
  value       = aws_sqs_queue.process_queue.arn
}

output "role_arn" {
  description = "Lambda execution role ARN"
  value       = aws_iam_role.lambda_role.arn
}
