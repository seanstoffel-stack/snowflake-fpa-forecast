/* =====================================================================
   09c_headcount.sql  --  run as FPA_ADMIN (after 05 governance and 09b)
   Workforce planning for Snowflake Jr. (synthetic): roster, open reqs, hiring plan, attrition assumptions.
     * CORE.HC_ROSTER carries individual compensation, so it gets the same masking and row access
       policies as CORE.EMPLOYEES (05). FPA_VIEWER / FPA_APP see names, titles and levels; pay is NULL.
     * PLAN.HC_MONTHLY is pre-aggregated by FPA_ADMIN (department x month), so the read-only app can plan
       with totals without ever reading an individual salary.
     * People cost uses the GL's formula, so it ties to GL accounts 6000 / 5100 / 5200 by department:
         base x (1 + bonus target) x (1 + benefits load) / 12 / 1.035^(calendar year - 2026)
       PLAN.V_HC_GL_RECON shows the tie-out by month and department (the GL carries +/-2% monthly noise).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

-- ---------- load ----------
COPY FILES INTO @FPA_LAB.RAW.LANDING/headcount/
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/headcount/;
-- Option B: upload data/headcount/*.csv to @FPA_LAB.RAW.LANDING/headcount/ in Snowsight.

CREATE OR REPLACE TABLE RAW.HC_ROSTER (employee_id VARCHAR(8), employee_name VARCHAR, dept_id VARCHAR(30), job_title VARCHAR,
  job_level VARCHAR(4), location VARCHAR, region VARCHAR(5), start_date DATE, base_salary_usd NUMBER(12,2),
  bonus_target_pct NUMBER(5,2), benefits_load_pct NUMBER(5,2), sbc_grant_usd NUMBER(14,2), sbc_vest_years INT, status VARCHAR(12));
CREATE OR REPLACE TABLE RAW.HC_OPEN_REQS (req_id VARCHAR(8), dept_id VARCHAR(30), job_title VARCHAR, job_level VARCHAR(4),
  location VARCHAR, region VARCHAR(5), req_type VARCHAR(10), status VARCHAR(20), planned_start_month DATE,
  base_salary_usd NUMBER(12,2), bonus_target_pct NUMBER(5,2), benefits_load_pct NUMBER(5,2), sbc_grant_usd NUMBER(14,2),
  hiring_manager VARCHAR);
CREATE OR REPLACE TABLE RAW.HC_HIRING_PLAN (period DATE, dept_id VARCHAR(30), planned_hires INT);
CREATE OR REPLACE TABLE RAW.HC_ATTRITION_ASSUMPTIONS (dept_id VARCHAR(30), annual_attrition_pct NUMBER(5,3));

COPY INTO RAW.HC_ROSTER                FROM @FPA_LAB.RAW.LANDING/headcount/ FILES = ('hc_roster.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.HC_OPEN_REQS             FROM @FPA_LAB.RAW.LANDING/headcount/ FILES = ('hc_open_reqs.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.HC_HIRING_PLAN           FROM @FPA_LAB.RAW.LANDING/headcount/ FILES = ('hc_hiring_plan.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO RAW.HC_ATTRITION_ASSUMPTIONS FROM @FPA_LAB.RAW.LANDING/headcount/ FILES = ('hc_attrition_assumptions.csv') ON_ERROR = ABORT_STATEMENT;

-- ---------- governed roster ----------
CREATE OR REPLACE TABLE CORE.HC_ROSTER AS SELECT employee_id, employee_name, dept_id, job_title, job_level, location, region, start_date, base_salary_usd, bonus_target_pct, benefits_load_pct, sbc_grant_usd, sbc_vest_years, status FROM RAW.HC_ROSTER;            -- not granted directly
ALTER TABLE CORE.HC_ROSTER MODIFY COLUMN base_salary_usd SET MASKING POLICY CORE.MP_COMPENSATION;
ALTER TABLE CORE.HC_ROSTER MODIFY COLUMN sbc_grant_usd   SET MASKING POLICY CORE.MP_COMPENSATION;
ALTER TABLE CORE.HC_ROSTER MODIFY COLUMN bonus_target_pct SET MASKING POLICY CORE.MP_PCT;
ALTER TABLE CORE.HC_ROSTER ADD ROW ACCESS POLICY CORE.RAP_REGION ON (region);

CREATE OR REPLACE SECURE VIEW CORE.V_HC_ROSTER
  COMMENT = 'Roster for planning screens; masking and row access policies on CORE.HC_ROSTER apply'
AS SELECT employee_id, employee_name, dept_id, job_title, job_level, location, region, start_date,
          base_salary_usd, bonus_target_pct, benefits_load_pct, sbc_grant_usd, sbc_vest_years, status
   FROM CORE.HC_ROSTER;

-- ---------- plan inputs (planned comp bands are not personal data) ----------
CREATE OR REPLACE TABLE PLAN.HC_OPEN_REQS AS SELECT req_id, dept_id, job_title, job_level, location, region, req_type, status, planned_start_month, base_salary_usd, bonus_target_pct, benefits_load_pct, sbc_grant_usd, hiring_manager FROM RAW.HC_OPEN_REQS;
CREATE OR REPLACE TABLE PLAN.HC_HIRING_PLAN AS SELECT period, dept_id, planned_hires FROM RAW.HC_HIRING_PLAN;
CREATE OR REPLACE TABLE PLAN.HC_ATTRITION_ASSUMPTIONS AS SELECT dept_id, annual_attrition_pct FROM RAW.HC_ATTRITION_ASSUMPTIONS;

-- ---------- monthly headcount and people cost (aggregated by FPA_ADMIN, so pay is unmasked in totals only) ----------
CREATE OR REPLACE TABLE PLAN.HC_MONTHLY
  COMMENT = 'Department x month: ending headcount, hires, people cost (salary + bonus + benefits), SBC run-rate. ACTUAL Feb 2023 - Jan 2027; WORKING_FORECAST Feb 2027 - Jan 2028 = roster + open reqs'
AS
WITH months AS (
  SELECT DATEADD(month, SEQ4(), '2023-02-01'::DATE) AS period FROM TABLE(GENERATOR(ROWCOUNT => 60))
), people AS (
  SELECT 'EMP' AS src, dept_id, start_date, base_salary_usd, bonus_target_pct, benefits_load_pct, sbc_grant_usd, sbc_vest_years
  FROM CORE.HC_ROSTER
  UNION ALL
  SELECT 'REQ', dept_id, planned_start_month, base_salary_usd, bonus_target_pct, benefits_load_pct, sbc_grant_usd, 4
  FROM PLAN.HC_OPEN_REQS
)
SELECT IFF(m.period <= '2027-01-01', 'ACTUAL', 'WORKING_FORECAST') AS version, m.period,
       YEAR(DATEADD(month, 11, m.period)) AS fiscal_year, QUARTER(DATEADD(month, 11, m.period)) AS fiscal_quarter, p.dept_id,
       COUNT_IF(p.start_date <= LAST_DAY(m.period))                                              AS ending_headcount,
       COUNT_IF(p.start_date BETWEEN m.period AND LAST_DAY(m.period))                            AS hires,
       COUNT_IF(p.src = 'REQ' AND p.start_date <= LAST_DAY(m.period))                            AS reqs_filled,
       SUM(IFF(p.start_date <= LAST_DAY(m.period),
               p.base_salary_usd * (1 + p.bonus_target_pct) * (1 + p.benefits_load_pct) / 12 / POWER(1.035, 2026 - YEAR(m.period)), 0))::FLOAT
                                                                                                 AS people_cost_usd,
       SUM(IFF(p.start_date <= LAST_DAY(m.period), p.sbc_grant_usd / p.sbc_vest_years / 12, 0))::FLOAT AS sbc_run_rate_usd
FROM months m CROSS JOIN people p
WHERE m.period <= '2028-01-01' AND (p.src = 'EMP' OR m.period > '2027-01-01')
GROUP BY ALL;

CREATE OR REPLACE VIEW PLAN.V_HC_MONTHLY_HEADCOUNT AS
SELECT version, period, fiscal_year, fiscal_quarter, dept_id, ending_headcount, hires FROM PLAN.HC_MONTHLY;

CREATE OR REPLACE VIEW PLAN.V_HC_PEOPLE_COST AS
SELECT h.version, h.period, h.fiscal_year, h.dept_id, d.dept_name, h.ending_headcount, h.people_cost_usd, h.sbc_run_rate_usd,
       IFF(h.dept_id = 'SUPPORT', '5100', IFF(h.dept_id = 'PROSERV', '5200', '6000')) AS gl_account_id,
       h.people_cost_usd * 12 / NULLIF(h.ending_headcount, 0) AS annualized_cost_per_head
FROM PLAN.HC_MONTHLY h LEFT JOIN CORE.DIM_DEPARTMENT d ON d.dept_id = h.dept_id;

CREATE OR REPLACE VIEW PLAN.V_HC_HIRES_VS_PLAN AS
SELECT COALESCE(a.period, p.period) AS period, COALESCE(a.dept_id, p.dept_id) AS dept_id,
       YEAR(DATEADD(month, 11, COALESCE(a.period, p.period))) AS fiscal_year,
       COALESCE(a.hires, 0) AS actual_hires, COALESCE(p.planned_hires, 0) AS planned_hires,
       COALESCE(a.hires, 0) - COALESCE(p.planned_hires, 0) AS variance_hires
FROM (SELECT period, dept_id, hires FROM PLAN.HC_MONTHLY WHERE version = 'ACTUAL') a
FULL OUTER JOIN PLAN.HC_HIRING_PLAN p ON p.period = a.period AND p.dept_id = a.dept_id
WHERE COALESCE(a.period, p.period) >= '2026-02-01';

-- Attrition: the synthetic roster holds current employees only (no historical terminations), so actual attrition is 0
-- by construction; the plan uses department attrition assumptions (backfilled, so headcount-neutral).
CREATE OR REPLACE VIEW PLAN.V_HC_ATTRITION AS
SELECT h.fiscal_year, h.dept_id, a.annual_attrition_pct,
       AVG(h.ending_headcount)                                  AS avg_headcount,
       ROUND(AVG(h.ending_headcount) * a.annual_attrition_pct, 1) AS expected_departures,
       0                                                         AS actual_departures
FROM PLAN.HC_MONTHLY h JOIN PLAN.HC_ATTRITION_ASSUMPTIONS a ON a.dept_id = h.dept_id
GROUP BY h.fiscal_year, h.dept_id, a.annual_attrition_pct;

-- Tie-out: roster people cost vs GL people-cost accounts (6000 by S&M/R&D/G&A department, 5100 Support, 5200 PS)
CREATE OR REPLACE VIEW PLAN.V_HC_GL_RECON AS
SELECT h.period, h.fiscal_year, h.dept_id, h.people_cost_usd AS roster_people_cost_usd, g.gl_people_cost_usd,
       g.gl_people_cost_usd - h.people_cost_usd AS difference_usd,
       (g.gl_people_cost_usd - h.people_cost_usd) / NULLIF(h.people_cost_usd, 0) AS difference_pct
FROM PLAN.HC_MONTHLY h
JOIN (SELECT period, dept_id, SUM(amount_usd)::FLOAT AS gl_people_cost_usd FROM CORE.FCT_GL_ACTUALS
      WHERE account_id IN ('6000', '5100', '5200') GROUP BY period, dept_id) g
  ON g.period = h.period AND g.dept_id = h.dept_id
WHERE h.version = 'ACTUAL';

-- ---------- grants (FPA_APP inherits FPA_VIEWER) ----------
GRANT SELECT ON VIEW  CORE.V_HC_ROSTER                TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.HC_OPEN_REQS               TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.HC_HIRING_PLAN             TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.HC_ATTRITION_ASSUMPTIONS   TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.HC_MONTHLY                 TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  PLAN.V_HC_MONTHLY_HEADCOUNT     TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  PLAN.V_HC_PEOPLE_COST           TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  PLAN.V_HC_HIRES_VS_PLAN         TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  PLAN.V_HC_ATTRITION             TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  PLAN.V_HC_GL_RECON              TO ROLE FPA_VIEWER;

-- ---------- quick look ----------
SELECT fiscal_year, SUM(IFF(MONTH(period) = 1, ending_headcount, 0)) AS ending_hc, SUM(hires) AS hires,
       ROUND(SUM(people_cost_usd), 2) AS people_cost
FROM PLAN.HC_MONTHLY GROUP BY fiscal_year ORDER BY fiscal_year;   -- FY2027: 100 ending; FY2028: 125 ending
SELECT fiscal_year, ROUND(SUM(roster_people_cost_usd), 2) AS roster, ROUND(SUM(gl_people_cost_usd), 2) AS gl,
       ROUND(SUM(difference_usd) / SUM(roster_people_cost_usd), 4) AS diff_pct
FROM PLAN.V_HC_GL_RECON GROUP BY fiscal_year ORDER BY fiscal_year;
