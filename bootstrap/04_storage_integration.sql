-- Run once as ACCOUNTADMIN (Snowsight). Idempotent.
-- Why: the storage integration for the Sales S3 order events is created by Terraform as PLATFORM_ADMIN,
-- and CREATE INTEGRATION is an account-level privilege only ACCOUNTADMIN can grant.
USE ROLE ACCOUNTADMIN;
GRANT CREATE INTEGRATION ON ACCOUNT TO ROLE PLATFORM_ADMIN;
