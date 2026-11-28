variable "admin_user" {
  description = "Human admin Snowflake user (case-sensitive, e.g. lowercase). Used from Task 3 on."
  type        = string
  default     = "tuzhanskyi"
}

variable "deployer_user" {
  type    = string
  default = "SVC_DEPLOYER"
}
