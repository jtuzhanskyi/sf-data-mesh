variable "database" {
  description = "Database holding the governance schema."
  type        = string
}

variable "schema" {
  description = "Schema that owns tags (and later the mask/filter functions)."
  type        = string
}

variable "engineer_roles" {
  description = "<D>_ENGINEER roles that may apply the tags."
  type        = list(string)
}
