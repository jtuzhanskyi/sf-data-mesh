# Bootstrap (one-time, manual)

The only ClickOps in the project. Everything else is deployed from CI.

## 1. Check edition
```sql
USE ROLE ACCOUNTADMIN;
CREATE DATABASE IF NOT EXISTS EDITION_PROBE; CREATE TAG EDITION_PROBE.PUBLIC.T; DROP DATABASE EDITION_PROBE;
SELECT CURRENT_ORGANIZATION_NAME(), CURRENT_ACCOUNT_NAME(), CURRENT_USER();
```
Tag creation must succeed (Enterprise+). Note the three values — they become env vars / GitHub secrets.

## 2. Generate the deployer key pair (local only, never commit)
```bash
mkdir -p ~/.snowflake/keys && cd ~/.snowflake/keys
openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out svc_deployer.p8 -nocrypt
openssl rsa -in svc_deployer.p8 -pubout -out svc_deployer.pub
chmod 600 svc_deployer.p8
# public key body as one line, for the SQL script:
grep -v 'PUBLIC KEY' svc_deployer.pub | tr -d '\n'; echo
```

## 3. Run `01_bootstrap.sql` in Snowsight as ACCOUNTADMIN
Replace `<PUBLIC_KEY_BODY>` and `<ADMIN_USER>` in your Snowsight copy only.

## 4. Local env for smoke tests
```bash
export SNOWFLAKE_ORGANIZATION_NAME=...   SNOWFLAKE_ACCOUNT_NAME=...
export SNOWFLAKE_USER=SVC_DEPLOYER       SNOWFLAKE_PRIVATE_KEY_PATH=~/.snowflake/keys/svc_deployer.p8
.venv/bin/pytest -m smoke tests/smoke/test_01_bootstrap.py
```

## 5. HCP Terraform + GitHub (Task 1 step 8)
- HCP org + workspace `sf-data-mesh-sandbox`, execution mode **Local**; create a user API token.
- GitHub secrets: `SNOWFLAKE_ORGANIZATION_NAME`, `SNOWFLAKE_ACCOUNT_NAME`, `SNOWFLAKE_PRIVATE_KEY` (contents of the `.p8`), `TF_API_TOKEN`.
- GitHub variables: `TF_CLOUD_ORGANIZATION`, `TF_WORKSPACE`, `TF_VAR_admin_user`.

## 4. Storage integration privilege (S3 order events)
Run `04_storage_integration.sql` as ACCOUNTADMIN: grants `CREATE INTEGRATION` to `PLATFORM_ADMIN` so Terraform can create `SALES_S3_INT`.
