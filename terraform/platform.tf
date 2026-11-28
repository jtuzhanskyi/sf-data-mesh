resource "snowflake_database" "platform" {
  name = "PLATFORM_DB"
}

resource "snowflake_schema" "platform" {
  for_each = toset(["GOVERNANCE", "CONTRACTS", "MONITORING", "SCHEMACHANGE"])
  database = snowflake_database.platform.name
  name     = each.key
}

# Created by bootstrap/01_bootstrap.sql (deployer default warehouse must pre-exist) -> adopt.
import {
  to = snowflake_warehouse.platform
  id = "WH_PLATFORM"
}

resource "snowflake_warehouse" "platform" {
  name                         = "WH_PLATFORM"
  warehouse_size               = "XSMALL"
  auto_suspend                 = 60
  auto_resume                  = "true"
  initially_suspended          = true
  statement_timeout_in_seconds = 600
}

# --- GOVERNANCE_ADMIN privileges (grants issued by SECURITYADMIN) ---
resource "snowflake_grant_privileges_to_account_role" "gov_db" {
  provider          = snowflake.security
  account_role_name = "GOVERNANCE_ADMIN"
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "DATABASE"
    object_name = snowflake_database.platform.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "gov_schema" {
  provider          = snowflake.security
  account_role_name = "GOVERNANCE_ADMIN"
  all_privileges    = true
  on_schema {
    schema_name = "\"${snowflake_database.platform.name}\".\"${snowflake_schema.platform["GOVERNANCE"].name}\""
  }
}

resource "snowflake_grant_privileges_to_account_role" "gov_wh" {
  provider          = snowflake.security
  account_role_name = "GOVERNANCE_ADMIN"
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.platform.name
  }
}

# schemachange change-history table for the governance target lives here.
resource "snowflake_grant_privileges_to_account_role" "gov_schemachange" {
  provider          = snowflake.security
  account_role_name = "GOVERNANCE_ADMIN"
  all_privileges    = true
  on_schema {
    schema_name = "\"${snowflake_database.platform.name}\".\"${snowflake_schema.platform["SCHEMACHANGE"].name}\""
  }
}
