/* =====================================================================
   00_bootstrap_accountadmin.sql  --  THE ONLY FILE THAT USES ACCOUNTADMIN
   Run once, top to bottom, as ACCOUNTADMIN. Everything after this file
   runs as FPA_ADMIN (builder) and is read by FPA_VIEWER (guest).

   Creates: roles, an X-Small warehouse with 60 s auto-suspend, a resource
   monitor with a hard credit cap, the empty FPA_LAB database (owned by
   FPA_ADMIN), Cortex / task privileges, and a Git API integration for a
   PUBLIC GitHub repo (no secret needed once the repo is public).
   Does not touch any other database or warehouse in the account.
   All data in this project is SYNTHETIC.
   ===================================================================== */
USE ROLE ACCOUNTADMIN;

-- ---------------------------------------------------------------- roles
CREATE ROLE IF NOT EXISTS FPA_ADMIN       COMMENT = 'Builds and owns the FPA_LAB demo (no account-level rights)';
CREATE ROLE IF NOT EXISTS FPA_APP         COMMENT = 'Owns the Streamlit app; read-only on data, can run the forecast procedure and agent';
CREATE ROLE IF NOT EXISTS FPA_VIEWER      COMMENT = 'Read-only guest: governed views, semantic view, agent, app';
CREATE ROLE IF NOT EXISTS FPA_EMEA_OWNER  COMMENT = 'Demo budget owner: sees only EMEA roster rows, salaries in bands';

-- hierarchy: admin inherits the narrower roles; admin rolls up to SYSADMIN (best practice)
GRANT ROLE FPA_VIEWER     TO ROLE FPA_APP;
GRANT ROLE FPA_APP        TO ROLE FPA_ADMIN;
GRANT ROLE FPA_EMEA_OWNER TO ROLE FPA_ADMIN;
GRANT ROLE FPA_ADMIN      TO ROLE SYSADMIN;

-- let the person running this bootstrap use the builder role
SET me = CURRENT_USER();
GRANT ROLE FPA_ADMIN TO USER IDENTIFIER($me);

-- ---------------------------------------------------------------- warehouse
CREATE WAREHOUSE IF NOT EXISTS FPA_WH
  WAREHOUSE_SIZE = 'XSMALL'
  AUTO_SUSPEND = 60
  AUTO_RESUME = TRUE
  INITIALLY_SUSPENDED = TRUE
  STATEMENT_TIMEOUT_IN_SECONDS = 600
  COMMENT = 'FPA_LAB demo warehouse (X-Small, 60 s auto-suspend)';

-- Hard cap. Resource monitors cover WAREHOUSE credits only. Cortex AI functions,
-- Cortex Search serving and ML/serverless features are billed separately; see README "Cost".
CREATE OR REPLACE RESOURCE MONITOR FPA_RM
  WITH CREDIT_QUOTA = 10
  FREQUENCY = MONTHLY
  START_TIMESTAMP = IMMEDIATELY
  TRIGGERS ON 50 PERCENT DO NOTIFY
           ON 90 PERCENT DO SUSPEND
           ON 100 PERCENT DO SUSPEND_IMMEDIATE;
ALTER WAREHOUSE FPA_WH SET RESOURCE_MONITOR = FPA_RM;

GRANT USAGE, OPERATE ON WAREHOUSE FPA_WH TO ROLE FPA_ADMIN;
GRANT USAGE          ON WAREHOUSE FPA_WH TO ROLE FPA_APP;
GRANT USAGE          ON WAREHOUSE FPA_WH TO ROLE FPA_VIEWER;
GRANT USAGE          ON WAREHOUSE FPA_WH TO ROLE FPA_EMEA_OWNER;

-- ---------------------------------------------------------------- database (owned by FPA_ADMIN)
CREATE DATABASE IF NOT EXISTS FPA_LAB
  DATA_RETENTION_TIME_IN_DAYS = 1
  COMMENT = 'Synthetic FP&A forecasting demo (fictional company). Safe to drop.';
GRANT OWNERSHIP ON DATABASE FPA_LAB TO ROLE FPA_ADMIN COPY CURRENT GRANTS;

-- ---------------------------------------------------------------- feature privileges
GRANT EXECUTE TASK ON ACCOUNT TO ROLE FPA_ADMIN;          -- streams + tasks (04)
GRANT DATABASE ROLE SNOWFLAKE.CORTEX_USER TO ROLE FPA_ADMIN;   -- AI functions, Search, Analyst, Agents
GRANT DATABASE ROLE SNOWFLAKE.CORTEX_USER TO ROLE FPA_APP;
GRANT DATABASE ROLE SNOWFLAKE.CORTEX_USER TO ROLE FPA_VIEWER;

-- Optional hardening (DECISION FOR THE ACCOUNT OWNER): CORTEX_USER is granted to PUBLIC by
-- default, so every role can call AI functions. Revoking it limits Cortex spend to the roles
-- above, but would also affect any other project in the account that relies on PUBLIC.
-- REVOKE DATABASE ROLE SNOWFLAKE.CORTEX_USER FROM ROLE PUBLIC;

-- Cross-region inference: this project calls claude-sonnet-4-5, which needs it in us-west-2.
-- It is assumed to be set already. Check with:
SHOW PARAMETERS LIKE 'CORTEX_ENABLED_CROSS_REGION' IN ACCOUNT;
-- If it is not set and you accept cross-region processing:
-- ALTER ACCOUNT SET CORTEX_ENABLED_CROSS_REGION = 'AWS_US';

-- ---------------------------------------------------------------- Git (public repo, no secret)
-- Replace <github-owner> with the GitHub account that hosts this repo once it is public.
CREATE API INTEGRATION IF NOT EXISTS FPA_GIT_API_INT
  API_PROVIDER = git_https_api
  API_ALLOWED_PREFIXES = ('https://github.com/<github-owner>/')
  ENABLED = TRUE
  COMMENT = 'Read-only access to a public GitHub repo for FPA_LAB';
GRANT USAGE ON INTEGRATION FPA_GIT_API_INT TO ROLE FPA_ADMIN;

-- ---------------------------------------------------------------- optional guest user (commented)
-- Prefer a live screen-share demo. If a guest login is required, create a time-boxed user
-- with only FPA_VIEWER. Never commit a password; set it in Snowsight and require MFA.
-- CREATE USER FPA_GUEST
--   DEFAULT_ROLE = FPA_VIEWER  DEFAULT_WAREHOUSE = FPA_WH
--   DAYS_TO_EXPIRY = 7  MUST_CHANGE_PASSWORD = TRUE
--   COMMENT = 'Time-boxed read-only guest for the FPA_LAB demo';
-- GRANT ROLE FPA_VIEWER TO USER FPA_GUEST;

-- Teardown of everything above: sql/99_teardown.sql
