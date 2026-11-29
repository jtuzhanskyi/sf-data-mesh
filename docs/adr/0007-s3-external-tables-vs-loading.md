# ADR 0007 — S3 order events: external table for access, secure view for the product

Status: accepted (2026-11-29)

## Context
Interview Q4: *How would you expose S3 data in Snowflake and share data between domains?* (external tables vs loading, VARIANT for flexible JSON.)
Sales receives JSON order events (created / paid / shipped / returned) from an upstream system into S3.

## Decision
- **Access without loading.** Storage integration `SALES_S3_INT` (Terraform, IAM role assumed by Snowflake with an external ID, read-only on
  `sales/order_events/`) -> external stage -> external table `SALES_DB.RAW.ORDER_EVENTS_EXT` with the payload in a **VARIANT** column `VALUE`
  and a virtual `EVENT_DATE` partition column parsed from the `dt=YYYY-MM-DD` folder. `AUTO_REFRESH` via S3 -> SQS (~3 minutes observed).
- **VARIANT for drift, typed contract on top.** Schema v2 added `shipping.carrier`; nothing broke. The PRODUCT view `SALES_ORDER_EVENTS` casts with
  `TRY_*` (bad values -> NULL, never a query error), reads missing fields as NULL and deduplicates redelivered events by `EVENT_ID`. The typed schema,
  tier, owner, SLA and quality rules live in `contracts/sales/sales_order_events.yaml`.
- **Sharing between domains = PRODUCT views only.** Marketing gets `SALES_DB.PRODUCT_R` (already granted) and builds
  `REPORTING.ORDER_EVENTS_BY_NATION` from `SALES_ORDER_EVENTS` + `CUSTOMER_PROFILE`; it cannot read the stage or the external table.
  PII (`SHIPPING_EMAIL`, `IP_ADDRESS`) is masked inside the view by `MASK_PII_STRING` (ADR 0003); tags sit on the view columns because the PII fields live inside the VARIANT.
- The contract generator now emits one quality procedure per domain (several products per domain).

## External table vs loading (COPY / Snowpipe)
| | External table (chosen here) | Load into a native table (COPY / Snowpipe) |
|---|---|---|
| Data location | stays in S3, no Snowflake storage | copied into Snowflake storage |
| Freshness | event notification -> metadata refresh, minutes | Snowpipe: ~1 min; COPY: on schedule |
| Query speed | slower (reads files; partition pruning only via path) | fastest (micro-partitions, clustering) |
| Features | no streams, time travel, clustering, standard masking policies; view-level controls only | all native features, streams/tasks for incremental pipelines |
| Cost | pay per query compute + file listing/refresh; no storage | storage + load compute, cheaper queries |
| Schema drift | VARIANT, schema-on-read | VARIANT column in RAW, or typed after transformation |
| Good for | exploration, rarely queried or very large data, other tools also read the bucket | curated, frequently queried, governed products |

Measured here (tiny data, 1,003 rows, group-by, result cache off, median of 5): external table 0.20 s vs loaded copy 0.13 s. Small sample,
so it only illustrates the direction, not scale behaviour.

## Measured refresh latency (2026-11-29)
Five sequential single-file uploads (200 events each, polled every 2 s, clocks within 0.1 s): S3 message received by Snowflake +13–23 s (mean ~18 s);
rows queryable +75–86 s (median 78 s, mean 80 s). The gap between message and visibility was a steady ~62 s in every run, which suggests a fixed
processing/batching step inside Snowflake (inference; not documented). Earlier one-off observations were slower (~105–195 s), so treat it as
"about a minute and a half, not guaranteed". `ALTER EXTERNAL TABLE ... REFRESH` forces immediate registration. For seconds-level latency use
Snowpipe Streaming or a Kafka connector instead.

## Consequences / limits
- AWS trust is bound to the integration: recreating `SALES_S3_INT` issues a new IAM user and external ID, so both Terraform roots must be re-applied (runbook `docs/runbooks/s3-order-events.md`).
- The partition expression is depth-dependent (`SPLIT_PART(METADATA$FILENAME, '/', 3)`): a different prefix needs a new external table.
- Freshness SLA is loose (30 days) because synthetic data lands on demand.
- Standard edition: view-convention masking, no ACCESS_HISTORY lineage on the bucket reads.
- **Snowpipe extension (mechanics tested in ADR 0008; the governed product below is not built):** same bucket and prefix, a `RAW` VARIANT table fed by a pipe, a stream and task into a typed CURATED table, and the PRODUCT view re-pointed at it; the contract stays unchanged.

## How to say it in the interview
1. For Q4 I start from access pattern: if the data is queried rarely, is huge, or other tools share the bucket, I expose it in place with a storage integration, external stage and external table.
2. The integration uses an IAM role with an external ID, so no keys are stored in Snowflake, and it is scoped read-only to one prefix.
3. JSON lands as VARIANT so schema drift (a new field in v2 events) doesn't break ingestion; a view with `TRY_CAST` provides the typed contract.
4. If it becomes hot or needs streams, masking policies or time travel, I load it with Snowpipe into a native table and keep the same product view and contract.
5. Between domains I only share governed secure views: PII masked, tagged, contract-checked; consumers never see the stage or raw table.
6. I compared both paths on cost, latency and features, and I'd justify the switch with those numbers.
