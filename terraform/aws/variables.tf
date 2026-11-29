variable "aws_region" {
  type    = string
  default = "eu-central-1"
}

variable "bucket_name" {
  description = "Globally unique bucket for Sales order events (TF_VAR_bucket_name)."
  type        = string
}

variable "role_name" {
  description = "IAM role Snowflake assumes. Must match terraform/s3_integration.tf (local.s3_role_name)."
  type        = string
  default     = "sf-data-mesh-sales-s3"
}

variable "snowflake_iam_user_arn" {
  description = "Output s3_integration_iam_user_arn of the Snowflake root."
  type        = string
}

variable "snowflake_external_id" {
  description = "Output s3_integration_external_id of the Snowflake root."
  type        = string
}

variable "snowflake_sqs_arn" {
  description = "notification_channel of the external table (SHOW EXTERNAL TABLES). Empty until the table exists."
  type        = string
  default     = ""
}

variable "snowflake_pipe_sqs_arn" {
  description = "notification_channel of SHIPMENTS_PIPE (SHOW PIPES). Empty until the pipe exists; if unset on apply the pipe notification is removed."
  type        = string
  default     = ""
}
