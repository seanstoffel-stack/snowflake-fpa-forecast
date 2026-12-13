/* =====================================================================
   05_governance.sql  --  run as FPA_ADMIN   (Enterprise edition features)
   Use case: payroll detail is restricted, department totals are open.
     * MASKING POLICY   : salary/bonus visible to FPA_ADMIN; regional budget
                          owners see a 10K band; everyone else sees NULL.
     * ROW ACCESS POLICY: budget owners see only their region's employees
                          (mapping table); admin, app and viewer see all rows.
     * SECURE VIEW      : the only way non-admins read the roster.
   Department-level people cost stays visible in the GL (account 6000).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.CORE;

CREATE OR REPLACE TABLE CORE.EMPLOYEES AS SELECT employee_id, job_title, dept_id, region, hire_date, base_salary_usd, bonus_target_pct FROM RAW.EMPLOYEES;   -- not granted to anyone

CREATE OR REPLACE TABLE CORE.REGION_ACCESS (role_name VARCHAR, region VARCHAR)
  COMMENT = 'Row access mapping: which role may see which region';
INSERT INTO CORE.REGION_ACCESS VALUES ('FPA_EMEA_OWNER', 'EMEA');

CREATE OR REPLACE MASKING POLICY CORE.MP_COMPENSATION AS (val NUMBER) RETURNS NUMBER ->
  CASE
    WHEN IS_ROLE_IN_SESSION('FPA_ADMIN')      THEN val
    WHEN IS_ROLE_IN_SESSION('FPA_EMEA_OWNER') THEN ROUND(val, -4)   -- band to nearest 10,000
    ELSE NULL
  END
  COMMENT = 'Individual compensation: full for admin, banded for budget owners, hidden otherwise';

CREATE OR REPLACE MASKING POLICY CORE.MP_PCT AS (val NUMBER(5,2)) RETURNS NUMBER(5,2) ->
  CASE WHEN IS_ROLE_IN_SESSION('FPA_ADMIN') THEN val ELSE NULL END;

CREATE OR REPLACE ROW ACCESS POLICY CORE.RAP_REGION AS (region_col VARCHAR) RETURNS BOOLEAN ->
  IS_ROLE_IN_SESSION('FPA_ADMIN')
  OR (IS_ROLE_IN_SESSION('FPA_VIEWER') AND NOT IS_ROLE_IN_SESSION('FPA_EMEA_OWNER'))
  OR EXISTS (SELECT 1 FROM CORE.REGION_ACCESS m
             WHERE m.region = region_col AND IS_ROLE_IN_SESSION(m.role_name))
  COMMENT = 'Regional budget owners see their region only';

ALTER TABLE CORE.EMPLOYEES MODIFY COLUMN base_salary_usd SET MASKING POLICY CORE.MP_COMPENSATION;
ALTER TABLE CORE.EMPLOYEES MODIFY COLUMN bonus_target_pct SET MASKING POLICY CORE.MP_PCT;
ALTER TABLE CORE.EMPLOYEES ADD ROW ACCESS POLICY CORE.RAP_REGION ON (region);

CREATE OR REPLACE SECURE VIEW CORE.V_ROSTER
  COMMENT = 'Governed roster: policies on CORE.EMPLOYEES apply to whoever queries this view'
AS SELECT employee_id, job_title, dept_id, region, hire_date, base_salary_usd, bonus_target_pct FROM CORE.EMPLOYEES;

CREATE OR REPLACE SECURE VIEW CORE.V_HEADCOUNT_BY_DEPT AS
SELECT dept_id, region, COUNT(*) AS headcount FROM CORE.EMPLOYEES GROUP BY dept_id, region;

GRANT SELECT ON VIEW CORE.V_ROSTER            TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW CORE.V_ROSTER            TO ROLE FPA_EMEA_OWNER;
GRANT SELECT ON VIEW CORE.V_HEADCOUNT_BY_DEPT TO ROLE FPA_VIEWER;

-- -------- prove it (switch roles; the current user was granted FPA_ADMIN which inherits the others)
-- Note: USE ROLE FPA_VIEWER drops FPA_ADMIN from the session (USE SECONDARY ROLES NONE first if needed).
USE SECONDARY ROLES NONE;
USE ROLE FPA_ADMIN;
SELECT COUNT(*) AS n, SUM(base_salary_usd) AS total_salary FROM CORE.V_ROSTER;   -- 100 rows, salary visible
USE ROLE FPA_VIEWER;
SELECT COUNT(*) AS n, SUM(base_salary_usd) AS total_salary FROM CORE.V_ROSTER;   -- 100 rows, salary NULL
USE ROLE FPA_EMEA_OWNER;
SELECT region, COUNT(*) AS n, MIN(base_salary_usd) AS min_band FROM CORE.V_ROSTER GROUP BY region;  -- EMEA only, banded
USE ROLE FPA_VIEWER;
-- Viewer cannot change data (expected: "Insufficient privileges"):
-- UPDATE FPA_LAB.PLAN.DRIVERS SET driver_value = 0 WHERE driver_name = 'price_change';
USE ROLE FPA_ADMIN;
