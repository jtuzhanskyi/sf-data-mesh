output "database_name" {
  value = snowflake_database.this.name
}

output "product_reader_role" {
  description = "Fully-qualified PRODUCT_R database role (null when the domain has no PRODUCT layer)."
  value       = local.has_product ? local.product_r_fqn : null
}

output "engineer_role" {
  value = snowflake_account_role.engineer.name
}

output "consumer_role" {
  value = snowflake_account_role.consumer.name
}
