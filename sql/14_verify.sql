/* =====================================================================
   14_verify.sql  --  run as FPA_ADMIN after 00-13. Every row should say PASS.
   Expected values come from scripts/verify_local.py (same model code).
   ML / AI outputs are probabilistic and are checked loosely or by eye.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

WITH base AS (
  SELECT fiscal_year, SUM(total_rev) rev, SUM(ebitda) ebitda, SUM(tariff_cost) tariff,
         MAX_BY(end_arr, period) arr, MAX_BY(ending_cash, period) cash
  FROM PLAN.FORECAST_BASE GROUP BY fiscal_year
), checks AS (
  SELECT 'GL rows incl. December'        AS check_name, (SELECT COUNT(*) FROM CORE.FCT_GL_ACTUALS)::FLOAT AS actual, 1728::FLOAT AS expected, 0::FLOAT AS tol
  UNION ALL SELECT 'Periods loaded',      (SELECT COUNT(DISTINCT period) FROM CORE.FCT_GL_ACTUALS), 48, 0
  UNION ALL SELECT 'Employees',           (SELECT COUNT(*) FROM CORE.EMPLOYEES), 100, 0
  UNION ALL SELECT 'Opening ARR Dec 2026', (SELECT SUM(amount) FROM PLAN.OPENING_BALANCES WHERE item LIKE 'arr_%'), 22702500.84, 1
  UNION ALL SELECT 'FY2025 actual revenue', (SELECT SUM(actual_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2025 AND account_type = 'REVENUE'), 23917793.85, 1
  UNION ALL SELECT 'FY2026 actual revenue', (SELECT SUM(actual_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2026 AND account_type = 'REVENUE'), 29283202.00, 1
  UNION ALL SELECT 'FY2026 tariff variance vs budget', (SELECT SUM(amount_usd) FROM CORE.FCT_GL_ACTUALS WHERE account_id = '5110' AND YEAR(period) = 2026)
                                                   - (SELECT SUM(amount_usd) FROM CORE.FCT_BUDGET WHERE account_id = '5110' AND YEAR(period) = 2026), 128022.94, 1
  UNION ALL SELECT 'FY2027 revenue (base)', (SELECT rev FROM base WHERE fiscal_year = 2027), 32432425.41, 5
  UNION ALL SELECT 'FY2027 EBITDA (base)',  (SELECT ebitda FROM base WHERE fiscal_year = 2027), -2269954.01, 5
  UNION ALL SELECT 'FY2027 tariff cost (base)', (SELECT tariff FROM base WHERE fiscal_year = 2027), 858214.56, 5
  UNION ALL SELECT 'FY2027 ending ARR (base)', (SELECT arr FROM base WHERE fiscal_year = 2027), 26279907.63, 5
  UNION ALL SELECT 'FY2029 ending cash (base)', (SELECT cash FROM base WHERE fiscal_year = 2029), 10909375.12, 5
  UNION ALL SELECT 'Landed cost UDF', PLAN.LANDED_COST(10000, 180, 0.35, 45), 13788, 0.01
  UNION ALL SELECT 'ML forecast rows (3 segments x 12)', (SELECT COUNT(*) FROM ML.SUB_REVENUE_FORECAST), 36, 0
  UNION ALL SELECT 'Seeded spend spikes flagged (of 3)', (SELECT COUNT(*) FROM ML.SPEND_ANOMALIES WHERE is_anomaly AND (
        (category = 'CLOUD_COMPUTE' AND spend_date = '2026-08-14') OR (category = 'SAAS_TOOLS' AND spend_date = '2026-10-02')
        OR (category = 'CONTRACTORS' AND spend_date = '2026-11-20'))), 3, 0
)
SELECT check_name, ROUND(actual, 2) AS actual, expected,
       CASE WHEN expected IS NULL THEN 'INFO' WHEN ABS(actual - expected) <= tol THEN 'PASS' ELSE 'FAIL' END AS result
FROM checks;

-- Scenario checks via the agent tool procedure (expected FY2027 EBITDA -2,637,760 at 50% tariff; -1,705,190 on lane B)
CALL PLAN.SCENARIO_SUMMARY(0.50, 0, 0, 0.08, 0);
CALL PLAN.SCENARIO_SUMMARY(0.35, 0, 0, 0.08, 1);
