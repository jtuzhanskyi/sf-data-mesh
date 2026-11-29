-- Governed product over the S3 external table (contracts/sales/sales_order_events.yaml, ADR 0007).
-- VARIANT -> typed columns: TRY_* casts turn wrong-typed values into NULL (never a query error); missing/new JSON fields
-- (e.g. shipping.carrier from schema v2) read as NULL. Duplicate deliveries collapse to one row per EVENT_ID.
-- PII fields live inside the VARIANT, so masking is by convention in the view (ADR 0003) and tags sit on the view columns.
CREATE OR REPLACE SECURE VIEW SALES_DB.PRODUCT.SALES_ORDER_EVENTS AS
WITH parsed AS (
    SELECT VALUE:event_id::STRING                              AS EVENT_ID,
           VALUE:event_type::STRING                            AS EVENT_TYPE,
           TRY_TO_TIMESTAMP_LTZ(VALUE:event_ts::STRING)        AS EVENT_TS,
           EVENT_DATE,
           TRY_TO_NUMBER(VALUE:schema_version::STRING)         AS SCHEMA_VERSION,
           TRY_TO_NUMBER(VALUE:order_id::STRING)               AS ORDER_KEY,
           TRY_TO_NUMBER(VALUE:customer_id::STRING)            AS CUSTOMER_KEY,
           TRY_TO_NUMBER(VALUE:amount::STRING, 18, 2)          AS AMOUNT,
           VALUE:currency::STRING                              AS CURRENCY,
           VALUE:shipping.carrier::STRING                      AS CARRIER,
           VALUE:shipping.email::STRING                        AS SHIPPING_EMAIL,
           VALUE:ip_address::STRING                            AS IP_ADDRESS
    FROM SALES_DB.RAW.ORDER_EVENTS_EXT
    QUALIFY ROW_NUMBER() OVER (PARTITION BY VALUE:event_id::STRING ORDER BY VALUE:event_ts::STRING) = 1
)
SELECT EVENT_ID, EVENT_TYPE, EVENT_TS, EVENT_DATE, SCHEMA_VERSION, ORDER_KEY, CUSTOMER_KEY, AMOUNT, CURRENCY, CARRIER,
       PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(SHIPPING_EMAIL, 'SALES') AS SHIPPING_EMAIL,
       PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(IP_ADDRESS, 'SALES')     AS IP_ADDRESS
FROM parsed;

-- Product tags (values match the contract; Standard edition: tags only).
ALTER VIEW SALES_DB.PRODUCT.SALES_ORDER_EVENTS SET TAG
    PLATFORM_DB.GOVERNANCE.DOMAIN = 'SALES',
    PLATFORM_DB.GOVERNANCE.DATA_OWNER = 'sales-team',
    PLATFORM_DB.GOVERNANCE.PRODUCT_TIER = 'SILVER';

ALTER VIEW SALES_DB.PRODUCT.SALES_ORDER_EVENTS MODIFY COLUMN
    SHIPPING_EMAIL SET TAG PLATFORM_DB.GOVERNANCE.PII = 'CONTACT',
    IP_ADDRESS     SET TAG PLATFORM_DB.GOVERNANCE.PII = 'IDENTIFIER';
