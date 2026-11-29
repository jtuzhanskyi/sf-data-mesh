variable "name" {
  description = "Domain name, upper case (e.g. SALES)."
  type        = string
}

variable "layers" {
  description = "Schemas (layers) in the domain database. A PRODUCT layer additionally gets the PRODUCT_R reader role."
  type        = list(string)
  default     = ["RAW", "CURATED", "PRODUCT"]
}

variable "admin_user" {
  description = "Human admin user, granted <D>_OWNER (case-sensitive)."
  type        = string
}

variable "deployer_user" {
  description = "Service user, granted <D>_ENGINEER."
  type        = string
}

variable "capability_roles" {
  type    = list(string)
  default = ["TASK_OPERATOR", "DQ_OPERATOR", "SAMPLE_READER"]
}

variable "extra_create_privileges" {
  description = "Additional CREATE privileges granted to the RW roles on every non-PRODUCT schema (e.g. CREATE STAGE)."
  type        = list(string)
  default     = []
}
