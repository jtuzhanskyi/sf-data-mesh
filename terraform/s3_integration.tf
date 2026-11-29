# Storage integration for the Sales order-events S3 prefix (Task S1, ADR 0007).
# The role ARN is computed from the account ID, so the integration can exist before the IAM role (terraform/aws).
# After apply, pass the two outputs below to terraform/aws as TF_VAR_snowflake_iam_user_arn / TF_VAR_snowflake_external_id.
locals {
  s3_role_name = "sf-data-mesh-sales-s3"
}

resource "snowflake_storage_integration_aws" "sales_s3" {
  name                      = "SALES_S3_INT"
  enabled                   = true
  storage_provider          = "S3"
  storage_aws_role_arn      = "arn:aws:iam::${var.aws_account_id}:role/${local.s3_role_name}"
  storage_allowed_locations = ["s3://${var.s3_bucket_name}/sales/order_events/", "s3://${var.s3_bucket_name}/sales/shipments/"]
  comment                   = "Sales landing zones: order events (external table) and shipments (Snowpipe)."
}

# Sales' engineer role may create stages on this integration; nobody else.
resource "snowflake_grant_privileges_to_account_role" "sales_uses_s3_integration" {
  provider          = snowflake.security
  account_role_name = module.sales.engineer_role
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "INTEGRATION"
    object_name = snowflake_storage_integration_aws.sales_s3.name
  }
}

output "s3_role_name" {
  value = local.s3_role_name
}

output "s3_integration_iam_user_arn" {
  description = "Snowflake IAM user that assumes the S3 role -> TF_VAR_snowflake_iam_user_arn for terraform/aws."
  value       = snowflake_storage_integration_aws.sales_s3.describe_output[0].iam_user_arn
}

output "s3_integration_external_id" {
  description = "External ID for the S3 role trust policy -> TF_VAR_snowflake_external_id for terraform/aws."
  value       = snowflake_storage_integration_aws.sales_s3.describe_output[0].external_id
}
