/* =====================================================================
   03_core_model.sql  --  run as FPA_ADMIN
   Conformed dimensions and facts, plus the plan inputs (drivers and
   opening balances at Dec FY2026) that the Snowpark forecast reads.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

CREATE OR REPLACE TABLE CORE.DIM_ACCOUNT (
  account_id VARCHAR(10) PRIMARY KEY, account_name VARCHAR, pnl_line VARCHAR, account_type VARCHAR, sort_order INT)
  COMMENT = 'Chart of accounts (synthetic)';
INSERT INTO CORE.DIM_ACCOUNT VALUES
 ('4000','Subscription revenue','Subscription revenue','REVENUE',10),
 ('4010','Overage revenue','Overage revenue','REVENUE',20),
 ('4100','Hardware revenue','Hardware revenue','REVENUE',30),
 ('4200','Implementation services revenue','Services revenue','REVENUE',40),
 ('5000','Cloud compute','Software COGS','COGS',50),
 ('5100','Hardware product cost (FOB, freight, fees)','Hardware COGS','COGS',60),
 ('5110','Tariffs and duties','Hardware COGS','COGS',61),
 ('5120','Warranty reserve','Hardware COGS','COGS',62),
 ('5200','Services delivery','Services COGS','COGS',70),
 ('6000','Salaries and benefits','People cost','OPEX',80),
 ('6100','Software and tools','Other opex','OPEX',90),
 ('6200','Marketing programs','Other opex','OPEX',91),
 ('6300','Travel and entertainment','Other opex','OPEX',92),
 ('6400','Rent and facilities','Other opex','OPEX',93),
 ('6500','Professional fees','Other opex','OPEX',94),
 ('6600','Sales commissions','Other opex','OPEX',95);

CREATE OR REPLACE TABLE CORE.DIM_DEPARTMENT (dept_id VARCHAR(30) PRIMARY KEY, dept_name VARCHAR, budget_owner_role VARCHAR);
INSERT INTO CORE.DIM_DEPARTMENT VALUES
 ('CORP','Company-level (revenue and COGS)','CFO'),
 ('SALES','Sales','VP Sales'), ('MARKETING','Marketing','VP Marketing'),
 ('RND','Research and development','VP Engineering'), ('CUSTOMER_SUCCESS','Customer success','VP Customer Success'),
 ('OPERATIONS','Hardware operations and supply chain','COO'), ('GA','General and administrative','CFO');

-- Facts. FCT_GL_ACTUALS is appended monthly by the stream + task in 04.
CREATE OR REPLACE TABLE CORE.FCT_GL_ACTUALS (
  period DATE, account_id VARCHAR(10), dept_id VARCHAR(30), amount_usd NUMBER(18,2), loaded_at TIMESTAMP_LTZ,
  CONSTRAINT pk_gl PRIMARY KEY (period, account_id, dept_id));
INSERT INTO CORE.FCT_GL_ACTUALS SELECT period, account_id, dept_id, amount_usd, _loaded_at FROM RAW.GL_ACTUALS;

CREATE OR REPLACE TABLE CORE.FCT_BUDGET AS SELECT period, account_id, dept_id, amount_usd FROM RAW.BUDGET_FY2026;
CREATE OR REPLACE TABLE CORE.FCT_SUBSCRIPTIONS AS SELECT * FROM RAW.SUBSCRIPTIONS_MONTHLY;
CREATE OR REPLACE TABLE CORE.FCT_USAGE_WEEKLY AS SELECT * FROM RAW.USAGE_WEEKLY;
CREATE OR REPLACE TABLE CORE.FCT_HARDWARE_UNITS AS SELECT * FROM RAW.HARDWARE_UNITS_MONTHLY;
CREATE OR REPLACE TABLE CORE.FCT_DAILY_SPEND AS SELECT * FROM RAW.DAILY_SPEND;

-- ARR bridge by segment and month (subscription system of record)
CREATE OR REPLACE VIEW CORE.V_ARR_MONTHLY AS
SELECT month, segment, COUNT(DISTINCT customer_id) AS logos, SUM(mrr_usd) * 12 AS arr_usd
FROM CORE.FCT_SUBSCRIPTIONS GROUP BY month, segment;

-- Plan inputs -------------------------------------------------------------
CREATE OR REPLACE TABLE PLAN.DRIVERS (
  driver_name VARCHAR PRIMARY KEY, driver_value FLOAT, updated_by VARCHAR, updated_at TIMESTAMP_LTZ)
  COMMENT = 'Driver table read by PLAN.FORECAST_SCENARIO. Snapshot before changing (see 07).';
INSERT INTO PLAN.DRIVERS SELECT driver_name, driver_value, CURRENT_USER(), CURRENT_TIMESTAMP() FROM RAW.DRIVERS;

-- Opening balances at Dec FY2026 (key/value), computed from actuals
CREATE OR REPLACE TABLE PLAN.OPENING_BALANCES (item VARCHAR PRIMARY KEY, amount FLOAT);
INSERT INTO PLAN.OPENING_BALANCES
SELECT 'arr_' || LOWER(segment), SUM(mrr_usd) * 12 FROM CORE.FCT_SUBSCRIPTIONS WHERE month = '2026-12-01' GROUP BY segment
UNION ALL
SELECT 'logos_' || LOWER(segment), COUNT(*) FROM CORE.FCT_SUBSCRIPTIONS WHERE month = '2026-12-01' GROUP BY segment
UNION ALL
SELECT 'hc_' || LOWER(dept_id), COUNT(*) FROM RAW.EMPLOYEES GROUP BY dept_id
UNION ALL
SELECT item, amount_usd FROM RAW.OPENING_BALANCES;

SELECT * FROM PLAN.OPENING_BALANCES ORDER BY item;   -- arr_ent + arr_mid + arr_smb = 22,702,500.84 ; hc_* sums to 100

-- Viewer grants on CORE (tables are listed explicitly; the roster table is never granted)
GRANT SELECT ON TABLE CORE.DIM_ACCOUNT        TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.DIM_DEPARTMENT     TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_GL_ACTUALS     TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_BUDGET         TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_SUBSCRIPTIONS  TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_USAGE_WEEKLY   TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_HARDWARE_UNITS TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE CORE.FCT_DAILY_SPEND    TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.DRIVERS            TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.OPENING_BALANCES   TO ROLE FPA_VIEWER;
