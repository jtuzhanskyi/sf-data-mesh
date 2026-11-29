# Runbook: S3 order events (Sales external table)

No identifiers here: account ID, bucket name and profile live in `~/.snowflake/sf-data-mesh.env` (outside the repo).

## Env (one-time)
`AWS_PROFILE=sf-mesh` (dedicated sandbox account, never the default profile), `AWS_REGION=eu-central-1`,
`TF_VAR_aws_account_id`, `TF_VAR_s3_bucket_name`, `S3_BUCKET_NAME` (same value as the bucket name).
Human prerequisite: `bootstrap/04_storage_integration.sql` (CREATE INTEGRATION to PLATFORM_ADMIN).

## Apply order
1. **Snowflake root** (creates `SALES_S3_INT` with a *computed* role ARN, so the role need not exist yet):
   `export SNOWFLAKE_PRIVATE_KEY="$(cat $SNOWFLAKE_PRIVATE_KEY_PATH)"; terraform -chdir=terraform apply`
2. **AWS root** (bucket + role; trust needs the integration's IAM user and external ID):
   ```
   export TF_VAR_bucket_name="$S3_BUCKET_NAME"
   export TF_VAR_snowflake_iam_user_arn="$(terraform -chdir=terraform output -raw s3_integration_iam_user_arn)"
   export TF_VAR_snowflake_external_id="$(terraform -chdir=terraform output -raw s3_integration_external_id)"
   export TF_VAR_snowflake_sqs_arn=<notification_channel from step 4>   # keep it in the env file; if unset, apply DESTROYS the bucket notification (auto-refresh stops silently)
   terraform -chdir=terraform/aws apply
   ```
3. **Migrations** (stage, file format, external table): `scripts/deploy_migrations.sh`.
4. **Auto-refresh**: `SHOW EXTERNAL TABLES LIKE 'ORDER_EVENTS_EXT' IN SCHEMA SALES_DB.RAW` -> `notification_channel`, then
   `TF_VAR_snowflake_sqs_arn=<that ARN> terraform -chdir=terraform/aws apply` (adds the bucket notification).

## If the integration is recreated
Snowflake issues a new IAM user ARN and external ID: re-run steps 1-2 (the AWS trust policy is updated in place).

## Troubleshooting
- `Access Denied` on `LIST @stage`: trust policy ARN/external ID stale (re-run step 2), or the prefix in
  `storage_allowed_locations` differs from the stage URL.
- `Integration ... does not exist or not authorized`: SALES_ENGINEER lacks USAGE (Terraform grant in `s3_integration.tf`).
- New files not visible: auto-refresh not wired (step 4) or lag; `ALTER EXTERNAL TABLE ... REFRESH` forces it.

## Freshness gate
`sales_order_events` is fed on demand (`scripts/upload_order_events.py`), so its FRESHNESS rule (30 days on `EVENT_TS`) will breach 30 days after the
newest uploaded event; the smoke suite deliberately does not fail the deploy on that rule for this product. Re-upload before a demo.

## Expected refresh latency
Measured 2026-11-29 (n=5): files become queryable ~75–86 s after upload (S3 message reaches Snowflake in ~13–23 s, then ~1 min of registration).
Inspect: `SYSTEM$EXTERNAL_TABLE_PIPE_STATUS('SALES_DB.RAW.ORDER_EVENTS_EXT')` (`lastReceivedMessageTimestamp`, `pendingFileCount`;
the row count is the reliable signal) and `EXTERNAL_TABLE_FILE_REGISTRATION_HISTORY`. Details in ADR 0007.

## Snowpipe: shipments (ADR 0008)
Prefix `sales/shipments/`, pipe `SALES_DB.RAW.SHIPMENTS_PIPE` -> `SHIPMENTS_LANDING`.
1. Terraform (Snowflake root) widens `SALES_S3_INT`; run migrations (`scripts/deploy_migrations.sh`, V1.4.0 creates stage/table/pipe).
2. The pipe shares the external table's account-level SQS ARN (`SHOW PIPES IN SCHEMA SALES_DB.RAW` -> `notification_channel` shows the same value),
   so `TF_VAR_snowflake_sqs_arn` is enough. For `terraform/aws` also export `TF_VAR_bucket_name`, `TF_VAR_snowflake_iam_user_arn`, `TF_VAR_snowflake_external_id`,
   then `terraform -chdir=terraform/aws apply` (it adds the `sales/shipments/` notification and IAM read access).
3. Upload: `.venv/bin/python scripts/upload_shipments.py --day 2026-11-01`; latency: `scripts/measure_pipe_latency.py --runs 5`.
4. The pipe is left PAUSED between demos: `ALTER PIPE SALES_DB.RAW.SHIPMENTS_PIPE SET PIPE_EXECUTION_PAUSED = TRUE|FALSE` (resume before uploading; the behaviour smoke tests skip while paused).
5. Inspect: `SELECT SYSTEM$PIPE_STATUS('SALES_DB.RAW.SHIPMENTS_PIPE')` (`executionState`, `pendingFileCount`),
   `SELECT * FROM TABLE(SALES_DB.INFORMATION_SCHEMA.COPY_HISTORY(TABLE_NAME=>'SHIPMENTS_LANDING', START_TIME=>DATEADD(hour,-1,CURRENT_TIMESTAMP)))`.
   Files missing after a notification outage: `ALTER PIPE SALES_DB.RAW.SHIPMENTS_PIPE REFRESH`.
