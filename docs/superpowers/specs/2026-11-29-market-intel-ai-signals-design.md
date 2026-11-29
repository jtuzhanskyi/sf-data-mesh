# MARKET_INTEL: AI news signals — design

Date: 2026-11-29 · Status: draft, awaiting approval

## Intent and why
A new producer data product that turns company news (NVIDIA, Apple, Netflix) into structured
Buy/Sell/Hold signals with Snowflake AI functions, and raises an alert for strong, confident signals.
Primary goal: **learn how Snowflake AI functions work on data** (structured output, incremental
processing, cost behaviour). Secondary: reusable later with other companies/sources.
Not financial advice; every PRODUCT object says so.

## Goals
- Backfill the latest 10 news articles per company (30 total) from public RSS, land them on S3.
- Near-real-time path: S3 -> Snowpipe -> dynamic tables; end-to-end about 1.5-2 min.
- `AI_COMPLETE` with a JSON schema: `signal` (BUY/SELL/HOLD), `confidence` (0-1), `rationale`,
  `key_factors`; plus `AI_SENTIMENT` stored alongside for comparison.
- Alert surface: rows where `signal <> 'HOLD'` and `confidence >= 0.8` (threshold is one config value).
- Follow existing mesh conventions: domain module in Terraform, schemachange migrations,
  contract in `contracts/market_intel/`, generated quality checks, PRODUCT secure views, ADR, tests.

## Non-goals
- No real-time streaming feed, no paid news API, no price data, no backtesting.
- No email/Slack delivery of alerts (optional later step: Snowflake ALERT + notification integration).
- No model comparison or fine-tuning (model is one config value; trying a bigger model is a later experiment).

## Anti-goals (failure even if it "works")
- LLM re-billed for already-processed articles (must be incremental).
- Credits burned by a forgotten refresh (monitor 20 credits/month).
- Output presented as advice, or low-confidence signals surfaced as alerts.

## Constraints
- Standard edition: no masking/row policies or DMFs; legacy `SNOWFLAKE.CORTEX.*` blocked, **`AI_*` functions work**
  (probed 2026-11-29: `AI_COMPLETE`, `AI_SENTIMENT`, `AI_CLASSIFY`, JSON `response_format`; `llama3.1-8b` available,
  `claude-3-5-sonnet` not).
- Region AWS_EU_CENTRAL_1. Trial credits: dynamic tables stay suspended outside demos.
- Repo is public: no secrets; S3 bucket name from `~/.snowflake/sf-data-mesh.env`.
- Commits go straight to `main`.

## Approaches considered
1. **Snowpipe -> stream -> task -> `AI_COMPLETE`**: explicit, polling task; more code (procedures, task graph).
2. **Snowpipe -> dynamic table with `AI_COMPLETE` (chosen)**: declarative. Verified by probe that
   `refresh_mode=INCREMENTAL` is accepted and a 1-row insert refreshes with `insertedRows:1, copiedRows:0`,
   i.e. the LLM runs only for new rows.
3. **LLM call inside the fetch script**: Snowflake does not do the AI work, defeats the learning goal. Rejected.

Picked 2 (user choice, after the probe). Risk: dynamic table refresh mode could degrade to FULL after later
edits; mitigated by pinning `refresh_mode=INCREMENTAL` (create fails instead of silently re-billing) and a test
asserting the mode.

## Design
```
scripts/fetch_news.py (RSS, 10/company) -> s3://<bucket>/market_intel/news/<company>/<ts>.json
  -> Snowpipe MARKET_INTEL.RAW.NEWS_PIPE -> RAW.NEWS_ARTICLES (VARIANT + typed cols, dedupe key = url hash)
  -> DT CURATED.NEWS_SIGNALS (INCREMENTAL, lag 1 min): AI_COMPLETE(json schema) + AI_SENTIMENT
  -> DT CURATED.NEWS_ALERTS  (INCREMENTAL): strong signals only
  -> PRODUCT.NEWS_SIGNALS, PRODUCT.NEWS_ALERTS (secure views, disclaimer column/comment)
```
- **Domain:** new `MARKET_INTEL` producer domain via the existing Terraform domain module (roles, schemas,
  warehouse usage); Marketing may consume the PRODUCT views (read-only, same pattern as Sales/Customer).
- **S3:** new prefix on the existing bucket, new stage and pipe reusing `SALES_S3_INT`-style integration
  (extend the storage integration allowed locations or add a sibling integration; builder decides,
  prefer the least change to `terraform/aws`).
- **Prompt:** system-style instruction to return only the JSON schema, treat the article as the only
  evidence, say HOLD when evidence is thin; model and threshold in one config location (a small config
  table or migration variable).
- **Dedupe:** the fetch script is re-runnable; Snowpipe load plus a unique article key in CURATED prevents
  reprocessing the same article.
- **Contract and quality:** `contracts/market_intel/news_signals.yaml` (columns, tier, owner, consumers,
  freshness, rules: confidence in [0,1], signal in allowed set, no null rationale). Generated checks per
  ADR 0005; the `generate --check` CI step covers it.
- **Cost control:** 30 articles, 8B model, DTs created suspended; `scripts/demo_market_intel.sh` resumes,
  refreshes on demand, shows results, re-suspends (same pattern as `demo_tasks.sh`).
- **Tests:** smoke tests for roles/objects, a pipe-ingest test, DT refresh-mode = INCREMENTAL, output-shape
  test (valid signal values, confidence range), alert-threshold test, PRODUCT view access test.
  CI cannot call RSS or the LLM, so those paths are local/demo only, as with S3 order events.
- **Docs:** ADR 0009 (AI functions on Standard, incremental DT choice, probe findings), runbook,
  CLAUDE.md status line.

## Left to the builder
- Exact storage-integration approach; RSS feed URLs and parsing library (prefer stdlib or a tiny dependency);
  column names; whether the config lives in a table or a variable; the precise JSON schema text.

## Decisions I made without asking (please check)
- Model `llama3.1-8b`, alert threshold 0.8, target lag 1 minute, 10 articles per company.
- Google News RSS per company as the source (free, no key); swappable behind the fetch script.
- Marketing gets read access to PRODUCT views but no new Marketing product is built now.
