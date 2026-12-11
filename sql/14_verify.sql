/* =====================================================================
   14_verify.sql  --  run as FPA_ADMIN after 00-13. Every row should say PASS.
   Expected values come from scripts/verify_local.py (same model code).
   ML / AI outputs are probabilistic and are checked loosely or by eye.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

WITH base AS (
  SELECT fiscal_year, SUM(product_rev) prod, SUM(total_rev) rev,
         (SUM(product_rev) - SUM(product_cogs)) / SUM(product_rev) pgm,
         SUM(nongaap_op_income) / SUM(total_rev) ngm, SUM(free_cash_flow) fcf,
         MAX_BY(rpo, period) rpo, MAX_BY(crpo, period) crpo, MAX(nrr) nrr,
         MAX(customers_1m) c1m, MAX_BY(ending_cash, period) cash
  FROM PLAN.FORECAST_BASE GROUP BY fiscal_year
), checks AS (
  SELECT 'GL rows incl. December'        AS check_name, (SELECT COUNT(*) FROM CORE.FCT_GL_ACTUALS)::FLOAT AS actual, 2064::FLOAT AS expected, 0::FLOAT AS tol
  UNION ALL SELECT 'Periods loaded',      (SELECT COUNT(DISTINCT period) FROM CORE.FCT_GL_ACTUALS), 48, 0
  UNION ALL SELECT 'Employees',           (SELECT COUNT(*) FROM CORE.EMPLOYEES), 100, 0
  UNION ALL SELECT 'Consumption rows',    (SELECT COUNT(*) FROM CORE.FCT_CONSUMPTION), 10277, 0
  UNION ALL SELECT 'Active customers Dec 2026', (SELECT COUNT(*) FROM PLAN.OPENING_CUSTOMERS), 319, 0
  UNION ALL SELECT 'Deferred revenue Dec 2026', (SELECT deferred_revenue_usd FROM CORE.V_RPO_SNAPSHOT), 5214344.21, 1
  UNION ALL SELECT 'RPO Dec 2026',        (SELECT rpo_usd FROM CORE.V_RPO_SNAPSHOT), 37715139.22, 1
  UNION ALL SELECT 'cRPO Dec 2026',       (SELECT crpo_usd FROM CORE.V_RPO_SNAPSHOT), 18407037.99, 1
  UNION ALL SELECT 'FY2025 actual revenue', (SELECT SUM(actual_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2025 AND account_type = 'REVENUE'), 35748685.51, 1
  UNION ALL SELECT 'FY2026 actual revenue', (SELECT SUM(actual_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2026 AND account_type = 'REVENUE'), 48345103.53, 1
  UNION ALL SELECT 'FY2026 product revenue variance vs budget',
        (SELECT SUM(actual_usd) - SUM(budget_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2026 AND pnl_line = 'Product revenue'), -1244815.98, 1
  UNION ALL SELECT 'FY2027 product revenue (base)', (SELECT prod FROM base WHERE fiscal_year = 2027), 57107685.52, 5
  UNION ALL SELECT 'FY2027 total revenue (base)',   (SELECT rev FROM base WHERE fiscal_year = 2027), 59391992.94, 5
  UNION ALL SELECT 'FY2027 product gross margin',   (SELECT pgm FROM base WHERE fiscal_year = 2027), 0.7066, 0.0001
  UNION ALL SELECT 'FY2027 non-GAAP op margin',     (SELECT ngm FROM base WHERE fiscal_year = 2027), 0.2075, 0.0001
  UNION ALL SELECT 'FY2027 NRR (base)',             (SELECT nrr FROM base WHERE fiscal_year = 2027), 1.2212, 0.0001
  UNION ALL SELECT 'FY2027 RPO (base)',             (SELECT rpo FROM base WHERE fiscal_year = 2027), 75625610.47, 5
  UNION ALL SELECT 'FY2027 FCF (base)',             (SELECT fcf FROM base WHERE fiscal_year = 2027), 17731790.68, 5
  UNION ALL SELECT 'FY2029 ending cash (base)',     (SELECT cash FROM base WHERE fiscal_year = 2029), 100207605.11, 5
  UNION ALL SELECT 'Price per credit UDF',  PLAN.PRICE_PER_CREDIT('ENTERPRISE', 'EU', 0.15), 3.315, 0.0001
  UNION ALL SELECT 'ML forecast rows (3 tiers x 12)', (SELECT COUNT(*) FROM ML.PRODUCT_REVENUE_FORECAST), 36, 0
  UNION ALL SELECT 'Seeded hosting spikes flagged (of 3)', (SELECT COUNT(*) FROM ML.HOSTING_ANOMALIES WHERE is_anomaly AND (
        (cloud = 'AWS' AND spend_date = '2026-08-14') OR (cloud = 'AZURE' AND spend_date = '2026-10-02')
        OR (cloud = 'GCP' AND spend_date = '2026-11-20'))), 3, 0
)
SELECT check_name, ROUND(actual, 4) AS actual, expected,
       CASE WHEN expected IS NULL THEN 'INFO' WHEN ABS(actual - expected) <= tol THEN 'PASS' ELSE 'FAIL' END AS result
FROM checks;

-- Scenario checks via the agent tool procedure (expected FY2027 product revenue 50,104,677 with 15% optimization;
-- FY2027 product gross margin 0.6832 with hosting cost +10%)
CALL PLAN.SCENARIO_SUMMARY(0.15, 0, 0, 0, 1, 0);
CALL PLAN.SCENARIO_SUMMARY(0, 0, 0, 0.10, 1, 0);
