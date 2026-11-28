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
  source        = "./modules/domain"
  name          = "MARKETING"
  layers        = ["WORK", "REPORTING"]
  admin_user    = var.admin_user
  deployer_user = var.deployer_user
  providers = {
    snowflake          = snowflake
    snowflake.security = snowflake.security
  }
}
