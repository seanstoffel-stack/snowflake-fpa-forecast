/* =====================================================================
   02_stage_and_load.sql  --  run as FPA_ADMIN
   File format + internal stage, then COPY INTO the RAW tables.
   Getting the CSVs onto the stage (pick one):
     A) Repo is public: Git repository clone + COPY FILES (below).
     B) Snowsight: Data > Databases > FPA_LAB > RAW > Stages > LANDING >
        "+ Files", upload the data/ folder keeping sub-folders.
     C) Snowflake CLI: snow stage copy data/ @FPA_LAB.RAW.LANDING --recursive
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.RAW;

CREATE OR REPLACE FILE FORMAT FPA_LAB.RAW.CSV_STD
  TYPE = CSV
  SKIP_HEADER = 1
  FIELD_OPTIONALLY_ENCLOSED_BY = '"'
  NULL_IF = ('', 'NULL')
  EMPTY_FIELD_AS_NULL = TRUE
  ERROR_ON_COLUMN_COUNT_MISMATCH = TRUE;

CREATE STAGE IF NOT EXISTS FPA_LAB.RAW.LANDING
  FILE_FORMAT = FPA_LAB.RAW.CSV_STD
  DIRECTORY = (ENABLE = TRUE)
  ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
  COMMENT = 'Synthetic CSVs from the repo data/ folder';

-- ---------- Option A: from the public Git repo (replace <github-owner>) ----------
CREATE GIT REPOSITORY IF NOT EXISTS FPA_LAB.GIT.FPA_REPO
  API_INTEGRATION = FPA_GIT_API_INT
  ORIGIN = 'https://github.com/<github-owner>/snowflake-fpa-forecast.git';
ALTER GIT REPOSITORY FPA_LAB.GIT.FPA_REPO FETCH;
COPY FILES INTO @FPA_LAB.RAW.LANDING/history/
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/
  FILES = ('gl_actuals.csv', 'budget_fy2026.csv', 'subscriptions_monthly.csv', 'usage_weekly.csv',
           'hardware_units_monthly.csv', 'daily_spend.csv', 'employees.csv', 'drivers.csv',
           'opening_balances.csv');
COPY FILES INTO @FPA_LAB.RAW.LANDING/docs/
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/docs/;
-- data/incoming/ is copied later, in 04, to simulate the December close arriving.
ALTER STAGE FPA_LAB.RAW.LANDING REFRESH;
LIST @FPA_LAB.RAW.LANDING;

-- ---------- RAW tables ----------
CREATE OR REPLACE TABLE RAW.GL_ACTUALS (
  period DATE, account_id VARCHAR(10), dept_id VARCHAR(30), amount_usd NUMBER(18,2),
  _source_file VARCHAR, _loaded_at TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP());
CREATE OR REPLACE TABLE RAW.BUDGET_FY2026 (period DATE, account_id VARCHAR(10), dept_id VARCHAR(30), amount_usd NUMBER(18,2));
CREATE OR REPLACE TABLE RAW.SUBSCRIPTIONS_MONTHLY (month DATE, customer_id VARCHAR(12), segment VARCHAR(5), region VARCHAR(5), mrr_usd NUMBER(18,2));
CREATE OR REPLACE TABLE RAW.USAGE_WEEKLY (week_start DATE, customer_id VARCHAR(12), compute_hours NUMBER(18,1));
CREATE OR REPLACE TABLE RAW.HARDWARE_UNITS_MONTHLY (month DATE, product_id VARCHAR(20), units NUMBER(10,0));
CREATE OR REPLACE TABLE RAW.DAILY_SPEND (spend_date DATE, category VARCHAR(20), amount_usd NUMBER(18,2));
CREATE OR REPLACE TABLE RAW.EMPLOYEES (employee_id VARCHAR(8), job_title VARCHAR, dept_id VARCHAR(30), region VARCHAR(5),
  hire_date DATE, base_salary_usd NUMBER(12,0), bonus_target_pct NUMBER(5,2));
CREATE OR REPLACE TABLE RAW.DRIVERS (driver_name VARCHAR, driver_value FLOAT);
CREATE OR REPLACE TABLE RAW.OPENING_BALANCES (item VARCHAR, amount_usd NUMBER(18,2));
CREATE OR REPLACE TABLE RAW.FPA_DOCUMENTS (doc_id VARCHAR, doc_type VARCHAR, published_date DATE, title VARCHAR, body VARCHAR);
CREATE OR REPLACE TABLE RAW.CONTRACTS (contract_id VARCHAR, counterparty VARCHAR, contract_text VARCHAR);

-- ---------- COPY INTO (ON_ERROR = ABORT_STATEMENT: a bad file loads nothing) ----------
COPY INTO RAW.GL_ACTUALS (period, account_id, dept_id, amount_usd, _source_file)
  FROM (SELECT $1, $2, $3, $4, METADATA$FILENAME FROM @FPA_LAB.RAW.LANDING/history/)
  FILES = ('gl_actuals.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.BUDGET_FY2026          FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('budget_fy2026.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.SUBSCRIPTIONS_MONTHLY  FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('subscriptions_monthly.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.USAGE_WEEKLY           FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('usage_weekly.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.HARDWARE_UNITS_MONTHLY FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('hardware_units_monthly.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.DAILY_SPEND            FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('daily_spend.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.EMPLOYEES              FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('employees.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.DRIVERS                FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('drivers.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.OPENING_BALANCES       FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('opening_balances.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.FPA_DOCUMENTS          FROM @FPA_LAB.RAW.LANDING/docs/    FILES = ('fpa_documents.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.CONTRACTS              FROM @FPA_LAB.RAW.LANDING/docs/    FILES = ('contracts.csv') ON_ERROR = ABORT_STATEMENT;

-- Expected row counts (see README > Verify)
SELECT 'GL_ACTUALS' t, COUNT(*) n FROM RAW.GL_ACTUALS            -- 1692 (Jan 2023 - Nov 2026)
UNION ALL SELECT 'BUDGET_FY2026', COUNT(*) FROM RAW.BUDGET_FY2026            -- 432
UNION ALL SELECT 'SUBSCRIPTIONS_MONTHLY', COUNT(*) FROM RAW.SUBSCRIPTIONS_MONTHLY -- 11150
UNION ALL SELECT 'USAGE_WEEKLY', COUNT(*) FROM RAW.USAGE_WEEKLY              -- 48529
UNION ALL SELECT 'HARDWARE_UNITS_MONTHLY', COUNT(*) FROM RAW.HARDWARE_UNITS_MONTHLY -- 96
UNION ALL SELECT 'DAILY_SPEND', COUNT(*) FROM RAW.DAILY_SPEND                -- 4383
UNION ALL SELECT 'EMPLOYEES', COUNT(*) FROM RAW.EMPLOYEES                    -- 100
UNION ALL SELECT 'DRIVERS', COUNT(*) FROM RAW.DRIVERS
UNION ALL SELECT 'FPA_DOCUMENTS', COUNT(*) FROM RAW.FPA_DOCUMENTS            -- 12
UNION ALL SELECT 'CONTRACTS', COUNT(*) FROM RAW.CONTRACTS;                   -- 6
