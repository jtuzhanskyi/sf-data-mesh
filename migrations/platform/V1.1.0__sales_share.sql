-- Task 11: outbound share for the Sales data product (secure view only; shares require secure views).
-- Runs as PLATFORM_ADMIN (holds CREATE SHARE). Consumers get no tables, only the PRODUCT view.
CREATE SHARE IF NOT EXISTS SALES_DAILY_REVENUE_SHARE
    COMMENT = 'Data product SALES_DAILY_REVENUE (domain SALES, owner sales-team); contract: contracts/sales/sales_daily_revenue.yaml';
GRANT USAGE ON DATABASE SALES_DB TO SHARE SALES_DAILY_REVENUE_SHARE;
GRANT USAGE ON SCHEMA SALES_DB.PRODUCT TO SHARE SALES_DAILY_REVENUE_SHARE;
GRANT SELECT ON VIEW SALES_DB.PRODUCT.SALES_DAILY_REVENUE TO SHARE SALES_DAILY_REVENUE_SHARE;
