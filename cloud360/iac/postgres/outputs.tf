output "endpoint" {
  value = aws_db_instance.this.address
}

output "port" {
  value = aws_db_instance.this.port
}

output "master_secret_arn" {
  description = "Secrets Manager ARN managed by RDS; the password never enters variables or outputs."
  value       = try(aws_db_instance.this.master_user_secret[0].secret_arn, null)
}

output "engine_version" {
  value = aws_db_instance.this.engine_version_actual
}
