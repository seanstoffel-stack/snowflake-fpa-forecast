/* =====================================================================
   14_verify.sql  --  run as FPA_ADMIN after 00-13 (including 09b and 09c). Every row should say PASS.
   Expected values come from scripts/verify_local.py (same model code).
   ML / AI outputs are probabilistic and are checked loosely or by eye.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

-- The checks below read CORE.DT_PNL_MONTHLY; refresh it so the January 2027 close is included.
ALTER DYNAMIC TABLE CORE.DT_PNL_MONTHLY REFRESH;

WITH base AS (
  SELECT fiscal_year, SUM(product_rev) prod, SUM(total_rev) rev,
         (SUM(product_rev) - SUM(product_cogs)) / SUM(product_rev) pgm,
         (SUM(product_rev) - SUM(gaap_product_cogs)) / SUM(product_rev) gaap_pgm,
         SUM(nongaap_op_income) / SUM(total_rev) ngm, SUM(gaap_op_income) / SUM(total_rev) gaap_om,
         SUM(sbc) / SUM(total_rev) sbc_pct, SUM(free_cash_flow) fcf, SUM(adjusted_fcf) adj_fcf,
         MAX_BY(rpo, period) rpo, MAX_BY(crpo, period) crpo, MAX(nrr) nrr,
         MAX(customers_1m) c1m, MAX_BY(ending_cash, period) cash
  FROM PLAN.FORECAST_BASE GROUP BY fiscal_year
), act AS (
  SELECT fiscal_year, basis, product_gross_margin pgm, operating_margin om, operating_income oi
  FROM PLAN.V_PNL_MARGINS WHERE version = 'ACTUAL'
), q3 AS (
  SELECT adj_type, SUM(amount_usd) amt FROM PLAN.V_RECON
  WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND fiscal_quarter = 3 AND measure = 'OPERATING_INCOME' GROUP BY adj_type
), checks AS (
  SELECT 'GL rows incl. January 2027'    AS check_name, (SELECT COUNT(*) FROM CORE.FCT_GL_ACTUALS)::FLOAT AS actual, 2261::FLOAT AS expected, 0::FLOAT AS tol
  UNION ALL SELECT 'Periods loaded',      (SELECT COUNT(DISTINCT period) FROM CORE.FCT_GL_ACTUALS), 48, 0
  UNION ALL SELECT 'Employees',           (SELECT COUNT(*) FROM CORE.EMPLOYEES), 100, 0
  UNION ALL SELECT 'Consumption rows',    (SELECT COUNT(*) FROM CORE.FCT_CONSUMPTION), 10277, 0
  UNION ALL SELECT 'Active customers Jan 2027', (SELECT COUNT(*) FROM PLAN.OPENING_CUSTOMERS), 319, 0
  UNION ALL SELECT 'Deferred revenue Jan 2027', (SELECT deferred_revenue_usd FROM CORE.V_RPO_SNAPSHOT), 5202900.48, 1
  UNION ALL SELECT 'RPO Jan 2027',        (SELECT rpo_usd FROM CORE.V_RPO_SNAPSHOT), 37699489.55, 1
  UNION ALL SELECT 'cRPO Jan 2027',       (SELECT crpo_usd FROM CORE.V_RPO_SNAPSHOT), 19368322.10, 1
  UNION ALL SELECT 'FY2026 actual revenue', (SELECT SUM(actual_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2026 AND account_type = 'REVENUE'), 35670881.14, 1
  UNION ALL SELECT 'FY2027 actual revenue', (SELECT SUM(actual_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2027 AND account_type = 'REVENUE'), 48329344.52, 1
  UNION ALL SELECT 'FY2027 product revenue variance vs budget',
        (SELECT SUM(actual_usd) - SUM(budget_usd) FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2027 AND pnl_line = 'Product revenue'), -1243415.65, 1
  UNION ALL SELECT 'AI.VARIANCE_FY2027 product revenue variance (materialized in 09)',
        (SELECT variance_usd FROM AI.VARIANCE_FY2027 WHERE pnl_line = 'Product revenue'), -1243415.65, 1
  UNION ALL SELECT 'FY2027 GAAP product GM (actual)',      (SELECT pgm FROM act WHERE fiscal_year = 2027 AND basis = 'GAAP'), 0.6900, 0.0001
  UNION ALL SELECT 'FY2027 non-GAAP product GM (actual)',  (SELECT pgm FROM act WHERE fiscal_year = 2027 AND basis = 'NON_GAAP'), 0.7246, 0.0001
  UNION ALL SELECT 'FY2027 GAAP operating margin (actual)',     (SELECT om FROM act WHERE fiscal_year = 2027 AND basis = 'GAAP'), -0.1569, 0.0001
  UNION ALL SELECT 'FY2027 non-GAAP operating margin (actual)', (SELECT om FROM act WHERE fiscal_year = 2027 AND basis = 'NON_GAAP'), 0.1571, 0.0001
  UNION ALL SELECT 'Q3 FY2027 GAAP operating loss',          (SELECT SUM(amount_usd) FROM PLAN.V_RECON WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND fiscal_quarter = 3 AND measure = 'OPERATING_INCOME' AND step_order = 1), -1882120.56, 1
  UNION ALL SELECT 'Q3 FY2027 SBC-related add-back',         (SELECT amt FROM q3 WHERE adj_type = 'SBC_RELATED'), 3622921.03, 1
  UNION ALL SELECT 'Q3 FY2027 amortization add-back',        (SELECT amt FROM q3 WHERE adj_type = 'AMORT_INTANGIBLES'), 290160, 1
  UNION ALL SELECT 'Q3 FY2027 acquisition-related add-back', (SELECT amt FROM q3 WHERE adj_type = 'ACQ_RELATED'), 20801.52, 1
  UNION ALL SELECT 'Q3 FY2027 non-GAAP operating income',    (SELECT SUM(amount_usd) FROM PLAN.V_RECON WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND fiscal_quarter = 3 AND measure = 'OPERATING_INCOME' AND step_order = 9), 2051761.99, 1
  UNION ALL SELECT 'Bridge ties to fact (FY2027 non-GAAP operating income)',
        (SELECT SUM(amount_usd) FROM PLAN.V_RECON WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND measure = 'OPERATING_INCOME' AND step_order = 9)
        - (SELECT oi FROM act WHERE fiscal_year = 2027 AND basis = 'NON_GAAP'), 0, 1
  UNION ALL SELECT 'FY2028 product revenue (base)', (SELECT prod FROM base WHERE fiscal_year = 2028), 60691716.15, 5
  UNION ALL SELECT 'FY2028 total revenue (base)',   (SELECT rev FROM base WHERE fiscal_year = 2028), 63119384.80, 5
  UNION ALL SELECT 'FY2028 non-GAAP product GM',    (SELECT pgm FROM base WHERE fiscal_year = 2028), 0.7269, 0.0001
  UNION ALL SELECT 'FY2028 GAAP product GM',        (SELECT gaap_pgm FROM base WHERE fiscal_year = 2028), 0.6970, 0.0001
  UNION ALL SELECT 'FY2028 non-GAAP operating margin', (SELECT ngm FROM base WHERE fiscal_year = 2028), 0.1538, 0.0001
  UNION ALL SELECT 'FY2028 GAAP operating margin',  (SELECT gaap_om FROM base WHERE fiscal_year = 2028), -0.1366, 0.0001
  UNION ALL SELECT 'FY2028 SBC-related charges % of revenue', (SELECT sbc_pct FROM base WHERE fiscal_year = 2028), 0.2727, 0.0001
  UNION ALL SELECT 'FY2028 NRR (base)',             (SELECT nrr FROM base WHERE fiscal_year = 2028), 1.3006, 0.0001
  UNION ALL SELECT 'FY2028 RPO (base)',             (SELECT rpo FROM base WHERE fiscal_year = 2028), 78220847.51, 5
  UNION ALL SELECT 'FY2028 FCF (base)', (SELECT fcf FROM base WHERE fiscal_year = 2028), 15553944.95, 5
  UNION ALL SELECT 'FY2028 adjusted FCF (base)',    (SELECT adj_fcf FROM base WHERE fiscal_year = 2028), 16156370.92, 5
  UNION ALL SELECT 'FY2030 ending cash (base)',     (SELECT cash FROM base WHERE fiscal_year = 2030), 84111488.28, 5
  UNION ALL SELECT 'Headcount Jan 2027 (roster)', (SELECT SUM(ending_headcount) FROM PLAN.HC_MONTHLY WHERE period = '2027-01-01'), 100, 0
  UNION ALL SELECT 'Open reqs', (SELECT COUNT(*) FROM PLAN.HC_OPEN_REQS), 25, 0
  UNION ALL SELECT 'FY2028 ending headcount (roster + reqs) = base forecast',
        (SELECT SUM(ending_headcount) FROM PLAN.HC_MONTHLY WHERE period = '2028-01-01')
        - (SELECT MAX_BY(headcount, period) FROM PLAN.FORECAST_BASE WHERE fiscal_year = 2028), 0, 0.5
  UNION ALL SELECT 'FY2027 actual hires', (SELECT SUM(actual_hires) FROM PLAN.V_HC_HIRES_VS_PLAN WHERE fiscal_year = 2027), 14, 0
  UNION ALL SELECT 'FY2027 planned hires', (SELECT SUM(planned_hires) FROM PLAN.V_HC_HIRES_VS_PLAN WHERE fiscal_year = 2027), 17, 0
  UNION ALL SELECT 'FY2027 roster people cost', (SELECT SUM(roster_people_cost_usd) FROM PLAN.V_HC_GL_RECON WHERE fiscal_year = 2027), 21076957.37, 5
  UNION ALL SELECT 'FY2027 GL people cost (6000/5100/5200)', (SELECT SUM(gl_people_cost_usd) FROM PLAN.V_HC_GL_RECON WHERE fiscal_year = 2027), 21117399.89, 1
  UNION ALL SELECT 'Roster vs GL people cost, max |diff %| by FY and dept (<= 1%)',
        (SELECT MAX(ABS(d)) FROM (SELECT SUM(difference_usd) / SUM(roster_people_cost_usd) AS d FROM PLAN.V_HC_GL_RECON GROUP BY fiscal_year, dept_id)), 0, 0.01
  -- Since the FY2027 accuracy overlay, actual Jan 2027 SBC (6050) is 8% over the roster run-rate by design
  -- (run-rate 1,264,784.92 vs GL 1,365,967.72), so the check is now the difference, not zero.
  UNION ALL SELECT 'SBC run-rate Jan 2027 vs GL SBC Jan 2027 (GL 8% over run-rate)',
        (SELECT SUM(sbc_run_rate_usd) FROM PLAN.HC_MONTHLY WHERE period = '2027-01-01')
        - (SELECT SUM(amount_usd) FROM CORE.FCT_GL_ACTUALS WHERE period = '2027-01-01' AND account_id = '6050'), -101182.80, 1
  UNION ALL SELECT 'FY2028 people cost (roster + reqs)', (SELECT SUM(people_cost_usd) FROM PLAN.HC_MONTHLY WHERE fiscal_year = 2028), 26223253.60, 5
  UNION ALL SELECT 'Plan version rows (Low, High, FCST_Q2, FCST_Q3)',
        (SELECT COUNT(*) FROM CORE.FCT_PLAN_VERSIONS), 2354, 0
  UNION ALL SELECT 'FY2027 Low budget revenue',
        (SELECT SUM(amount_usd) FROM PLAN.FCT_PNL WHERE version = 'BUDGET_FY2027_LOW' AND basis = 'GAAP' AND fiscal_year = 2027 AND line_group = 'REVENUE'), 45186104.30, 1
  UNION ALL SELECT 'FY2027 Low budget non-GAAP operating income',
        (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'BUDGET_FY2027_LOW' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), 6522070.52, 1
  UNION ALL SELECT 'FY2027 Base budget non-GAAP operating income (unchanged)',
        (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'BUDGET_FY2027' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), 9029643.00, 1
  UNION ALL SELECT 'FY2027 High budget revenue',
        (SELECT SUM(amount_usd) FROM PLAN.FCT_PNL WHERE version = 'BUDGET_FY2027_HIGH' AND basis = 'GAAP' AND fiscal_year = 2027 AND line_group = 'REVENUE'), 53959416.05, 1
  UNION ALL SELECT 'FY2027 High budget non-GAAP operating income',
        (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'BUDGET_FY2027_HIGH' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), 11537215.49, 1
  UNION ALL SELECT 'Actual non-GAAP OI between Low and Base (1 = yes)',
        IFF((SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'ACTUAL' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER') BETWEEN (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'BUDGET_FY2027_LOW' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER') AND (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'BUDGET_FY2027' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), 1, 0), 1, 0
  UNION ALL SELECT 'FY2027 forecast at Q2 close: non-GAAP operating income',
        (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'FCST_Q2_FY2027' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), 8134729.14, 1
  UNION ALL SELECT 'FY2027 forecast at Q3 close: non-GAAP operating income',
        (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'FCST_Q3_FY2027' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), 7686572.17, 1
  UNION ALL SELECT 'FY2027 forecast at Q3 close: GAAP operating income',
        (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'FCST_Q3_FY2027' AND basis = 'GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), -7319239.00, 1
  UNION ALL SELECT 'Forecast change Q3 close minus Q2 close (non-GAAP OI)',
        (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'FCST_Q3_FY2027' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER') - (SELECT SUM(signed_amount) FROM PLAN.FCT_PNL WHERE version = 'FCST_Q2_FY2027' AND basis = 'NON_GAAP' AND fiscal_year = 2027 AND line_group <> 'OTHER'), -448156.97, 1
  UNION ALL SELECT 'Forecast at Q3 close = actuals for Feb-Oct 2026 (GL rows differ)',
        (SELECT COUNT(*) FROM (SELECT period, account_id, dept_id, amount_usd FROM CORE.FCT_PLAN_VERSIONS WHERE version = 'FCST_Q3_FY2027' AND period <= '2026-10-01' MINUS SELECT period, account_id, dept_id, amount_usd FROM CORE.FCT_GL_ACTUALS WHERE period BETWEEN '2026-02-01' AND '2026-10-01')), 0, 0
  UNION ALL SELECT 'Price per credit UDF',  PLAN.PRICE_PER_CREDIT('ENTERPRISE', 'EU', 0.15), 3.315, 0.0001
  UNION ALL SELECT 'ML forecast rows (3 tiers x 12)', (SELECT COUNT(*) FROM ML.PRODUCT_REVENUE_FORECAST), 36, 0
  UNION ALL SELECT 'Seeded hosting spikes flagged (of 3)', (SELECT COUNT(*) FROM ML.HOSTING_ANOMALIES WHERE is_anomaly AND (
        (cloud = 'AWS' AND spend_date = '2026-08-14') OR (cloud = 'AZURE' AND spend_date = '2026-10-02')
        OR (cloud = 'GCP' AND spend_date = '2026-11-20'))), 3, 0
)
SELECT check_name, ROUND(actual, 4) AS actual, expected,
       CASE WHEN expected IS NULL THEN 'INFO' WHEN ABS(actual - expected) <= tol THEN 'PASS' ELSE 'FAIL' END AS result
FROM checks;

-- Scenario checks via the agent tool procedure (expected FY2028 product revenue 53,249,855 with 15% optimization;
-- FY2028 non-GAAP operating margin 0.1333 and GAAP product GM 0.6757 with hosting cost +10%)
CALL PLAN.SCENARIO_SUMMARY(0.15, 0, 0, 0, 1, 0);
CALL PLAN.SCENARIO_SUMMARY(0, 0, 0, 0.10, 1, 0);
