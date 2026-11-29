# ADR 0008 — Snowpipe auto-ingest for Sales shipment events (mechanics test)

Status: accepted (2026-11-29)

## Context
ADR 0007 exposes order events through an external table (data stays in S3) and lists Snowpipe as the alternative for hot, governed data.
To compare the two paths on real behaviour, Sales gets a second JSON dataset, shipment events, ingested with Snowpipe.
Scope is deliberately small: mechanics only, no stream/task/PRODUCT view/contract.

## Decision
- Prefix `sales/shipments/dt=YYYY-MM-DD/*.json` in the same bucket; `SALES_S3_INT` and the IAM read policy cover both prefixes.
- `SALES_DB.RAW.SHIPMENTS_STAGE` -> `PIPE SHIPMENTS_PIPE (AUTO_INGEST)` -> native table `SHIPMENTS_LANDING (VALUE VARIANT, FILE_NAME, FILE_ROW_NUMBER, LOADED_AT)`.
- Snowflake uses one account-level SQS queue for S3 auto-refresh and Snowpipe: the pipe and the external table report the same
  `notification_channel`. S3 allows one notification resource per bucket, so it holds two prefix-filtered configurations pointing at that
  ARN (`sales/order_events/` -> external table, `sales/shipments/` -> pipe). A pipe on the order-events prefix was rejected: the same
  files would be ingested twice.
- `SALES_ENGINEER` creates the pipe (`CREATE PIPE` granted via the Sales domain's extra create privileges, i.e. on every non-PRODUCT Sales schema, wider than strictly needed); Snowpipe runs on serverless compute, no warehouse.

## Observed behaviour
| | Snowpipe (shipments) | External table (order events, ADR 0007) |
|---|---|---|
| Latency, S3 put -> rows queryable (n=5) | median **34 s** (15-47 s) | median ~78 s (75-86 s) |
| Data | copied into a native table | stays in S3 |
| Re-upload of the identical file | not loaded again (load metadata) | n/a (file list) |
| Stray `_SUCCESS` file under the prefix | ignored (`PATTERN = '.*[.]json'`) | ignored (same pattern) |
| Event with a missing field | lands as VARIANT, field reads NULL | same |
| Cost model | serverless per-file ingest credits + storage | query compute, no storage |
| Downstream | streams, time travel, masking policies possible | view-level controls only |

Measured with `scripts/measure_pipe_latency.py` (200 events per file, 2 s polling). Tiny files, so it shows direction, not scale.

## Consequences / limits
- Pipe load metadata (duplicate protection) is kept for 14 days; a file re-uploaded later with the same name can load again.
- `terraform/aws` requires `TF_VAR_snowflake_sqs_arn` (validated as an SQS ARN): an unset value fails the plan instead of dropping the notification.
- Recreating the external table or pipe keeps the same account-level queue ARN, so no AWS change is needed.
- Not built: stream + task into CURATED, PRODUCT view, contract, Marketing consumer (the ADR 0007 extension).
