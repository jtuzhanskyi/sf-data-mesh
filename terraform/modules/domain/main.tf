terraform {
  required_providers {
    snowflake = {
      source                = "snowflakedb/snowflake"
      configuration_aliases = [snowflake.security]
    }
  }
}

locals {
  db           = "${var.name}_DB"
  q_db         = "\"${local.db}\""
  schemas      = toset(concat(var.layers, ["SCHEMACHANGE"]))
  has_product  = contains(var.layers, "PRODUCT")
  q_schema     = { for s in local.schemas : s => "\"${local.db}\".\"${s}\"" }
  owner        = "${var.name}_OWNER"
  engineer     = "${var.name}_ENGINEER"
  consumer     = "${var.name}_CONSUMER"
  rw_layers    = toset([for l in var.layers : l if l != "PRODUCT"])
  table_privs  = ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"]
  create_privs = concat(["CREATE TABLE", "CREATE VIEW", "CREATE STREAM", "CREATE TASK", "CREATE PROCEDURE", "CREATE FUNCTION", "CREATE DATA METRIC FUNCTION"], var.extra_create_privileges)
}

# ---------------- objects (owned by PLATFORM_ADMIN) ----------------
resource "snowflake_database" "this" {
  name = local.db
}

resource "snowflake_schema" "this" {
  for_each = local.schemas
  database = snowflake_database.this.name
  name     = each.key
}

resource "snowflake_warehouse" "this" {
  name                         = "WH_${var.name}"
  warehouse_size               = "XSMALL"
  auto_suspend                 = 60
  auto_resume                  = "true"
  initially_suspended          = true
  statement_timeout_in_seconds = 600
}

# ---------------- functional roles (SECURITYADMIN) ----------------
resource "snowflake_account_role" "owner" {
  provider = snowflake.security
  name     = local.owner
}

resource "snowflake_account_role" "engineer" {
  provider = snowflake.security
  name     = local.engineer
}

resource "snowflake_account_role" "consumer" {
  provider = snowflake.security
  name     = local.consumer
}

# Hierarchy: PLATFORM_ADMIN > OWNER > ENGINEER > CONSUMER
resource "snowflake_grant_account_role" "owner_to_platform" {
  provider         = snowflake.security
  role_name        = snowflake_account_role.owner.name
  parent_role_name = "PLATFORM_ADMIN"
}

resource "snowflake_grant_account_role" "engineer_to_owner" {
  provider         = snowflake.security
  role_name        = snowflake_account_role.engineer.name
  parent_role_name = snowflake_account_role.owner.name
}

resource "snowflake_grant_account_role" "consumer_to_engineer" {
  provider         = snowflake.security
  role_name        = snowflake_account_role.consumer.name
  parent_role_name = snowflake_account_role.engineer.name
}

resource "snowflake_grant_account_role" "capability" {
  provider         = snowflake.security
  for_each         = toset(var.capability_roles)
  role_name        = each.key
  parent_role_name = snowflake_account_role.engineer.name
}

resource "snowflake_grant_account_role" "engineer_to_deployer" {
  provider  = snowflake.security
  role_name = snowflake_account_role.engineer.name
  user_name = "\"${var.deployer_user}\""
}

resource "snowflake_grant_account_role" "owner_to_admin" {
  provider  = snowflake.security
  role_name = snowflake_account_role.owner.name
  user_name = "\"${var.admin_user}\""
}

# Engineer: warehouse + full control of change-history schema
resource "snowflake_grant_privileges_to_account_role" "engineer_wh" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.engineer.name
  privileges        = ["USAGE", "OPERATE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.this.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "consumer_wh" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.consumer.name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.this.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "engineer_schemachange" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.engineer.name
  all_privileges    = true
  on_schema {
    schema_name = local.q_schema["SCHEMACHANGE"]
  }
  depends_on = [snowflake_schema.this]
}

resource "snowflake_grant_privileges_to_account_role" "engineer_db_usage" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.engineer.name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "DATABASE"
    object_name = snowflake_database.this.name
  }
}

# ---------------- access roles (database roles) ----------------
resource "snowflake_database_role" "rw" {
  for_each = local.rw_layers
  database = snowflake_database.this.name
  name     = "${each.key}_RW"
}

locals {
  rw_fqn = { for l in local.rw_layers : l => "\"${local.db}\".\"${l}_RW\"" }
}

resource "snowflake_grant_privileges_to_database_role" "rw_db" {
  for_each           = local.rw_layers
  database_role_name = local.rw_fqn[each.key]
  privileges         = ["USAGE"]
  on_database        = snowflake_database.this.name
  depends_on         = [snowflake_database_role.rw]
}

resource "snowflake_grant_privileges_to_database_role" "rw_schema" {
  for_each           = local.rw_layers
  database_role_name = local.rw_fqn[each.key]
  privileges         = concat(["USAGE"], local.create_privs)
  on_schema {
    schema_name = local.q_schema[each.key]
  }
  depends_on = [snowflake_database_role.rw, snowflake_schema.this]
}

resource "snowflake_grant_privileges_to_database_role" "rw_future_tables" {
  provider           = snowflake.security # future grants need MANAGE GRANTS
  for_each           = local.rw_layers
  database_role_name = local.rw_fqn[each.key]
  privileges         = local.table_privs
  on_schema_object {
    future {
      object_type_plural = "TABLES"
      in_schema          = local.q_schema[each.key]
    }
  }
  depends_on = [snowflake_database_role.rw, snowflake_schema.this]
}

