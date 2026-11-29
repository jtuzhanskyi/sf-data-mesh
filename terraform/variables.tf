variable "admin_user" {
  description = "Human admin Snowflake user (case-sensitive, e.g. lowercase). Used from Task 3 on."
  type        = string
  default     = "tuzhanskyi"
}

variable "deployer_user" {
  type    = string
  default = "SVC_DEPLOYER"
}

variable "aws_account_id" {
  description = "AWS account ID that hosts the S3 bucket and IAM role (from TF_VAR_aws_account_id; never committed)."
  type        = string
}

variable "s3_bucket_name" {
  description = "Globally unique S3 bucket for Sales order events (from TF_VAR_s3_bucket_name; never committed)."
  type        = string
}
