module "sales" {
  source = "./modules/domain"
  name   = "SALES"
  # External stage/table over S3 order events (Task S1) and Snowpipe over shipments; only Sales needs them.
  extra_create_privileges = ["CREATE STAGE", "CREATE FILE FORMAT", "CREATE EXTERNAL TABLE", "CREATE PIPE"]
  admin_user              = var.admin_user
  deployer_user           = var.deployer_user
  providers = {
    snowflake          = snowflake
    snowflake.security = snowflake.security
  }
}

module "customer" {
  source        = "./modules/domain"
  name          = "CUSTOMER"
  admin_user    = var.admin_user
  deployer_user = var.deployer_user
  providers = {
    snowflake          = snowflake
    snowflake.security = snowflake.security
  }
}

module "market_intel" {
  source = "./modules/domain"
  name   = "MARKET_INTEL"
  # No sample-data reader; dynamic tables are operated by the engineer role (no TASK_OPERATOR).
  capability_roles        = ["DQ_OPERATOR"]
  extra_create_privileges = ["CREATE STAGE", "CREATE FILE FORMAT", "CREATE PIPE", "CREATE DYNAMIC TABLE"]
  admin_user              = var.admin_user
  deployer_user           = var.deployer_user
  providers = {
    snowflake          = snowflake
    snowflake.security = snowflake.security
  }
}

module "marketing" {
  source = "./modules/domain"
  name   = "MARKETING"
  layers = ["WORK", "REPORTING"]
  # No SAMPLE_READER/DQ: Marketing must reach data only via PRODUCT_R, not raw TPC-H.
  capability_roles = ["TASK_OPERATOR"]
  admin_user       = var.admin_user
  deployer_user    = var.deployer_user
  providers = {
    snowflake          = snowflake
    snowflake.security = snowflake.security
  }
}