resource "snowflake_grant_database_role" "rw_to_engineer" {
  provider           = snowflake.security
  for_each           = local.rw_layers
  database_role_name = local.rw_fqn[each.key]
  parent_role_name   = snowflake_account_role.engineer.name
  depends_on         = [snowflake_database_role.rw]
}

# PRODUCT layer: engineers only create views (PRODUCT holds secure views only);
# PRODUCT_R is the sole read surface that leaves the domain.
resource "snowflake_database_role" "product_rw" {
  count    = local.has_product ? 1 : 0
  database = snowflake_database.this.name
  name     = "PRODUCT_RW"
}

resource "snowflake_database_role" "product_r" {
  count    = local.has_product ? 1 : 0
  database = snowflake_database.this.name
  name     = "PRODUCT_R"
}

locals {
  product_rw_fqn = "\"${local.db}\".\"PRODUCT_RW\""
  product_r_fqn  = "\"${local.db}\".\"PRODUCT_R\""
}

resource "snowflake_grant_privileges_to_database_role" "product_rw_db" {
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_rw_fqn
  privileges         = ["USAGE"]
  on_database        = snowflake_database.this.name
  depends_on         = [snowflake_database_role.product_rw]
}

resource "snowflake_grant_privileges_to_database_role" "product_rw_schema" {
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_rw_fqn
  privileges         = ["USAGE", "CREATE VIEW"]
  on_schema {
    schema_name = local.q_schema["PRODUCT"]
  }
  depends_on = [snowflake_database_role.product_rw, snowflake_schema.this]
}

resource "snowflake_grant_database_role" "product_rw_to_engineer" {
  provider           = snowflake.security
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_rw_fqn
  parent_role_name   = snowflake_account_role.engineer.name
  depends_on         = [snowflake_database_role.product_rw]
}

resource "snowflake_grant_privileges_to_database_role" "product_r_db" {
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_r_fqn
  privileges         = ["USAGE"]
  on_database        = snowflake_database.this.name
  depends_on         = [snowflake_database_role.product_r]
}

resource "snowflake_grant_privileges_to_database_role" "product_r_schema" {
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_r_fqn
  privileges         = ["USAGE"]
  on_schema {
    schema_name = local.q_schema["PRODUCT"]
  }
  depends_on = [snowflake_database_role.product_r, snowflake_schema.this]
}

resource "snowflake_grant_privileges_to_database_role" "product_r_views" {
  provider           = snowflake.security # future grants need MANAGE GRANTS
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_r_fqn
  privileges         = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = "VIEWS"
      in_schema          = local.q_schema["PRODUCT"]
    }
  }
  depends_on = [snowflake_database_role.product_r, snowflake_schema.this]
}

resource "snowflake_grant_privileges_to_database_role" "product_r_existing_views" {
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_r_fqn
  privileges         = ["SELECT"]
  on_schema_object {
    all {
      object_type_plural = "VIEWS"
      in_schema          = local.q_schema["PRODUCT"]
    }
  }
  depends_on = [snowflake_database_role.product_r, snowflake_schema.this]
}

resource "snowflake_grant_database_role" "product_r_to_consumer" {
  provider           = snowflake.security
  count              = local.has_product ? 1 : 0
  database_role_name = local.product_r_fqn
  parent_role_name   = snowflake_account_role.consumer.name
  depends_on         = [snowflake_database_role.product_r]
}

# Consumer domains (no PRODUCT layer) expose REPORTING to their own consumer role.
locals {
  has_reporting = contains(var.layers, "REPORTING")
  reporting_fqn = "\"${local.db}\".\"REPORTING_R\""
}

resource "snowflake_database_role" "reporting_r" {
  count    = local.has_reporting ? 1 : 0
  database = snowflake_database.this.name
  name     = "REPORTING_R"
}

resource "snowflake_grant_privileges_to_database_role" "reporting_r_db" {
  count              = local.has_reporting ? 1 : 0
  database_role_name = local.reporting_fqn
  privileges         = ["USAGE"]
  on_database        = snowflake_database.this.name
  depends_on         = [snowflake_database_role.reporting_r]
}

resource "snowflake_grant_privileges_to_database_role" "reporting_r_schema" {
  count              = local.has_reporting ? 1 : 0
  database_role_name = local.reporting_fqn
  privileges         = ["USAGE"]
  on_schema {
    schema_name = local.q_schema["REPORTING"]
  }
  depends_on = [snowflake_database_role.reporting_r, snowflake_schema.this]
}

resource "snowflake_grant_privileges_to_database_role" "reporting_r_future_views" {
  provider           = snowflake.security # future grants need MANAGE GRANTS
  count              = local.has_reporting ? 1 : 0
  database_role_name = local.reporting_fqn
  privileges         = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = "VIEWS"
      in_schema          = local.q_schema["REPORTING"]
    }
  }
  depends_on = [snowflake_database_role.reporting_r, snowflake_schema.this]
}

resource "snowflake_grant_database_role" "reporting_r_to_consumer" {
  provider           = snowflake.security
  count              = local.has_reporting ? 1 : 0
  database_role_name = local.reporting_fqn
  parent_role_name   = snowflake_account_role.consumer.name
  depends_on         = [snowflake_database_role.reporting_r]
}
