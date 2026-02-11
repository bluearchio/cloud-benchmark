output "queue_url" {
  description = "SQS queue URL"
  value       = aws_sqs_queue.orders.url
}

output "queue_arn" {
  description = "SQS queue ARN"
  value       = aws_sqs_queue.orders.arn
}

output "queue_name" {
  description = "SQS queue name"
  value       = aws_sqs_queue.orders.name
}
