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

-- ---------- Option A: from the public Git repo (change the owner if you fork) ----------
CREATE GIT REPOSITORY IF NOT EXISTS FPA_LAB.GIT.FPA_REPO
  API_INTEGRATION = FPA_GIT_API_INT
  ORIGIN = 'https://github.com/seanstoffel-stack/snowflake-fpa-forecast.git';
ALTER GIT REPOSITORY FPA_LAB.GIT.FPA_REPO FETCH;
COPY FILES INTO @FPA_LAB.RAW.LANDING/history/
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/
  FILES = ('gl_actuals.csv', 'budget_fy2027.csv', 'customers.csv', 'consumption_monthly.csv',
           'capacity_contracts.csv', 'capacity_balances.csv', 'price_list.csv', 'daily_hosting_spend.csv',
           'employees.csv', 'drivers.csv', 'opening_balances.csv', 'plan_versions_fy2027.csv');
COPY FILES INTO @FPA_LAB.RAW.LANDING/docs/
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/docs/;
-- data/incoming/ is copied later, in 04, to simulate the December close arriving.
ALTER STAGE FPA_LAB.RAW.LANDING REFRESH;
LIST @FPA_LAB.RAW.LANDING;

-- ---------- RAW tables ----------
CREATE OR REPLACE TABLE RAW.GL_ACTUALS (
  period DATE, account_id VARCHAR(10), dept_id VARCHAR(30), amount_usd NUMBER(18,2),
  _source_file VARCHAR, _loaded_at TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP());
CREATE OR REPLACE TABLE RAW.BUDGET_FY2027 (period DATE, account_id VARCHAR(10), dept_id VARCHAR(30), amount_usd NUMBER(18,2));
-- FY2027 Low / High budget cases and the Q2-close / Q3-close forecast snapshots (scripts/generate_plan_versions.py)
CREATE OR REPLACE TABLE RAW.PLAN_VERSIONS_FY2027 (version VARCHAR(30), period DATE, account_id VARCHAR(10), dept_id VARCHAR(30), amount_usd NUMBER(18,2));
CREATE OR REPLACE TABLE RAW.CUSTOMERS (customer_id VARCHAR(12), size_tier VARCHAR(10), edition VARCHAR(20), cloud VARCHAR(10),
  region VARCHAR(10), g2000_fictional BOOLEAN, billing_model VARCHAR(12), first_month DATE, churn_month DATE);
CREATE OR REPLACE TABLE RAW.CONSUMPTION_MONTHLY (month DATE, customer_id VARCHAR(12), compute_credits NUMBER(18,1),
  storage_tb NUMBER(18,2), compute_rev_usd NUMBER(18,2), ai_rev_usd NUMBER(18,2), storage_rev_usd NUMBER(18,2),
  transfer_rev_usd NUMBER(18,2), product_rev_usd NUMBER(18,2));
CREATE OR REPLACE TABLE RAW.CAPACITY_CONTRACTS (contract_id VARCHAR(12), customer_id VARCHAR(12), start_month DATE, end_month DATE,
  term_years INT, annual_commit_usd NUMBER(18,2), total_commit_usd NUMBER(18,2), rollover_in_usd NUMBER(18,2), edition VARCHAR(20),
  credit_discount_pct NUMBER(5,2), billing_terms VARCHAR(20), rollover_allowed BOOLEAN);
CREATE OR REPLACE TABLE RAW.CAPACITY_BALANCES (customer_id VARCHAR(12), contract_id VARCHAR(12), as_of_date DATE,
  prepaid_balance_usd NUMBER(18,2), remaining_commit_usd NUMBER(18,2), annual_commit_usd NUMBER(18,2),
  months_to_next_invoice INT, months_to_renewal INT);
CREATE OR REPLACE TABLE RAW.PRICE_LIST (edition VARCHAR(20), region VARCHAR(10), list_price_per_credit_usd NUMBER(8,2));
CREATE OR REPLACE TABLE RAW.DAILY_HOSTING_SPEND (spend_date DATE, cloud VARCHAR(10), amount_usd NUMBER(18,2));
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
COPY INTO RAW.BUDGET_FY2027          FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('budget_fy2027.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.PLAN_VERSIONS_FY2027   FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('plan_versions_fy2027.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.CUSTOMERS            FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('customers.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.CONSUMPTION_MONTHLY  FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('consumption_monthly.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.CAPACITY_CONTRACTS   FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('capacity_contracts.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.CAPACITY_BALANCES    FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('capacity_balances.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.PRICE_LIST           FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('price_list.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.DAILY_HOSTING_SPEND  FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('daily_hosting_spend.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.EMPLOYEES              FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('employees.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.DRIVERS                FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('drivers.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.OPENING_BALANCES       FROM @FPA_LAB.RAW.LANDING/history/ FILES = ('opening_balances.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.FPA_DOCUMENTS          FROM @FPA_LAB.RAW.LANDING/docs/    FILES = ('fpa_documents.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.CONTRACTS              FROM @FPA_LAB.RAW.LANDING/docs/    FILES = ('order_forms.csv') ON_ERROR = ABORT_STATEMENT;

-- Expected row counts (see README > Verify)
SELECT 'GL_ACTUALS' t, COUNT(*) n FROM RAW.GL_ACTUALS                  -- 2211 (Feb 2023 - Dec 2026)
UNION ALL SELECT 'BUDGET_FY2027', COUNT(*) FROM RAW.BUDGET_FY2027            -- 588
UNION ALL SELECT 'PLAN_VERSIONS_FY2027', COUNT(*) FROM RAW.PLAN_VERSIONS_FY2027 -- 2354 (Low 588, High 588, FCST_Q2 589, FCST_Q3 589)
UNION ALL SELECT 'CUSTOMERS', COUNT(*) FROM RAW.CUSTOMERS                    -- 386
UNION ALL SELECT 'CONSUMPTION_MONTHLY', COUNT(*) FROM RAW.CONSUMPTION_MONTHLY -- 10277
UNION ALL SELECT 'CAPACITY_CONTRACTS', COUNT(*) FROM RAW.CAPACITY_CONTRACTS  -- 458
UNION ALL SELECT 'CAPACITY_BALANCES', COUNT(*) FROM RAW.CAPACITY_BALANCES    -- 274
UNION ALL SELECT 'PRICE_LIST', COUNT(*) FROM RAW.PRICE_LIST                  -- 9
UNION ALL SELECT 'DAILY_HOSTING_SPEND', COUNT(*) FROM RAW.DAILY_HOSTING_SPEND -- 4383
UNION ALL SELECT 'EMPLOYEES', COUNT(*) FROM RAW.EMPLOYEES                    -- 100
UNION ALL SELECT 'DRIVERS', COUNT(*) FROM RAW.DRIVERS
UNION ALL SELECT 'FPA_DOCUMENTS', COUNT(*) FROM RAW.FPA_DOCUMENTS            -- 14
UNION ALL SELECT 'CONTRACTS', COUNT(*) FROM RAW.CONTRACTS;                   -- 6 order forms
