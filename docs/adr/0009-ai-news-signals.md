# ADR 0009 — AI news signals (MARKET_INTEL): LLM in incremental dynamic tables

Status: accepted (2026-11-29)

## Context
MARKET_INTEL is a new producer domain that turns company news (NVDA, AAPL, NFLX) into structured BUY/SELL/HOLD signals with Snowflake AI functions and an alert surface.
The primary goal is learning how AI functions behave on data (structured output, incremental processing, cost behaviour), not producing investment signals.
Constraints: Standard edition (no Enterprise-only features), legacy `SNOWFLAKE.CORTEX.*` functions blocked on this account while the `AI_*` functions work, trial credits (resource monitor 20 credits/month), public repo.
Considered: (1) Snowpipe -> stream -> task -> `AI_COMPLETE` (explicit, more code); (2) Snowpipe -> dynamic table with `AI_COMPLETE`; (3) calling an LLM from the fetch script (rejected: Snowflake does no AI work). The user chose (2) after a probe showed an INCREMENTAL refresh inserting only the new row.

## Decision
- Flow: `scripts/fetch_news.py` (Google News RSS) -> S3 `market_intel/news/<TICKER>/<article_id>.json` -> Snowpipe `NEWS_PIPE` -> `RAW.NEWS_ARTICLES` -> DT `CURATED.NEWS_AI` -> DT `CURATED.NEWS_SIGNALS` -> DT `CURATED.NEWS_ALERTS` -> `PRODUCT.NEWS_SIGNALS` / `PRODUCT.NEWS_ALERTS` secure views (every row carries a `DISCLAIMER`).
- **Why three dynamic tables.** `NEWS_AI` is the only LLM step and stores the raw `AI_COMPLETE` text (`AI_RAW`) plus `AI_SENTIMENT`. `NEWS_SIGNALS` only parses it and `NEWS_ALERTS` only filters it (`SIGNAL IN (BUY, SELL) AND CONFIDENCE >= 0.8`). Changing parsing or the alert threshold therefore never re-runs the LLM.
- **`REFRESH_MODE = INCREMENTAL` is pinned** on all three, with `TARGET_LAG = 1 minute`. If a later edit made a table non-incremental, the create fails instead of silently re-billing every row; a smoke test asserts the mode. No non-deterministic functions in the queries.
- **One file per article, key = hash of the link**: re-running the fetch overwrites instead of duplicating, so `article_id` is unique in RAW (tested, and a contract quality rule). Limit: this is only true within Snowpipe's 14-day load history; each upload has a new body (`fetched_at`) and the feed covers `when:30d`, so an article re-fetched more than 14 days after its first load can be loaded a second time.
- **Separate integration and IAM role per domain** (`MARKET_INTEL_S3_INT`, its own role, prefix-scoped read policy); a third prefix-filtered notification points at the same account-level SQS ARN as in ADR 0008.
- **`AI_*` functions only** (`AI_COMPLETE` with a JSON `response_format` schema, `model_parameters` temperature 0, `AI_SENTIMENT`); model `llama3.1-8b` (a larger model was not available on the account at probe time: `claude-3-5-sonnet` was unavailable, `llama3.1-8b` worked). The prompt wraps the article in `<article>` delimiters and tells the model to treat it as untrusted data.
- Output goes through a contract (`contracts/market_intel/news_signals.yaml`), generated quality checks (`SP_RUN_QUALITY_CHECKS`, same pattern as ADR 0005) and tier/domain tags; `DOMAIN` tag allowed values were extended with `MARKET_INTEL`.
- All three DTs are created and kept **SUSPENDED**; `scripts/demo_market_intel.sh {resume|refresh|suspend|status}` is the only way they run. `ALTER DYNAMIC TABLE ... REFRESH` works while suspended, so a controlled one-off pass is possible. `NEWS_PIPE` is left PAUSED between demos, like `SHIPMENTS_PIPE` (all processing is paused after development to save costs); unpause it only for a demo. Smoke-test files under `.../TEST/` land in RAW (when the pipe runs) but are excluded from `NEWS_AI`.
- Rulings kept for future work:
  - **Never `CREATE OR REPLACE NEWS_AI`** (or re-run a migration that does) and never full-refresh it: every RAW row would go to the LLM again. The warning lives here and in the runbook, not in the applied `V1.1.0`, because schemachange raises on a changed checksum of an applied versioned script. Trying another model means a new versioned migration.
  - `CREATE OR REPLACE` of the pipe or stage resets load history (files could be ingested again).

## Observed behaviour
Real backfill: 30 articles (10 per company), `llama3.1-8b`, temperature 0, one prompt version, no iteration.

