module "sales" {
  source        = "./modules/domain"
  name          = "SALES"
  admin_user    = var.admin_user
  deployer_user = var.deployer_user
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
