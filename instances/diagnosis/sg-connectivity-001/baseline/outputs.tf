output "vpc_id" {
  description = "VPC ID"
  value       = aws_vpc.main.id
}

output "app_instance_id" {
  description = "EC2 instance ID of the app server"
  value       = aws_instance.app_server.id
}

output "app_security_group_id" {
  description = "Security group ID for the app server"
  value       = aws_security_group.app.id
}

output "db_security_group_id" {
  description = "Security group ID for the database"
  value       = aws_security_group.db.id
}

output "app_server_private_ip" {
  description = "Private IP of the app server"
  value       = aws_instance.app_server.private_ip
}
