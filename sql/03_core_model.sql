/* =====================================================================
   03_core_model.sql  --  run as FPA_ADMIN
   Conformed dimensions and facts, plus the plan inputs (drivers and
   customer-level opening balances at Dec FY2026) that the Snowpark forecast reads.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

CREATE OR REPLACE TABLE CORE.DIM_ACCOUNT (
  account_id VARCHAR(10) PRIMARY KEY, account_name VARCHAR, pnl_line VARCHAR, account_type VARCHAR, sort_order INT)
  COMMENT = 'Chart of accounts (synthetic)';
INSERT INTO CORE.DIM_ACCOUNT VALUES
 ('4000','Compute consumption revenue','Product revenue','REVENUE',10),
 ('4010','Storage revenue','Product revenue','REVENUE',11),
 ('4020','Data transfer revenue','Product revenue','REVENUE',12),
 ('4030','AI services revenue','Product revenue','REVENUE',13),
 ('4100','Professional services revenue','Professional services revenue','REVENUE',20),
 ('5000','Hosting - compute (AWS/Azure/GCP)','Cost of product revenue','COGS',30),
 ('5010','Hosting - storage','Cost of product revenue','COGS',31),
 ('5020','Hosting - data transfer','Cost of product revenue','COGS',32),
 ('5030','AI inference (GPU)','Cost of product revenue','COGS',33),
 ('5100','Support and SRE personnel','Cost of product revenue','COGS',34),
 ('5200','Professional services delivery','Cost of services revenue','COGS',40),
 ('6000','Salaries and benefits','People cost','OPEX',50),
 ('6050','Stock-based compensation','Stock-based compensation','SBC',55),
 ('6100','Software and tools','Other opex','OPEX',60),
 ('6200','Marketing programs','Other opex','OPEX',61),
 ('6300','Travel and entertainment','Other opex','OPEX',62),
 ('6400','Rent and facilities','Other opex','OPEX',63),
 ('6500','Professional fees','Other opex','OPEX',64),
 ('6600','Sales commissions','Other opex','OPEX',65),
 ('6700','R&D cloud environments','Other opex','OPEX',66);

CREATE OR REPLACE TABLE CORE.DIM_DEPARTMENT (dept_id VARCHAR(30) PRIMARY KEY, dept_name VARCHAR, budget_owner_role VARCHAR);
INSERT INTO CORE.DIM_DEPARTMENT VALUES
 ('CORP','Company-level (revenue and hosting)','CFO'),
 ('SALES','Sales','VP Sales'), ('MARKETING','Marketing','VP Marketing'),
 ('RND','Research and development','VP Engineering'), ('SUPPORT','Support and SRE (cost of revenue)','VP Support'),
 ('PROSERV','Professional services (cost of revenue)','VP Services'), ('GA','General and administrative','CFO');

-- Facts. FCT_GL_ACTUALS is appended monthly by the stream + task in 04.
CREATE OR REPLACE TABLE CORE.FCT_GL_ACTUALS (
  period DATE, account_id VARCHAR(10), dept_id VARCHAR(30), amount_usd NUMBER(18,2), loaded_at TIMESTAMP_LTZ,
  CONSTRAINT pk_gl PRIMARY KEY (period, account_id, dept_id));
INSERT INTO CORE.FCT_GL_ACTUALS SELECT period, account_id, dept_id, amount_usd, _loaded_at FROM RAW.GL_ACTUALS;

CREATE OR REPLACE TABLE CORE.FCT_BUDGET AS SELECT period, account_id, dept_id, amount_usd FROM RAW.BUDGET_FY2026;
CREATE OR REPLACE TABLE CORE.DIM_CUSTOMER AS SELECT * FROM RAW.CUSTOMERS;
CREATE OR REPLACE TABLE CORE.FCT_CONSUMPTION AS SELECT * FROM RAW.CONSUMPTION_MONTHLY;
CREATE OR REPLACE TABLE CORE.FCT_CAPACITY_CONTRACTS AS SELECT * FROM RAW.CAPACITY_CONTRACTS;
CREATE OR REPLACE TABLE CORE.FCT_CAPACITY_BALANCES AS SELECT * FROM RAW.CAPACITY_BALANCES;
CREATE OR REPLACE TABLE CORE.DIM_PRICE_LIST AS SELECT * FROM RAW.PRICE_LIST;
CREATE OR REPLACE TABLE CORE.FCT_DAILY_HOSTING_SPEND AS SELECT * FROM RAW.DAILY_HOSTING_SPEND;

-- Product revenue by month, tier, edition and cloud (consumption system of record)
CREATE OR REPLACE VIEW CORE.V_CONSUMPTION_MONTHLY AS
SELECT f.month, c.size_tier, c.edition, c.cloud, c.region, c.billing_model,
       COUNT(DISTINCT f.customer_id) AS active_customers, SUM(f.compute_credits) AS compute_credits,
       SUM(f.storage_tb) AS storage_tb, SUM(f.compute_rev_usd) AS compute_rev_usd, SUM(f.ai_rev_usd) AS ai_rev_usd,
       SUM(f.storage_rev_usd) AS storage_rev_usd, SUM(f.transfer_rev_usd) AS transfer_rev_usd,
       SUM(f.product_rev_usd) AS product_rev_usd,
       SUM(f.compute_rev_usd) / NULLIF(SUM(f.compute_credits), 0) AS realized_price_per_credit
FROM CORE.FCT_CONSUMPTION f JOIN CORE.DIM_CUSTOMER c ON c.customer_id = f.customer_id
GROUP BY ALL;

-- Trailing-12-month product revenue per customer (for the $1M-customer KPI)
CREATE OR REPLACE VIEW CORE.V_CUSTOMER_T12M AS
SELECT m.month, f.customer_id, c.billing_model, c.g2000_fictional,
       SUM(f.product_rev_usd) AS t12m_product_rev_usd
FROM (SELECT DISTINCT month FROM CORE.FCT_CONSUMPTION) m
JOIN CORE.FCT_CONSUMPTION f ON f.month BETWEEN DATEADD(month, -11, m.month) AND m.month
JOIN CORE.DIM_CUSTOMER c ON c.customer_id = f.customer_id
GROUP BY ALL;

-- RPO, cRPO and deferred revenue at Dec 31 2026 (billing-system snapshot). cRPO is the part
-- expected to be consumed in 12 months: min(remaining commitment, 12 x December consumption).
CREATE OR REPLACE VIEW CORE.V_RPO_SNAPSHOT AS
SELECT b.as_of_date,
       SUM(b.prepaid_balance_usd) AS deferred_revenue_usd,
       SUM(b.remaining_commit_usd) AS rpo_usd,
       SUM(LEAST(b.remaining_commit_usd, 12 * COALESCE(f.product_rev_usd, 0))) AS crpo_usd
FROM CORE.FCT_CAPACITY_BALANCES b
LEFT JOIN CORE.FCT_CONSUMPTION f ON f.customer_id = b.customer_id AND f.month = '2026-12-01'
GROUP BY b.as_of_date;

-- Plan inputs -------------------------------------------------------------
CREATE OR REPLACE TABLE PLAN.DRIVERS (
  driver_name VARCHAR PRIMARY KEY, driver_value FLOAT, updated_by VARCHAR, updated_at TIMESTAMP_LTZ)
  COMMENT = 'Driver table read by PLAN.FORECAST_SCENARIO. Snapshot before changing (see 07).';
INSERT INTO PLAN.DRIVERS SELECT driver_name, driver_value, CURRENT_USER(), CURRENT_TIMESTAMP() FROM RAW.DRIVERS;

-- Company-level opening balances (key/value): headcount by department, cash, receivables
CREATE OR REPLACE TABLE PLAN.OPENING_BALANCES (item VARCHAR PRIMARY KEY, amount FLOAT);
INSERT INTO PLAN.OPENING_BALANCES
SELECT 'hc_' || LOWER(dept_id), COUNT(*) FROM RAW.EMPLOYEES GROUP BY dept_id
UNION ALL
SELECT item, amount_usd FROM RAW.OPENING_BALANCES;

-- Customer-level opening state at Dec 2026 (one row per active customer). Mirrors scripts/verify_local.py.
CREATE OR REPLACE TABLE PLAN.OPENING_CUSTOMERS AS
SELECT c.customer_id, c.size_tier AS tier, c.edition, c.cloud, c.region, c.g2000_fictional AS g2000,
       c.billing_model = 'ON_DEMAND' AS on_demand,
       f.compute_rev_usd::FLOAT AS dec_compute_rev, f.compute_credits::FLOAT AS dec_compute_credits,
       f.storage_rev_usd::FLOAT AS dec_storage_rev, f.storage_tb::FLOAT AS dec_storage_tb,
       f.transfer_rev_usd::FLOAT AS dec_transfer_rev,
       IFF(f.compute_rev_usd > 0, f.ai_rev_usd / f.compute_rev_usd, 0)::FLOAT AS ai_share,
       f.product_rev_usd::FLOAT AS dec_product_rev,
       (SELECT SUM(y.product_rev_usd) FROM CORE.FCT_CONSUMPTION y
         WHERE y.customer_id = f.customer_id AND YEAR(y.month) = 2026)::FLOAT AS rev_2026,
       COALESCE(b.prepaid_balance_usd, 0)::FLOAT AS deferred_rev, COALESCE(b.remaining_commit_usd, 0)::FLOAT AS rpo,
       COALESCE(b.annual_commit_usd, 0)::FLOAT AS annual_commit,
       COALESCE(b.months_to_next_invoice, 0) AS months_to_anniversary, COALESCE(b.months_to_renewal, 0) AS months_to_renewal
FROM CORE.FCT_CONSUMPTION f
JOIN CORE.DIM_CUSTOMER c ON c.customer_id = f.customer_id
LEFT JOIN CORE.FCT_CAPACITY_BALANCES b ON b.customer_id = f.customer_id
WHERE f.month = '2026-12-01';

SELECT COUNT(*) AS customers, COUNT_IF(NOT on_demand) AS capacity_customers,
       ROUND(SUM(dec_product_rev), 2) AS dec_product_rev, ROUND(SUM(deferred_rev), 2) AS deferred_rev,
       ROUND(SUM(rpo), 2) AS rpo
FROM PLAN.OPENING_CUSTOMERS;   -- 319 | 274 | 4,212,733.77 | 5,214,344.21 | 37,715,139.22

-- Viewer grants on CORE (tables are listed explicitly; the roster table is never granted)
GRANT SELECT ON TABLE CORE.DIM_ACCOUNT             TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.DIM_DEPARTMENT          TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_GL_ACTUALS          TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_BUDGET              TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.DIM_CUSTOMER            TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_CONSUMPTION         TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_CAPACITY_CONTRACTS  TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_CAPACITY_BALANCES   TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.DIM_PRICE_LIST          TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_DAILY_HOSTING_SPEND TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  CORE.V_CONSUMPTION_MONTHLY   TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  CORE.V_CUSTOMER_T12M         TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  CORE.V_RPO_SNAPSHOT          TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.DRIVERS                 TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.OPENING_BALANCES        TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.OPENING_CUSTOMERS       TO ROLE FPA_VIEWER;
