module "governance" {
  source         = "./modules/governance"
  database       = snowflake_database.platform.name
  schema         = snowflake_schema.platform["GOVERNANCE"].name
  engineer_roles = [module.sales.engineer_role, module.customer.engineer_role, module.marketing.engineer_role, module.market_intel.engineer_role]
  providers = {
    snowflake            = snowflake
    snowflake.governance = snowflake.governance
    snowflake.security   = snowflake.security
  }
  depends_on = [snowflake_grant_privileges_to_account_role.gov_schema]
}
