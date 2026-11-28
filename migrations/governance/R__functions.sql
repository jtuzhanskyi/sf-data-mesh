-- COPY GRANTS: R__ scripts re-run only when their own checksum changes, so a body edit must keep the
-- USAGE grants from R__grants.sql.
-- PII masking by convention: PRODUCT secure views wrap PII-tagged columns in this function.
-- Unmasked for <OWNER_DOMAIN>_ENGINEER (and above, via the role hierarchy); NULL stays NULL.
CREATE OR REPLACE SECURE FUNCTION PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(VAL STRING, OWNER_DOMAIN STRING)
COPY GRANTS
RETURNS STRING
AS $$
    CASE
        WHEN VAL IS NULL THEN NULL
        WHEN IS_ROLE_IN_SESSION(OWNER_DOMAIN || '_ENGINEER') THEN VAL
        ELSE '***MASKED***'
    END
$$;

-- Region row filter by convention: PRODUCT secure views add WHERE REGION_ALLOWED(<region col>).
-- CUSTOMER_ENGINEER (and above) sees all regions; other roles only mapped ones; NULL region = deny.
CREATE OR REPLACE SECURE FUNCTION PLATFORM_DB.GOVERNANCE.REGION_ALLOWED(REGION STRING)
COPY GRANTS
RETURNS BOOLEAN
AS $$
    COALESCE(
        IS_ROLE_IN_SESSION('CUSTOMER_ENGINEER')
        OR (
            REGION IS NOT NULL
            AND EXISTS (
                SELECT 1 FROM PLATFORM_DB.GOVERNANCE.REGION_ACCESS RA
                WHERE IS_ROLE_IN_SESSION(RA.ROLE_NAME) AND RA.REGION_NAME = REGION
            )
        ),
        FALSE
    )
$$;
