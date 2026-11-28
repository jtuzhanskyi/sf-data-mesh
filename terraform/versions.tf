terraform {
  required_version = ">= 1.6"

  # State is local (ADR 0001): applied from the laptop, CI only runs fmt/validate.
  # Auth comes from env: SNOWFLAKE_ORGANIZATION_NAME, SNOWFLAKE_ACCOUNT_NAME,
  # SNOWFLAKE_USER, SNOWFLAKE_PRIVATE_KEY (key *content*).
  required_providers {
    snowflake = {
      source  = "snowflakedb/snowflake"
      version = "~> 2.0"
    }
  }
}

provider "snowflake" {
  role          = "PLATFORM_ADMIN"
  authenticator = "SNOWFLAKE_JWT"
}

provider "snowflake" {
  alias         = "security"
  role          = "SECURITYADMIN"
  authenticator = "SNOWFLAKE_JWT"
}

provider "snowflake" {
  alias         = "governance"
  role          = "GOVERNANCE_ADMIN"
  authenticator = "SNOWFLAKE_JWT"
}