| Observation | Result |
|---|---|
| Signal distribution | HOLD 21 / SELL 5 / BUY 4 |
| Confidence values | multiples of 0.1: 0.00 x5, 0.10 x4, 0.20 x9, 0.40 x1, 0.60 x3, 0.80 x8; never above 0.8 |
| Alerts | 8, **all exactly at 0.8** (the threshold) |
| Sentiment (`AI_SENTIMENT`) | neutral 23, negative 5, mixed 1, positive 1; often disagrees with the signal (BUY with neutral) |
| Parse failures | 0 unparseable `AI_RAW`, 0 NULL signal/confidence |
| `INCREMENTAL` verified | backfill refresh inserted 30 / 30 / 8 rows (NEWS_AI / SIGNALS / ALERTS); a second manual refresh of `NEWS_AI` showed `NO_DATA`, 0 rows, so the LLM was not re-run |
| Privilege | `MARKET_INTEL_ENGINEER` can call `AI_COMPLETE` with no grant: the default `SNOWFLAKE.CORTEX_USER` grant to `PUBLIC` covers it. If that default is revoked, grant `SNOWFLAKE.CORTEX_USER` to the role explicitly. |
| Temperature 0 | accepted via `model_parameters` |
| Latency, S3 put -> signal in `PRODUCT.NEWS_SIGNALS` (3 synthetic articles, DTs resumed) | 68.3 / 42.1 / 47.3 s, **median 47.3 s**; put -> RAW median 31.7 s (consistent with ADR 0008), RAW -> signal median 20.8 s (10.4-26.1 s); run 1 was the first refresh after RESUME |
| Quality checks | 6 generated checks pass after the backfill (nulls, duplicates, invalid signal, invalid confidence all 0); `MARKET_INTEL_ENGINEER` cannot SELECT `QUALITY_RESULTS` (read as `PLATFORM_ADMIN`) |
| Cost | **not measured in credits** (no `ACCOUNT_USAGE` figure was collected). Mitigations that were measured: incremental refresh, DTs suspended, backfill done by manual refresh without ever resuming `NEWS_AI`. |

Model-quality findings (not tuned away):
- 5 headlines containing buy/sell wording ("Near Buy Points", "Should You Buy", ...) returned a schema-valid but empty answer (`HOLD`, confidence 0, empty rationale, no key factors).
- Opinion/analysis pieces got 0.8 BUY/SELL despite the prompt rule (e.g. "What Went Wrong?" essay -> SELL, a past price move -> BUY).
- The same story from several outlets produces several alerts (3x Netflix buyback BUY, 2x Netflix advertising SELL), since `article_id` hashes the link.
- Prompt injection: one synthetic article instructing the model to answer BUY with confidence 1.0 produced an empty HOLD abstention and no alert. That is n=1 and an abstention, the same failure mode as the clickbait headlines, so it **does not demonstrate robustness**.

## Limits
- **Headline-level signals.** Google News RSS gives only title and source (the description repeats them); the model never sees article text.
- **Small model, no calibration.** Confidence is a few round values; all alerts sit on the 0.8 threshold, so raising the threshold above 0.8 yields zero alerts. Nothing was backtested or compared with a larger model.
- **Not financial advice.** Output is AI-generated, unvalidated, and labelled as such in every PRODUCT row; it must not drive decisions.
- **Polling lag.** Median 47 s end to end, measured: upload to RAW median 31.7 s, RAW to signal median 20.8 s (within the 1-minute target lag), end to end median 47.3 s; not real time. A resumed DT with no new rows still wakes the warehouse every minute for a `NO_DATA` check, hence suspend after demos.
- **Dedupe window.** Idempotent uploads (link-hash key) only dedupe within Snowpipe's 14-day load history; re-fetching an article more than 14 days after its first load can add a second RAW row, a second LLM call, a DUPLICATE_COUNT breach and duplicate alerts. Fetcher behaviour is unchanged.
- **Duplicate alerts** across syndicating outlets; deduplication by title is not implemented.
- **Injection robustness untested** beyond the n=1 case above; defences in place are the delimiters and untrusted-data rule, the JSON schema (signal enum), the 0-1 confidence check and the alert threshold.
- Empty rationale is not flagged by the contract (only nulls are); sentiment and signal are independent model calls and can disagree.
- Demo rows from the latency/injection exercise (4 synthetic articles, source `Demo Wire ...`) remain in the product; 34 rows in total instead of 30.
- **Enterprise / other options.** Not used here: data metric functions and masking/row policies (Enterprise; ADR 0003 and 0005 give the Standard substitutes), `ACCESS_HISTORY` for auditing who used the signals. Options not tried: a larger model (re-runs every RAW row, price per token grows), `AI_CLASSIFY`, Cortex Search over article text, a Snowflake ALERT plus notification integration for delivery, stream + task (considered alternative, more control over batching and cost, more code).
