-- Product tags on the mart (values match contracts/sales/sales_daily_revenue.yaml; Standard edition: tags only).
ALTER TABLE SALES_DB.CURATED.MART_DAILY_REVENUE SET TAG
    PLATFORM_DB.GOVERNANCE.DOMAIN = 'SALES',
    PLATFORM_DB.GOVERNANCE.DATA_OWNER = 'sales-team',
    PLATFORM_DB.GOVERNANCE.PRODUCT_TIER = 'GOLD';
