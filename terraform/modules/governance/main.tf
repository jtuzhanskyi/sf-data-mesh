terraform {
  required_providers {
    snowflake = {
      source                = "snowflakedb/snowflake"
      configuration_aliases = [snowflake.governance, snowflake.security]
    }
  }
}

locals {
  # null = free text (no ALLOWED_VALUES)
  tags = {
    DOMAIN       = ["SALES", "CUSTOMER", "MARKETING", "MARKET_INTEL"]
    DATA_OWNER   = null
    PII          = ["NONE", "CONTACT", "IDENTIFIER"]
    SENSITIVITY  = ["PUBLIC", "INTERNAL", "CONFIDENTIAL"]
    PRODUCT_TIER = ["GOLD", "SILVER", "BRONZE"]
  }
  q_schema = "\"${var.database}\".\"${var.schema}\""
  apply_pairs = {
    for p in setproduct(var.engineer_roles, keys(local.tags)) : "${p[0]}|${p[1]}" => { role = p[0], tag = p[1] }
  }
}

# Tags are owned by GOVERNANCE_ADMIN (central); domains only apply them.
resource "snowflake_tag" "this" {
  provider               = snowflake.governance
  for_each               = local.tags
  database               = var.database
  schema                 = var.schema
  name                   = each.key
  ordered_allowed_values = each.value
}

resource "snowflake_grant_privileges_to_account_role" "db_usage" {
  provider          = snowflake.security
  for_each          = toset(var.engineer_roles)
  account_role_name = each.key
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "DATABASE"
    object_name = var.database
  }
}

resource "snowflake_grant_privileges_to_account_role" "schema_usage" {
  provider          = snowflake.security
  for_each          = toset(var.engineer_roles)
  account_role_name = each.key
  privileges        = ["USAGE"]
  on_schema {
    schema_name = local.q_schema
  }
}

resource "snowflake_grant_privileges_to_account_role" "tag_apply" {
  provider          = snowflake.security
  for_each          = local.apply_pairs
  account_role_name = each.value.role
  privileges        = ["APPLY"]
  on_schema_object {
    object_type = "TAG"
    object_name = "${local.q_schema}.\"${snowflake_tag.this[each.value.tag].name}\""
  }
}
