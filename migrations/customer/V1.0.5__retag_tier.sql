-- The contract (contracts/customer/customer_profile.yaml) is the source of truth: tier SILVER, not GOLD.
ALTER TABLE CUSTOMER_DB.CURATED.MART_CUSTOMER_PROFILE SET TAG PLATFORM_DB.GOVERNANCE.PRODUCT_TIER = 'SILVER';
