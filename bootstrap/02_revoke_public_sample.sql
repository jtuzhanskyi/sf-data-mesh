-- Run once as ACCOUNTADMIN (Snowsight). Idempotent.
-- Why: the sample-data share grants USAGE to PUBLIC, so every role (e.g. MARKETING_ENGINEER) could read raw
-- TPC-H and bypass the domain model / view-based masking. Only SAMPLE_READER (Sales/Customer engineers,
-- PLATFORM_ADMIN) should read the source.
USE ROLE ACCOUNTADMIN;
REVOKE IMPORTED PRIVILEGES ON DATABASE SNOWFLAKE_SAMPLE_DATA FROM ROLE PUBLIC;
