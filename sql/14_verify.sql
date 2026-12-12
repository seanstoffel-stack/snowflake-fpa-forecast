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
  -- >>> SYSTEM CHECKS (sql/system_checks.sql; deployed by sql/30_full_system.sql)
  UNION ALL SELECT 'SYS GL detail cells not tying to GL actuals', (SELECT COUNT(*) FROM (SELECT g.period, g.account_id, g.dept_id, g.amount_usd, d.amt FROM CORE.FCT_GL_ACTUALS g LEFT JOIN (SELECT period, account_id, dept_id, SUM(amount_usd) amt FROM ACCT.GL_DETAIL GROUP BY 1, 2, 3) d ON d.period = g.period AND d.account_id = g.account_id AND d.dept_id = g.dept_id WHERE ABS(g.amount_usd - COALESCE(d.amt, 0)) > 0.005) x)::FLOAT, 0::FLOAT, 0::FLOAT
  UNION ALL SELECT 'SYS GL detail lines', (SELECT COUNT(*) FROM ACCT.GL_DETAIL)::FLOAT, 20388, 0
  UNION ALL SELECT 'SYS drill: Q3 FY2027 Sales salaries detail = GL cell', (SELECT SUM(amount_usd) FROM ACCT.GL_DETAIL WHERE account_id = '6000' AND dept_id = 'SALES' AND period BETWEEN '2026-08-01' AND '2026-10-01') - (SELECT SUM(amount_usd) FROM CORE.FCT_GL_ACTUALS WHERE account_id = '6000' AND dept_id = 'SALES' AND period BETWEEN '2026-08-01' AND '2026-10-01'), 0, 0.005
  UNION ALL SELECT 'SYS drill: FY2027 S&M rollup detail = GL', (SELECT SUM(d.amount_usd) FROM ACCT.GL_DETAIL d JOIN ADM.DEPARTMENTS t ON t.dept_id = d.dept_id WHERE t.external_rollup = 'S&M' AND d.period BETWEEN '2026-02-01' AND '2027-01-01') - (SELECT SUM(g.amount_usd) FROM CORE.FCT_GL_ACTUALS g JOIN ADM.DEPARTMENTS t ON t.dept_id = g.dept_id WHERE t.external_rollup = 'S&M' AND g.period BETWEEN '2026-02-01' AND '2027-01-01'), 0, 0.01
  UNION ALL SELECT 'SYS cloud spend cells not tying to GL hosting', (SELECT COUNT(*) FROM (SELECT g.period, g.account_id, g.dept_id FROM CORE.FCT_GL_ACTUALS g LEFT JOIN (SELECT period, account_id, dept_id, SUM(amount_usd) amt FROM FIN.CLOUD_SPEND GROUP BY 1, 2, 3) c ON c.period = g.period AND c.account_id = g.account_id AND c.dept_id = g.dept_id WHERE g.account_id IN ('5000', '5010', '5020', '5030', '6700') AND ABS(g.amount_usd - COALESCE(c.amt, 0)) > 0.005) x), 0, 0
  UNION ALL SELECT 'SYS cloud categories (top 10)', (SELECT COUNT(DISTINCT category) FROM FIN.CLOUD_SPEND), 10, 0
  UNION ALL SELECT 'SYS plan line items not tying to BUDGET_FY2027 cells', (SELECT COUNT(*) FROM (SELECT b.period, b.account_id, b.dept_id FROM CORE.FCT_BUDGET b LEFT JOIN FIN.V_PLAN_ROLLUP r ON r.version_id = 'BUDGET_FY2027' AND r.period = b.period AND r.account_id = b.account_id AND r.dept_id = b.dept_id WHERE ABS(b.amount_usd - COALESCE(r.amount_usd, 0)) > 0.005) x), 0, 0
  UNION ALL SELECT 'SYS plan line items not tying to FCST_Q3_FY2027 cells', (SELECT COUNT(*) FROM (SELECT b.period FROM CORE.FCT_PLAN_VERSIONS b LEFT JOIN FIN.V_PLAN_ROLLUP r ON r.version_id = 'FCST_Q3_FY2027' AND r.period = b.period AND r.account_id = b.account_id AND r.dept_id = b.dept_id WHERE b.version = 'FCST_Q3_FY2027' AND ABS(b.amount_usd - COALESCE(r.amount_usd, 0)) > 0.005) x), 0, 0
  UNION ALL SELECT 'SYS locked versions editable by anyone', (SELECT COUNT(*) FROM ADM.V_EDIT_PERMISSION WHERE status = 'LOCKED' AND can_edit), 0, 0
  UNION ALL SELECT 'SYS locked-version edit attempts rejected in audit log (>=1)', LEAST((SELECT COUNT(*) FROM ADM.AUDIT_LOG WHERE action = 'SAVE_PLAN_LINES' AND outcome = 'REJECTED'), 1), 1, 0
  UNION ALL SELECT 'SYS posted JEs unbalanced', (SELECT COUNT(*) FROM (SELECT je_id FROM ACCT.V_JE_LINES GROUP BY je_id HAVING ABS(SUM(debit_usd) - SUM(credit_usd)) > 0.005) x), 0, 0
  UNION ALL SELECT 'SYS pending manual JEs unbalanced', (SELECT COUNT(*) FROM (SELECT je_id FROM ACCT.JE_LINES_PENDING GROUP BY je_id HAVING ABS(SUM(debit_usd) - SUM(credit_usd)) > 0.005) x), 0, 0
  UNION ALL SELECT 'SYS deferred revenue: product revenue vs GL (FY2027)', (SELECT SUM(product_revenue_usd) FROM ACCT.DEFERRED_REVENUE_ROLLFORWARD WHERE period BETWEEN '2026-02-01' AND '2027-01-01') - (SELECT SUM(amount_usd) FROM CORE.FCT_GL_ACTUALS WHERE account_id IN ('4000', '4010', '4020', '4030') AND period BETWEEN '2026-02-01' AND '2027-01-01'), 0, 5
  UNION ALL SELECT 'SYS indirect tax base = product revenue (FY2027)', (SELECT SUM(taxable_sales_usd) FROM ACCT.INDIRECT_TAX WHERE period BETWEEN '2026-02-01' AND '2027-01-01') - (SELECT SUM(amount_usd) FROM CORE.FCT_GL_ACTUALS WHERE account_id IN ('4000', '4010', '4020', '4030') AND period BETWEEN '2026-02-01' AND '2027-01-01'), 0, 5
  UNION ALL SELECT 'SYS tax provision lines = GL income taxes', (SELECT SUM(amount_usd) FROM ACCT.GL_DETAIL WHERE account_id = '7500') - (SELECT SUM(amount_usd) FROM CORE.FCT_GL_ACTUALS WHERE account_id = '7500'), 0, 0.01
  UNION ALL SELECT 'SYS interest income by security = GL interest', (SELECT SUM(amount_usd) FROM ACCT.GL_DETAIL WHERE account_id = '7000' AND source = 'TREASURY') - (SELECT SUM(amount_usd) FROM CORE.FCT_GL_ACTUALS WHERE account_id = '7000'), 0, 0.01
  UNION ALL SELECT 'SYS lease schedule periods with negative liability', (SELECT COUNT(*) FROM ACCT.LEASE_SCHEDULE WHERE liability_end_usd < 0), 0, 0
  UNION ALL SELECT 'SYS cash at Jan 2027 across 8 bank accounts', (SELECT SUM(balance_usd) FROM ACCT.BANK_BALANCES WHERE period = '2027-01-01'), 3.0e7 * (1 + 0.015 * 23), 0.01
  UNION ALL SELECT 'SYS active app users', (SELECT COUNT(*) FROM ADM.APP_USERS WHERE status = 'ACTIVE'), 16, 0
  UNION ALL SELECT 'SYS cost centers mapped to entity', (SELECT COUNT(*) FROM ADM.COST_CENTERS c JOIN ADM.ENTITIES e ON e.entity_id = c.entity_id), 19, 0
  UNION ALL SELECT 'SYS GL accounts with attributes', (SELECT COUNT(*) FROM CORE.DIM_ACCOUNT d JOIN ADM.ACCOUNTS a ON a.account_id = d.account_id), 27, 0
  UNION ALL SELECT 'SYS assumptions with owners', (SELECT COUNT(*) FROM FIN.ASSUMPTIONS a JOIN ADM.APP_USERS u ON u.user_id = a.owner), 82, 0
  UNION ALL SELECT 'SYS comments with @mentions that resolve to no user', (SELECT COUNT(*) FROM ADM.COMMENTS WHERE COALESCE(mentions, '') <> '') - (SELECT COUNT(DISTINCT c.comment_id) FROM ADM.COMMENTS c JOIN ADM.APP_USERS u ON POSITION(u.user_id IN c.mentions) > 0), 0, 0
  UNION ALL SELECT 'SYS versions with inconsistent lock state', (SELECT COUNT(*) FROM ADM.VERSIONS WHERE (status = 'LOCKED' AND locked_by IS NULL) OR (status = 'OPEN' AND version_type IN ('ACTUALS', 'MODEL'))), 0, 0
  UNION ALL SELECT 'SYS pending JEs without lines, or approved by their preparer', (SELECT COUNT(*) FROM ACCT.JE_HEADER h WHERE (h.status = 'PENDING_APPROVAL' AND NOT EXISTS (SELECT 1 FROM ACCT.JE_LINES_PENDING l WHERE l.je_id = h.je_id)) OR (h.status = 'APPROVED' AND h.approved_by = h.prepared_by)), 0, 0
  UNION ALL SELECT 'SYS SoD conflicts: view vs independent recomputation from roles', (SELECT COUNT(*) FROM ADM.V_SOD_CONFLICTS), (SELECT COUNT(*) FROM ADM.APP_USERS u CROSS JOIN ADM.SOD_RULES s WHERE EXISTS (SELECT 1 FROM ADM.USER_ROLES ur JOIN ADM.APP_ROLES r ON r.app_role = ur.app_role WHERE ur.user_id = u.user_id AND CASE s.permission_a WHEN 'CAN_PREPARE_JE' THEN r.can_prepare_je WHEN 'CAN_ADMIN_USERS' THEN r.can_admin_users WHEN 'CAN_PLAN' THEN r.can_plan WHEN 'CAN_APPROVE_JE' THEN r.can_approve_je WHEN 'CAN_LOCK_VERSION' THEN r.can_lock_version ELSE FALSE END) AND EXISTS (SELECT 1 FROM ADM.USER_ROLES ur JOIN ADM.APP_ROLES r ON r.app_role = ur.app_role WHERE ur.user_id = u.user_id AND CASE s.permission_b WHEN 'CAN_PREPARE_JE' THEN r.can_prepare_je WHEN 'CAN_ADMIN_USERS' THEN r.can_admin_users WHEN 'CAN_PLAN' THEN r.can_plan WHEN 'CAN_APPROVE_JE' THEN r.can_approve_je WHEN 'CAN_LOCK_VERSION' THEN r.can_lock_version ELSE FALSE END)), 0
  UNION ALL SELECT 'SYS assets with inconsistent status or disposal date', (SELECT COUNT(*) FROM FIN.FIXED_ASSETS WHERE (status = 'DISPOSED' AND disposal_date IS NULL) OR (status = 'IN_SERVICE' AND disposal_date IS NOT NULL)), 0, 0
  UNION ALL SELECT 'SYS FA schedule: accumulated depreciation above cost', (SELECT COUNT(*) FROM FIN.FA_DEPRECIATION_SCHEDULE s JOIN FIN.FIXED_ASSETS a ON a.asset_id = s.asset_id WHERE s.accum_depr_usd > a.cost_usd + 0.005 OR ABS(a.cost_usd - s.accum_depr_usd - s.nbv_usd) > 0.005), 0, 0
  UNION ALL SELECT 'SYS FA register depreciation = GL posted + unposted (all periods)', (SELECT SUM(register_depreciation_usd - gl_posted_usd - unposted_usd) FROM FIN.V_FA_RECON), 0, 0.01
  UNION ALL SELECT 'SYS FA depreciation mapped to a GL account', (SELECT COUNT(*) FROM ADM.ACCOUNTS WHERE account_id = '6900'), 1, 0
  UNION ALL SELECT 'SYS deferred revenue rollforward breaks (opening + billings + adj - recognized = closing; opening = prior closing)', (SELECT COUNT(*) FROM (SELECT period, opening_usd, closing_usd, billings_capacity_usd + adjustments_usd - recognized_from_deferred_usd + opening_usd AS calc, LAG(closing_usd) OVER (ORDER BY period) AS prior FROM ACCT.DEFERRED_REVENUE_ROLLFORWARD) x WHERE ABS(calc - closing_usd) > 0.02 OR (prior IS NOT NULL AND ABS(prior - opening_usd) > 0.02)), 0, 0
  UNION ALL SELECT 'SYS deferred revenue Jan 2027 = billing-system prepaid balance', (SELECT closing_usd FROM ACCT.DEFERRED_REVENUE_ROLLFORWARD WHERE period = '2027-01-01'), (SELECT SUM(prepaid_balance_usd) FROM CORE.FCT_CAPACITY_BALANCES), 0.01
  UNION ALL SELECT 'SYS RPO Jan 2027 = billing-system remaining commitment', (SELECT closing_rpo_usd FROM ACCT.RPO_ROLLFORWARD WHERE period = '2027-01-01'), (SELECT SUM(remaining_commit_usd) FROM CORE.FCT_CAPACITY_BALANCES), 0.01
  UNION ALL SELECT 'SYS cRPO Jan 2027 = snapshot cRPO', (SELECT crpo_usd FROM ACCT.RPO_ROLLFORWARD WHERE period = '2027-01-01'), 19368322.10, 1
  UNION ALL SELECT 'SYS RPO rollforward breaks', (SELECT COUNT(*) FROM ACCT.RPO_ROLLFORWARD WHERE ABS(opening_rpo_usd + new_bookings_usd - consumed_usd + adjustments_usd - closing_rpo_usd) > 0.02), 0, 0
  UNION ALL SELECT 'SYS commitment consumed + remaining <> total', (SELECT COUNT(*) FROM FIN.V_COMMITMENT_BURN WHERE ABS(consumed_usd + remaining_usd - total_commit_usd) > 0.01), 0, 0
  UNION ALL SELECT 'SYS plan allocation shares not summing to 1 per account x dept', (SELECT COUNT(*) FROM (SELECT account_id, dept_id FROM FIN.V_PLAN_ALLOC_MIX GROUP BY account_id, dept_id HAVING ABS(SUM(share) - 1) > 0.000001) x), 0, 0
  UNION ALL SELECT 'SYS leavers still on the active roster or with term date before hire date', (SELECT COUNT(*) FROM FIN.EMPLOYEE_LEAVERS l WHERE l.term_date <= l.hire_date OR l.employee_id IN (SELECT employee_id FROM CORE.EMPLOYEES)), 0, 0
  UNION ALL SELECT 'SYS budget allocated to region/cost center by actuals mix = budget total', (SELECT SUM(b.amount_usd * m.share) FROM CORE.FCT_BUDGET b JOIN FIN.V_PLAN_ALLOC_MIX m ON m.account_id = b.account_id AND m.dept_id = b.dept_id) - (SELECT SUM(amount_usd) FROM CORE.FCT_BUDGET), 0, 0.5
  -- <<< SYSTEM CHECKS
  -- >>> ACCOUNT CHECKS (sql/account_checks.sql; account type, favorable direction and non-GAAP tags; needs sql/32)
  UNION ALL SELECT 'ACCT accounts without a valid account type', (SELECT COUNT(*) FROM ADM.ACCOUNTS a LEFT JOIN ADM.ACCOUNT_TYPES t ON t.account_type = a.account_type WHERE t.account_type IS NULL), 0, 0
  UNION ALL SELECT 'ACCT account types in the lookup', (SELECT COUNT(*) FROM ADM.ACCOUNT_TYPES), 10, 0
  UNION ALL SELECT 'ACCT accounts whose favorable_when or normal_balance differs from their type (contra-asset 1510 excepted)', (SELECT COUNT(*) FROM ADM.ACCOUNTS a JOIN ADM.ACCOUNT_TYPES t ON t.account_type = a.account_type WHERE a.favorable_when <> t.favorable_when OR (a.normal_balance <> t.normal_balance AND a.account_id <> '1510')), 0, 0
  UNION ALL SELECT 'ACCT revenue-type accounts above plan not FAVORABLE (account x quarter, FY2027)', (SELECT COUNT(*) FROM PLAN.V_ACCOUNT_VARIANCE WHERE account_type IN ('REVENUE', 'OTHER_INCOME') AND variance_usd > 0.005 AND direction <> 'FAVORABLE'), 0, 0
  UNION ALL SELECT 'ACCT revenue-type accounts below plan not UNFAVORABLE', (SELECT COUNT(*) FROM PLAN.V_ACCOUNT_VARIANCE WHERE account_type IN ('REVENUE', 'OTHER_INCOME') AND variance_usd < -0.005 AND direction <> 'UNFAVORABLE'), 0, 0
  UNION ALL SELECT 'ACCT expense-type accounts above plan not UNFAVORABLE', (SELECT COUNT(*) FROM PLAN.V_ACCOUNT_VARIANCE WHERE account_type IN ('COGS', 'OPEX', 'OTHER_EXPENSE', 'TAX') AND variance_usd > 0.005 AND direction <> 'UNFAVORABLE'), 0, 0
  UNION ALL SELECT 'ACCT expense-type accounts below plan not FAVORABLE', (SELECT COUNT(*) FROM PLAN.V_ACCOUNT_VARIANCE WHERE account_type IN ('COGS', 'OPEX', 'OTHER_EXPENSE', 'TAX') AND variance_usd < -0.005 AND direction <> 'FAVORABLE'), 0, 0
  UNION ALL SELECT 'ACCT direction function: revenue above plan FAVORABLE, revenue below UNFAVORABLE, expense above UNFAVORABLE, expense below FAVORABLE (of 4)', IFF(PLAN.UDF_VARIANCE_DIRECTION('ACTUAL_ABOVE_PLAN', 110, 100) = 'FAVORABLE', 1, 0) + IFF(PLAN.UDF_VARIANCE_DIRECTION('ACTUAL_ABOVE_PLAN', 90, 100) = 'UNFAVORABLE', 1, 0) + IFF(PLAN.UDF_VARIANCE_DIRECTION('ACTUAL_BELOW_PLAN', 110, 100) = 'UNFAVORABLE', 1, 0) + IFF(PLAN.UDF_VARIANCE_DIRECTION('ACTUAL_BELOW_PLAN', 90, 100) = 'FAVORABLE', 1, 0), 4, 0
  UNION ALL SELECT 'ACCT control: expense-type account-quarters above plan exist (>=1)', LEAST((SELECT COUNT(*) FROM PLAN.V_ACCOUNT_VARIANCE WHERE account_type IN ('COGS', 'OPEX') AND variance_usd > 0.005), 1), 1, 0
  UNION ALL SELECT 'ACCT P&L lines with other than one direction', (SELECT COUNT(*) FROM PLAN.V_PNL_LINE_DIRECTION WHERE n_directions <> 1), 0, 0
  UNION ALL SELECT 'ACCT revenue P&L rows not ACTUAL_ABOVE_PLAN, or cost and expense rows not ACTUAL_BELOW_PLAN', (SELECT COUNT(*) FROM PLAN.FCT_PNL WHERE (line_group = 'REVENUE' AND favorable_when <> 'ACTUAL_ABOVE_PLAN') OR (line_group IN ('COST_OF_REVENUE', 'OPEX') AND favorable_when <> 'ACTUAL_BELOW_PLAN')), 0, 0
  UNION ALL SELECT 'ACCT tagged non-GAAP accounts', (SELECT COUNT(*) FROM ADM.ACCOUNTS WHERE non_gaap_adjustment = 'Y'), 6, 0
  UNION ALL SELECT 'ACCT tagged accounts without a valid category or not an expense type', (SELECT COUNT(*) FROM ADM.ACCOUNTS a LEFT JOIN ADM.NON_GAAP_CATEGORIES c ON c.non_gaap_category = a.non_gaap_category WHERE (a.non_gaap_adjustment = 'Y' AND (c.non_gaap_category IS NULL OR a.account_type NOT IN ('COGS', 'OPEX', 'OTHER_EXPENSE'))) OR (a.non_gaap_adjustment = 'N' AND a.non_gaap_category IS NOT NULL)), 0, 0
  UNION ALL SELECT 'ACCT FY2027 actual bridge adjustments (PNL_RECON) = sum of tagged accounts in the GL', (SELECT SUM(amount_usd) FROM PLAN.V_RECON WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND measure = 'OPERATING_INCOME' AND step_kind = 'ADJUSTMENT'), (SELECT SUM(g.amount_usd) FROM CORE.FCT_GL_ACTUALS g JOIN ADM.ACCOUNTS a ON a.account_id = g.account_id WHERE a.non_gaap_adjustment = 'Y' AND g.period BETWEEN '2026-02-01' AND '2027-01-01'), 0.01
  UNION ALL SELECT 'ACCT FY2027 actual non-GAAP minus GAAP operating income (FCT_PNL) = sum of tagged accounts', (SELECT SUM(IFF(basis = 'NON_GAAP', signed_amount, -signed_amount)) FROM PLAN.FCT_PNL WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND line_group <> 'OTHER'), (SELECT SUM(g.amount_usd) FROM CORE.FCT_GL_ACTUALS g JOIN ADM.ACCOUNTS a ON a.account_id = g.account_id WHERE a.non_gaap_adjustment = 'Y' AND g.period BETWEEN '2026-02-01' AND '2027-01-01'), 0.01
  UNION ALL SELECT 'ACCT FY2027 actual GAAP-to-non-GAAP gap = $15,179.2K (unchanged by the rebuild)', (SELECT SUM(IFF(basis = 'NON_GAAP', signed_amount, -signed_amount)) FROM PLAN.FCT_PNL WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND line_group <> 'OTHER'), 15179200, 10
  UNION ALL SELECT 'ACCT displayed variances = rounded actual minus rounded comparator: revenue and operating income vs Low, Base and High, both bases (mismatching rows)', (SELECT COUNT(*) FROM (WITH s AS (SELECT basis, version, SUM(IFF(line_group = 'REVENUE', amount_usd, 0)) AS rev, SUM(IFF(line_group <> 'OTHER', signed_amount, 0)) AS oi FROM PLAN.FCT_PNL WHERE fiscal_year = 2027 AND version IN ('ACTUAL', 'BUDGET_FY2027_LOW', 'BUDGET_FY2027', 'BUDGET_FY2027_HIGH') GROUP BY basis, version), p AS (SELECT a.basis, m.measure, IFF(m.measure = 'REV', a.rev, a.oi) AS act, IFF(m.measure = 'REV', c.rev, c.oi) AS cmp FROM s a JOIN s c ON c.basis = a.basis AND c.version <> 'ACTUAL' CROSS JOIN (SELECT 'REV' AS measure UNION ALL SELECT 'OI') m WHERE a.version = 'ACTUAL'), d AS (SELECT (IFF(act < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(act) / 1000, 1), 'FM999,999,990.0') || 'K') AS sa, (IFF(cmp < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(cmp) / 1000, 1), 'FM999,999,990.0') || 'K') AS sc, (IFF(ROUND(ROUND(act / 1000, 1) - ROUND(cmp / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(act / 1000, 1) - ROUND(cmp / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(act / 1000, 1) - ROUND(cmp / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS sv FROM p) SELECT * FROM d WHERE ABS(TO_DOUBLE(REPLACE(REPLACE(REPLACE(sv, '$', ''), 'K', ''), ',', '')) - (TO_DOUBLE(REPLACE(REPLACE(REPLACE(sa, '$', ''), 'K', ''), ',', '')) - TO_DOUBLE(REPLACE(REPLACE(REPLACE(sc, '$', ''), 'K', ''), ',', '')))) > 0.0005)), 0, 0
  UNION ALL SELECT 'ACCT control: budget-case comparisons checked (3 cases x 2 bases x revenue and operating income = 12)', (SELECT COUNT(*) FROM (SELECT DISTINCT basis, version FROM PLAN.FCT_PNL WHERE fiscal_year = 2027 AND version IN ('BUDGET_FY2027_LOW', 'BUDGET_FY2027', 'BUDGET_FY2027_HIGH'))) * 2, 12, 0
  UNION ALL SELECT 'ACCT displayed variances = rounded actual minus rounded plan: Q3 FY2027 accounts (mismatching rows)', (SELECT COUNT(*) FROM (WITH p AS (SELECT account_id, SUM(actual_usd) AS act, SUM(plan_usd) AS cmp FROM PLAN.V_ACCOUNT_VARIANCE WHERE fiscal_year = 2027 AND fiscal_quarter = 3 GROUP BY account_id), d AS (SELECT (IFF(act < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(act) / 1000, 1), 'FM999,999,990.0') || 'K') AS sa, (IFF(cmp < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(cmp) / 1000, 1), 'FM999,999,990.0') || 'K') AS sc, (IFF(ROUND(ROUND(act / 1000, 1) - ROUND(cmp / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(act / 1000, 1) - ROUND(cmp / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(act / 1000, 1) - ROUND(cmp / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS sv FROM p) SELECT * FROM d WHERE ABS(TO_DOUBLE(REPLACE(REPLACE(REPLACE(sv, '$', ''), 'K', ''), ',', '')) - (TO_DOUBLE(REPLACE(REPLACE(REPLACE(sa, '$', ''), 'K', ''), ',', '')) - TO_DOUBLE(REPLACE(REPLACE(REPLACE(sc, '$', ''), 'K', ''), ',', '')))) > 0.0005)), 0, 0
  UNION ALL SELECT 'ACCT control: Q3 FY2027 account variances checked (>=1)', LEAST((SELECT COUNT(DISTINCT account_id) FROM PLAN.V_ACCOUNT_VARIANCE WHERE fiscal_year = 2027 AND fiscal_quarter = 3), 1), 1, 0
  -- <<< ACCOUNT CHECKS
  -- >>> SEMANTIC CHECKS (sql/semantic_checks.sql; the Q12 verified query columns read through the semantic view; needs sql/10)
  UNION ALL SELECT 'SEM Q12 verified query columns, queried through the semantic view (SEMANTIC_VIEW on the cases table): rows returned (3 lines)', (SELECT COUNT(*) FROM SEMANTIC_VIEW(FPA_LAB.AI.FPA_SEMANTIC_VIEW DIMENSIONS cases.line_label, cases.actual_display, cases.low_display, cases.base_display, cases.high_display, cases.vs_low_display, cases.vs_base_display, cases.vs_high_display, cases.vs_low_direction, cases.vs_base_direction, cases.vs_high_direction, cases.actual_position, cases.gap_display)), 3, 0
  UNION ALL SELECT 'SEM Q12 rows equal the allowed figures: revenue 48,329.3 / NG OI 7,594.6 / GAAP OI -7,584.6 each vs Low, Base, High with directions, position and the +15,179.2 gap (matching rows)', (SELECT COUNT(*) FROM SEMANTIC_VIEW(FPA_LAB.AI.FPA_SEMANTIC_VIEW DIMENSIONS cases.line_label, cases.actual_display, cases.low_display, cases.base_display, cases.high_display, cases.vs_low_display, cases.vs_base_display, cases.vs_high_display, cases.vs_low_direction, cases.vs_base_direction, cases.vs_high_direction, cases.actual_position, cases.gap_display) WHERE (line_label = 'Revenue' AND actual_display = '$48,329.3K' AND low_display = '$45,186.1K' AND base_display = '$49,572.8K' AND high_display = '$53,959.4K' AND vs_low_display = '+$3,143.2K' AND vs_base_display = '-$1,243.5K' AND vs_high_display = '-$5,630.1K' AND vs_low_direction = 'FAVORABLE' AND vs_base_direction = 'UNFAVORABLE' AND vs_high_direction = 'UNFAVORABLE' AND actual_position = 'between Low and Base' AND gap_display = '+$15,179.2K') OR (line_label = 'Non-GAAP operating income' AND actual_display = '$7,594.6K' AND low_display = '$6,522.1K' AND base_display = '$9,029.6K' AND high_display = '$11,537.2K' AND vs_low_display = '+$1,072.5K' AND vs_base_display = '-$1,435.0K' AND vs_high_display = '-$3,942.6K' AND vs_low_direction = 'FAVORABLE' AND vs_base_direction = 'UNFAVORABLE' AND vs_high_direction = 'UNFAVORABLE' AND actual_position = 'between Low and Base' AND gap_display = '+$15,179.2K') OR (line_label = 'GAAP operating income' AND actual_display = '-$7,584.6K' AND low_display = '-$7,439.0K' AND base_display = '-$5,327.2K' AND high_display = '-$3,215.3K' AND vs_low_display = '-$145.6K' AND vs_base_display = '-$2,257.4K' AND vs_high_display = '-$4,369.3K' AND vs_low_direction = 'UNFAVORABLE' AND vs_base_direction = 'UNFAVORABLE' AND vs_high_direction = 'UNFAVORABLE' AND actual_position = 'below Low' AND gap_display = '+$15,179.2K')), 3, 0
  UNION ALL SELECT 'SEM Q12 every variance display = displayed actual minus displayed case (mismatching rows)', (SELECT COUNT(*) FROM SEMANTIC_VIEW(FPA_LAB.AI.FPA_SEMANTIC_VIEW DIMENSIONS cases.line_label, cases.actual_display, cases.low_display, cases.base_display, cases.high_display, cases.vs_low_display, cases.vs_base_display, cases.vs_high_display, cases.vs_low_direction, cases.vs_base_direction, cases.vs_high_direction, cases.actual_position, cases.gap_display) WHERE ABS(TO_DOUBLE(REPLACE(REPLACE(REPLACE(vs_low_display, '$', ''), 'K', ''), ',', '')) - (TO_DOUBLE(REPLACE(REPLACE(REPLACE(actual_display, '$', ''), 'K', ''), ',', '')) - TO_DOUBLE(REPLACE(REPLACE(REPLACE(low_display, '$', ''), 'K', ''), ',', '')))) > 0.0005 OR ABS(TO_DOUBLE(REPLACE(REPLACE(REPLACE(vs_base_display, '$', ''), 'K', ''), ',', '')) - (TO_DOUBLE(REPLACE(REPLACE(REPLACE(actual_display, '$', ''), 'K', ''), ',', '')) - TO_DOUBLE(REPLACE(REPLACE(REPLACE(base_display, '$', ''), 'K', ''), ',', '')))) > 0.0005 OR ABS(TO_DOUBLE(REPLACE(REPLACE(REPLACE(vs_high_display, '$', ''), 'K', ''), ',', '')) - (TO_DOUBLE(REPLACE(REPLACE(REPLACE(actual_display, '$', ''), 'K', ''), ',', '')) - TO_DOUBLE(REPLACE(REPLACE(REPLACE(high_display, '$', ''), 'K', ''), ',', '')))) > 0.0005), 0, 0
  UNION ALL SELECT 'SEM answer table oi_q (Q1): Q3 FY2027 operating income variance displays GAAP -$589.8K and non-GAAP -$373.6K, both UNFAVORABLE (matching rows)', (SELECT COUNT(*) FROM SEMANTIC_VIEW(FPA_LAB.AI.FPA_SEMANTIC_VIEW DIMENSIONS oi_q.fiscal_year, oi_q.fiscal_quarter, oi_q.basis, oi_q.variance_display, oi_q.variance_direction) WHERE fiscal_year = 2027 AND fiscal_quarter = 3 AND variance_direction = 'UNFAVORABLE' AND ((basis = 'GAAP' AND variance_display = '-$589.8K') OR (basis = 'NON_GAAP' AND variance_display = '-$373.6K'))), 2, 0
  UNION ALL SELECT 'SEM answer table line_q: Q3 FY2027 non-GAAP R&D +$164.3K FAVORABLE and S&M -$93.2K UNFAVORABLE (matching rows)', (SELECT COUNT(*) FROM SEMANTIC_VIEW(FPA_LAB.AI.FPA_SEMANTIC_VIEW DIMENSIONS line_q.fiscal_year, line_q.fiscal_quarter, line_q.basis, line_q.pnl_line, line_q.variance_display, line_q.variance_direction) WHERE fiscal_year = 2027 AND fiscal_quarter = 3 AND basis = 'NON_GAAP' AND ((pnl_line = 'Research and development' AND variance_display = '+$164.3K' AND variance_direction = 'FAVORABLE') OR (pnl_line = 'Sales and marketing' AND variance_display = '-$93.2K' AND variance_direction = 'UNFAVORABLE'))), 2, 0
  UNION ALL SELECT 'SEM answer table rev_fy (Q11): FY2027 revenue $48,329.3K vs Base $49,572.8K = -$1,243.5K UNFAVORABLE, one row (matching rows)', (SELECT COUNT(*) FROM SEMANTIC_VIEW(FPA_LAB.AI.FPA_SEMANTIC_VIEW DIMENSIONS rev_fy.fiscal_year, rev_fy.actual_revenue_display, rev_fy.budget_revenue_display, rev_fy.variance_display, rev_fy.variance_direction) WHERE fiscal_year = 2027 AND actual_revenue_display = '$48,329.3K' AND budget_revenue_display = '$49,572.8K' AND variance_display = '-$1,243.5K' AND variance_direction = 'UNFAVORABLE'), 1, 0
  -- <<< SEMANTIC CHECKS
)
SELECT check_name, ROUND(actual, 4) AS actual, expected,
       CASE WHEN expected IS NULL THEN 'INFO' WHEN ABS(actual - expected) <= tol THEN 'PASS' ELSE 'FAIL' END AS result
FROM checks;

-- Scenario checks via the agent tool procedure (expected FY2028 product revenue 53,249,855 with 15% optimization;
-- FY2028 non-GAAP operating margin 0.1333 and GAAP product GM 0.6757 with hosting cost +10%)
CALL PLAN.SCENARIO_SUMMARY(0.15, 0, 0, 0, 1, 0);
CALL PLAN.SCENARIO_SUMMARY(0, 0, 0, 0.10, 1, 0);
