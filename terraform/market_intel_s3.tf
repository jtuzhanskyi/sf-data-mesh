# Storage integration for the MARKET_INTEL news prefix (separate from SALES_S3_INT so MARKET_INTEL never sees Sales prefixes).
# After apply, pass the two outputs below to terraform/aws as TF_VAR_market_intel_iam_user_arn / TF_VAR_market_intel_external_id.
locals {
  market_intel_s3_role_name = "sf-data-mesh-market-intel-s3"
}

resource "snowflake_storage_integration_aws" "market_intel_s3" {
  name                      = "MARKET_INTEL_S3_INT"
  enabled                   = true
  storage_provider          = "S3"
  storage_aws_role_arn      = "arn:aws:iam::${var.aws_account_id}:role/${local.market_intel_s3_role_name}"
  storage_allowed_locations = ["s3://${var.s3_bucket_name}/market_intel/news/"]
  comment                   = "MARKET_INTEL landing zone: AI news signals (Snowpipe)."
}

resource "snowflake_grant_privileges_to_account_role" "market_intel_uses_s3_integration" {
  provider          = snowflake.security
  account_role_name = module.market_intel.engineer_role
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "INTEGRATION"
    object_name = snowflake_storage_integration_aws.market_intel_s3.name
  }
}

output "market_intel_s3_role_name" {
  value = local.market_intel_s3_role_name
}

output "market_intel_s3_integration_iam_user_arn" {
  description = "Snowflake IAM user for the MARKET_INTEL role -> TF_VAR_market_intel_iam_user_arn for terraform/aws."
  value       = snowflake_storage_integration_aws.market_intel_s3.describe_output[0].iam_user_arn
}

output "market_intel_s3_integration_external_id" {
  description = "External ID for the MARKET_INTEL role trust policy -> TF_VAR_market_intel_external_id for terraform/aws."
  value       = snowflake_storage_integration_aws.market_intel_s3.describe_output[0].external_id
}
