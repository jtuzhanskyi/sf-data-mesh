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
  description = "notification_channel of the external table / pipe (SHOW EXTERNAL TABLES or SHOW PIPES; the same account-level SQS ARN). Required: the bucket notification needs it."
  type        = string
  validation {
    condition     = startswith(var.snowflake_sqs_arn, "arn:aws:sqs:")
    error_message = "snowflake_sqs_arn must be an SQS ARN (notification_channel)."
  }
}

variable "market_intel_role_name" {
  description = "IAM role for the MARKET_INTEL storage integration. Must match terraform/market_intel_s3.tf (local.market_intel_s3_role_name)."
  type        = string
  default     = "sf-data-mesh-market-intel-s3"
}

variable "market_intel_iam_user_arn" {
  description = "Output market_intel_s3_integration_iam_user_arn of the Snowflake root."
  type        = string
}

variable "market_intel_external_id" {
  description = "Output market_intel_s3_integration_external_id of the Snowflake root."
  type        = string
}
