-- Run once as ACCOUNTADMIN (Snowsight). Idempotent.
-- Why: the human admin holds every <D>_OWNER role. With secondary roles enabled, IS_ROLE_IN_SESSION is true for
-- all of them, so a demo as MARKETING_ENGINEER would show unmasked PII and all regions (see ADR 0003).
USE ROLE ACCOUNTADMIN;
ALTER USER "tuzhanskyi" SET DEFAULT_SECONDARY_ROLES = ();
-- Already-open sessions: run USE SECONDARY ROLES NONE;
