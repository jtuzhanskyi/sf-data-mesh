terraform {
  required_version = ">= 1.6"

  # Local state, like the Snowflake root (ADR 0001). Credentials come from the environment (AWS_PROFILE / AWS_*).
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}
