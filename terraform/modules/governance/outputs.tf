output "tag_names" {
  description = "Tag name -> fully-qualified name."
  value       = { for k, t in snowflake_tag.this : k => "${var.database}.${var.schema}.${t.name}" }
}
