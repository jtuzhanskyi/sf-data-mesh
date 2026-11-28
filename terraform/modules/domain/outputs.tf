output "database_name" {
  value = snowflake_database.this.name
}

output "product_reader_role" {
  description = "Fully-qualified PRODUCT_R database role (null when the domain has no PRODUCT layer)."
  # Built from the resource (not a string) so cross-domain grants depend on the role existing.
  value = local.has_product ? "\"${snowflake_database_role.product_r[0].database}\".\"${snowflake_database_role.product_r[0].name}\"" : null
}

output "engineer_role" {
  value = snowflake_account_role.engineer.name
}

output "consumer_role" {
  value = snowflake_account_role.consumer.name
}
