output "bucket_name" {
  value = aws_s3_bucket.events.bucket
}

output "role_arn" {
  value = aws_iam_role.snowflake.arn
}
