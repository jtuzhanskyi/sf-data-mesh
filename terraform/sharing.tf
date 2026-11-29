# The only cross-domain grants in the mesh: a consumer domain reads other domains' PRODUCT layer, nothing else.
resource "snowflake_grant_database_role" "marketing_reads_sales" {
  provider           = snowflake.security
  database_role_name = module.sales.product_reader_role
  parent_role_name   = module.marketing.engineer_role
}

resource "snowflake_grant_database_role" "marketing_reads_customer" {
  provider           = snowflake.security
  database_role_name = module.customer.product_reader_role
  parent_role_name   = module.marketing.engineer_role
}

resource "snowflake_grant_database_role" "marketing_reads_market_intel" {
  provider           = snowflake.security
  database_role_name = module.market_intel.product_reader_role
  parent_role_name   = module.marketing.engineer_role
}
