-- Query-in-place access to JSON order events in S3 (ADR 0007). {{ s3_bucket }} is passed by deploy_migrations.sh (repo is public).
CREATE OR REPLACE FILE FORMAT SALES_DB.RAW.FF_JSON_EVENTS TYPE = JSON;

CREATE OR REPLACE STAGE SALES_DB.RAW.ORDER_EVENTS_STAGE
  URL = 's3://{{ s3_bucket }}/sales/order_events/'
  STORAGE_INTEGRATION = SALES_S3_INT
  FILE_FORMAT = SALES_DB.RAW.FF_JSON_EVENTS;

-- VALUE stays VARIANT (schema drift tolerated); EVENT_DATE comes from the dt=YYYY-MM-DD folder for partition pruning
-- (METADATA$FILENAME is the full key: sales/order_events/dt=.../file.json; partition expressions allow only simple functions).
CREATE OR REPLACE EXTERNAL TABLE SALES_DB.RAW.ORDER_EVENTS_EXT (
  EVENT_DATE DATE AS TO_DATE(SPLIT_PART(SPLIT_PART(METADATA$FILENAME, '/', 3), '=', 2))
)
PARTITION BY (EVENT_DATE)
LOCATION = @SALES_DB.RAW.ORDER_EVENTS_STAGE
AUTO_REFRESH = TRUE
FILE_FORMAT = (FORMAT_NAME = 'SALES_DB.RAW.FF_JSON_EVENTS')
PATTERN = '.*[.]json';
