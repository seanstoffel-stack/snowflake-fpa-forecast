/* =====================================================================
   10_semantic_view.sql  --  run as FPA_ADMIN
   Governed layer for Cortex Analyst: the GAAP / non-GAAP P&L (actuals, FY2027
   budget, FY2028-FY2030 forecast), the GAAP to non-GAAP adjustments and
   reconciliation, consumption by customer tier / edition / cloud, and
   year-end KPIs (RPO, cRPO, NRR, $1M customers).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.PLAN;

-- P&L facts (GAAP and non-GAAP, adjustments, reconciliation) are built in 09b: PLAN.FCT_PNL, PLAN.FCT_PNL_ADJUSTMENT, PLAN.PNL_RECON.

CREATE OR REPLACE TABLE PLAN.CONSUMPTION_MONTHLY AS
SELECT ROW_NUMBER() OVER (ORDER BY month, size_tier, edition, cloud, region, billing_model) AS row_id,
       month AS period, size_tier, edition, cloud, region, billing_model, active_customers,
       compute_credits::FLOAT AS compute_credits, storage_tb::FLOAT AS storage_tb,
       product_rev_usd::FLOAT AS product_rev_usd, ai_rev_usd::FLOAT AS ai_rev_usd,
       compute_rev_usd::FLOAT AS compute_rev_usd
FROM FPA_LAB.CORE.V_CONSUMPTION_MONTHLY;

-- Year-end KPIs: actuals from the consumption + contract tables, forecast from FORECAST_BASE
CREATE OR REPLACE TABLE PLAN.KPI_ANNUAL AS
WITH t12 AS (
  SELECT YEAR(DATEADD(month, 11, month)) AS fiscal_year,
         COUNT_IF(billing_model = 'CAPACITY' AND t12m_product_rev_usd > 1000000) AS customers_1m,
         COUNT_IF(g2000_fictional) AS g2000_customers
  FROM FPA_LAB.CORE.V_CUSTOMER_T12M WHERE MONTH(month) = 1 GROUP BY 1   -- fiscal year ends in January
), cust_year AS (
  SELECT f.customer_id, YEAR(DATEADD(month, 11, f.month)) AS fiscal_year, SUM(f.product_rev_usd) AS rev
  FROM FPA_LAB.CORE.FCT_CONSUMPTION f JOIN FPA_LAB.CORE.DIM_CUSTOMER c USING (customer_id)
  WHERE c.billing_model = 'CAPACITY' GROUP BY 1, 2
), nrr AS (   -- cohort = capacity customers active in the first month of the prior fiscal year; churned count as zero
  SELECT y2.fiscal_year, SUM(COALESCE(cy2.rev, 0)) / SUM(cy1.rev) AS nrr
  FROM (SELECT DISTINCT YEAR(DATEADD(month, 11, month)) AS fiscal_year FROM FPA_LAB.CORE.FCT_CONSUMPTION) y2
  JOIN FPA_LAB.CORE.FCT_CONSUMPTION j ON j.month = DATE_FROM_PARTS(y2.fiscal_year - 2, 2, 1)   -- Feb of the prior fiscal year
  JOIN FPA_LAB.CORE.DIM_CUSTOMER c ON c.customer_id = j.customer_id AND c.billing_model = 'CAPACITY'
  JOIN cust_year cy1 ON cy1.customer_id = j.customer_id AND cy1.fiscal_year = y2.fiscal_year - 1
  LEFT JOIN cust_year cy2 ON cy2.customer_id = j.customer_id AND cy2.fiscal_year = y2.fiscal_year
  GROUP BY y2.fiscal_year
)
SELECT 'ACTUAL' AS version, t.fiscal_year, n.nrr, t.customers_1m::FLOAT AS customers_1m,
       t.g2000_customers::FLOAT AS g2000_customers,
       IFF(t.fiscal_year = 2027, r.rpo_usd, NULL) AS rpo_usd, IFF(t.fiscal_year = 2027, r.crpo_usd, NULL) AS crpo_usd,
       IFF(t.fiscal_year = 2027, r.deferred_revenue_usd, NULL) AS deferred_revenue_usd
FROM t12 t LEFT JOIN nrr n USING (fiscal_year) CROSS JOIN FPA_LAB.CORE.V_RPO_SNAPSHOT r
UNION ALL
SELECT 'FORECAST_BASE', fiscal_year, MAX(nrr), MAX(customers_1m), MAX(g2000_customers),
       MAX_BY(rpo, period), MAX_BY(crpo, period), MAX_BY(deferred_rev, period)
FROM PLAN.FORECAST_BASE GROUP BY fiscal_year;

SELECT version, fiscal_year, nrr, customers_1m, g2000_customers, rpo_usd, crpo_usd, deferred_revenue_usd FROM PLAN.KPI_ANNUAL ORDER BY version, fiscal_year;

-- Budget-case comparison, one row per line (revenue, non-GAAP operating income, GAAP operating income), every figure precomputed as a display string.
-- Variances are rounded actual minus rounded case (footing), directions are decided on the exact values. Exposed to Cortex Analyst as the logical table "cases",
-- so the verified query selects plain columns and the agent does no arithmetic. Raw values stay in the *_usd columns.
CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_BUDGET_CASES AS
WITH m AS (
  SELECT basis,
       SUM(IFF(version = 'ACTUAL' AND line_group = 'REVENUE', amount_usd, 0)) AS a_rev,
       SUM(IFF(version = 'ACTUAL' AND line_group <> 'OTHER', signed_amount, 0)) AS a_oi,
       SUM(IFF(version = 'BUDGET_FY2027_LOW' AND line_group = 'REVENUE', amount_usd, 0)) AS lo_rev,
       SUM(IFF(version = 'BUDGET_FY2027_LOW' AND line_group <> 'OTHER', signed_amount, 0)) AS lo_oi,
       SUM(IFF(version = 'BUDGET_FY2027' AND line_group = 'REVENUE', amount_usd, 0)) AS ba_rev,
       SUM(IFF(version = 'BUDGET_FY2027' AND line_group <> 'OTHER', signed_amount, 0)) AS ba_oi,
       SUM(IFF(version = 'BUDGET_FY2027_HIGH' AND line_group = 'REVENUE', amount_usd, 0)) AS hi_rev,
       SUM(IFF(version = 'BUDGET_FY2027_HIGH' AND line_group <> 'OTHER', signed_amount, 0)) AS hi_oi
  FROM FPA_LAB.PLAN.FCT_PNL
  WHERE fiscal_year = 2027 AND version IN ('ACTUAL', 'BUDGET_FY2027_LOW', 'BUDGET_FY2027', 'BUDGET_FY2027_HIGH')
  GROUP BY basis
), l AS (
  SELECT 1 AS line_order, 'Revenue' AS line_label, 'REVENUE' AS measure, 'BOTH' AS basis_scope, a_rev AS a, lo_rev AS lo, ba_rev AS ba, hi_rev AS hi FROM m WHERE basis = 'GAAP'
  UNION ALL
  SELECT 2, 'Non-GAAP operating income', 'OPERATING_INCOME', 'NON_GAAP', a_oi, lo_oi, ba_oi, hi_oi FROM m WHERE basis = 'NON_GAAP'
  UNION ALL
  SELECT 3, 'GAAP operating income', 'OPERATING_INCOME', 'GAAP', a_oi, lo_oi, ba_oi, hi_oi FROM m WHERE basis = 'GAAP'
), g AS (
  SELECT MAX(IFF(basis = 'NON_GAAP', a_oi, NULL)) AS ng_a, MAX(IFF(basis = 'GAAP', a_oi, NULL)) AS g_a FROM m
)
SELECT l.line_order, l.line_label, l.measure, l.basis_scope,
       (IFF(l.a < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.a) / 1000, 1), 'FM999,999,990.0') || 'K') AS actual_display,
       (IFF(l.lo < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.lo) / 1000, 1), 'FM999,999,990.0') || 'K') AS low_display,
       (IFF(l.ba < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.ba) / 1000, 1), 'FM999,999,990.0') || 'K') AS base_display,
       (IFF(l.hi < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.hi) / 1000, 1), 'FM999,999,990.0') || 'K') AS high_display,
       (IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.lo / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.lo / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.lo / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS vs_low_display,
       (IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.ba / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.ba / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.ba / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS vs_base_display,
       (IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.hi / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.hi / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.hi / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS vs_high_display,
       IFF(ROUND(l.a - l.lo, 2) = 0, 'ON BUDGET', IFF(l.a > l.lo, 'FAVORABLE', 'UNFAVORABLE')) AS vs_low_direction,
       IFF(ROUND(l.a - l.ba, 2) = 0, 'ON BUDGET', IFF(l.a > l.ba, 'FAVORABLE', 'UNFAVORABLE')) AS vs_base_direction,
       IFF(ROUND(l.a - l.hi, 2) = 0, 'ON BUDGET', IFF(l.a > l.hi, 'FAVORABLE', 'UNFAVORABLE')) AS vs_high_direction,
       CASE WHEN l.a < l.lo THEN 'below Low' WHEN l.a < l.ba THEN 'between Low and Base' WHEN l.a < l.hi THEN 'between Base and High' ELSE 'above High' END AS actual_position,
       (IFF(ROUND(ROUND(g.ng_a / 1000, 1) - ROUND(g.g_a / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(g.ng_a / 1000, 1) - ROUND(g.g_a / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(g.ng_a / 1000, 1) - ROUND(g.g_a / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS gap_display,
       l.line_label || ': actual ' || (IFF(l.a < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.a) / 1000, 1), 'FM999,999,990.0') || 'K') || '; Low ' || (IFF(l.lo < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.lo) / 1000, 1), 'FM999,999,990.0') || 'K') || ', Base ' || (IFF(l.ba < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.ba) / 1000, 1), 'FM999,999,990.0') || 'K') || ', High ' || (IFF(l.hi < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(l.hi) / 1000, 1), 'FM999,999,990.0') || 'K') || '. Actual vs Low ' || (IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.lo / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.lo / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.lo / 1000, 1), 1)), 'FM999,999,990.0') || 'K') || ' (' || IFF(ROUND(l.a - l.lo, 2) = 0, 'ON BUDGET', IFF(l.a > l.lo, 'FAVORABLE', 'UNFAVORABLE')) || '), vs Base ' || (IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.ba / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.ba / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.ba / 1000, 1), 1)), 'FM999,999,990.0') || 'K') || ' (' || IFF(ROUND(l.a - l.ba, 2) = 0, 'ON BUDGET', IFF(l.a > l.ba, 'FAVORABLE', 'UNFAVORABLE')) || '), vs High ' || (IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.hi / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.hi / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(l.a / 1000, 1) - ROUND(l.hi / 1000, 1), 1)), 'FM999,999,990.0') || 'K') || ' (' || IFF(ROUND(l.a - l.hi, 2) = 0, 'ON BUDGET', IFF(l.a > l.hi, 'FAVORABLE', 'UNFAVORABLE')) || '). Actual lands ' || CASE WHEN l.a < l.lo THEN 'below Low' WHEN l.a < l.ba THEN 'between Low and Base' WHEN l.a < l.hi THEN 'between Base and High' ELSE 'above High' END || '. Gap, non-GAAP minus GAAP operating income: ' || (IFF(ROUND(ROUND(g.ng_a / 1000, 1) - ROUND(g.g_a / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(g.ng_a / 1000, 1) - ROUND(g.g_a / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(g.ng_a / 1000, 1) - ROUND(g.g_a / 1000, 1), 1)), 'FM999,999,990.0') || 'K') || '.' AS comparison_display,
       l.a AS actual_usd, l.lo AS low_usd, l.ba AS base_usd, l.hi AS high_usd, g.ng_a - g.g_a AS gap_usd
FROM l CROSS JOIN g;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_BUDGET_CASES TO ROLE FPA_VIEWER;

-- >>> ANSWER VIEWS (file 39; built by scripts/build_answer_layer.py): one precomputed view per verified question, keyed by the columns you filter on.
CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_OI_QUARTER AS
WITH p AS (SELECT basis, version, fiscal_year, fiscal_quarter, pnl_line, line_group, favorable_when, amount_usd AS amt,
              IFF(line_group <> 'OTHER', signed_amount, 0) AS op, IFF(line_group = 'REVENUE', amount_usd, 0) AS rev, IFF(line_group = 'REVENUE', basis, NULL) AS rev_key,
              IFF(pnl_line = 'Product revenue', amount_usd, 0) AS prod, IFF(pnl_line = 'Product revenue', basis, NULL) AS prod_key
       FROM FPA_LAB.PLAN.FCT_PNL),
s AS (SELECT fiscal_year, fiscal_quarter, basis, SUM(IFF(version = 'ACTUAL', op, 0)) AS a, SUM(IFF(version = 'BUDGET_FY2027', op, 0)) AS b, SUM(IFF(version = 'ACTUAL', rev, 0)) AS ar, SUM(IFF(version = 'BUDGET_FY2027', rev, 0)) AS br
       FROM p WHERE version IN ('ACTUAL', 'BUDGET_FY2027') AND fiscal_year = 2027 GROUP BY fiscal_year, fiscal_quarter, basis)
SELECT fiscal_year, fiscal_quarter, basis, a AS actual_operating_income_usd, b AS budget_operating_income_usd, a - b AS variance_usd, (a - b) / ABS(NULLIF(b, 0)) AS variance_pct,
       a / NULLIF(ar, 0) AS actual_operating_margin, b / NULLIF(br, 0) AS budget_operating_margin, IFF(a - b > 0, 'FAVORABLE', IFF(a - b < 0, 'UNFAVORABLE', 'ON BUDGET')) AS variance_direction,
       (IFF(a < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(a) / 1000, 1), 'FM999,999,990.0') || 'K') AS actual_operating_income_display, (IFF(b < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(b) / 1000, 1), 'FM999,999,990.0') || 'K') AS budget_operating_income_display, (IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS variance_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_OI_QUARTER TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_OI_YEAR AS
WITH p AS (SELECT basis, version, fiscal_year, fiscal_quarter, pnl_line, line_group, favorable_when, amount_usd AS amt,
              IFF(line_group <> 'OTHER', signed_amount, 0) AS op, IFF(line_group = 'REVENUE', amount_usd, 0) AS rev, IFF(line_group = 'REVENUE', basis, NULL) AS rev_key,
              IFF(pnl_line = 'Product revenue', amount_usd, 0) AS prod, IFF(pnl_line = 'Product revenue', basis, NULL) AS prod_key
       FROM FPA_LAB.PLAN.FCT_PNL),
s AS (SELECT fiscal_year, basis, SUM(IFF(version = 'ACTUAL', op, 0)) AS a, SUM(IFF(version = 'BUDGET_FY2027', op, 0)) AS b, SUM(IFF(version = 'ACTUAL', rev, 0)) AS ar, SUM(IFF(version = 'BUDGET_FY2027', rev, 0)) AS br
       FROM p WHERE version IN ('ACTUAL', 'BUDGET_FY2027') AND fiscal_year = 2027 GROUP BY fiscal_year, basis)
SELECT fiscal_year, basis, a AS actual_operating_income_usd, b AS budget_operating_income_usd, a - b AS variance_usd, (a - b) / ABS(NULLIF(b, 0)) AS variance_pct,
       a / NULLIF(ar, 0) AS actual_operating_margin, b / NULLIF(br, 0) AS budget_operating_margin, IFF(a - b > 0, 'FAVORABLE', IFF(a - b < 0, 'UNFAVORABLE', 'ON BUDGET')) AS variance_direction,
       (IFF(a < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(a) / 1000, 1), 'FM999,999,990.0') || 'K') AS actual_operating_income_display, (IFF(b < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(b) / 1000, 1), 'FM999,999,990.0') || 'K') AS budget_operating_income_display, (IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS variance_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_OI_YEAR TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_REVENUE_YEAR AS
WITH p AS (SELECT basis, version, fiscal_year, fiscal_quarter, pnl_line, line_group, favorable_when, amount_usd AS amt,
              IFF(line_group <> 'OTHER', signed_amount, 0) AS op, IFF(line_group = 'REVENUE', amount_usd, 0) AS rev, IFF(line_group = 'REVENUE', basis, NULL) AS rev_key,
              IFF(pnl_line = 'Product revenue', amount_usd, 0) AS prod, IFF(pnl_line = 'Product revenue', basis, NULL) AS prod_key
       FROM FPA_LAB.PLAN.FCT_PNL),
s AS (SELECT fiscal_year, SUM(IFF(version = 'ACTUAL', rev, 0)) / NULLIF(COUNT(DISTINCT IFF(version = 'ACTUAL', rev_key, NULL)), 0) AS a,
              SUM(IFF(version = 'BUDGET_FY2027', rev, 0)) / NULLIF(COUNT(DISTINCT IFF(version = 'BUDGET_FY2027', rev_key, NULL)), 0) AS b
       FROM p WHERE version IN ('ACTUAL', 'BUDGET_FY2027') AND fiscal_year = 2027 GROUP BY fiscal_year)
SELECT fiscal_year, a AS actual_revenue_usd, b AS budget_revenue_usd, a - b AS variance_usd, (a - b) / ABS(NULLIF(b, 0)) AS variance_pct, IFF(a - b > 0, 'FAVORABLE', IFF(a - b < 0, 'UNFAVORABLE', 'ON BUDGET')) AS variance_direction,
       (IFF(a < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(a) / 1000, 1), 'FM999,999,990.0') || 'K') AS actual_revenue_display, (IFF(b < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(b) / 1000, 1), 'FM999,999,990.0') || 'K') AS budget_revenue_display, (IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS variance_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_REVENUE_YEAR TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_BRIDGE_QUARTER AS
SELECT fiscal_year, fiscal_quarter, measure, step_order, step_label, SUM(amount_usd) AS amount_usd, (IFF(SUM(amount_usd) < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(SUM(amount_usd)) / 1000, 1), 'FM999,999,990.0') || 'K') AS amount_display
FROM FPA_LAB.PLAN.PNL_RECON WHERE version = 'ACTUAL'
GROUP BY fiscal_year, fiscal_quarter, measure, step_order, step_label;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_BRIDGE_QUARTER TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_LINE_VARIANCE_QUARTER AS
WITH p AS (SELECT basis, version, fiscal_year, fiscal_quarter, pnl_line, line_group, favorable_when, amount_usd AS amt,
              IFF(line_group <> 'OTHER', signed_amount, 0) AS op, IFF(line_group = 'REVENUE', amount_usd, 0) AS rev, IFF(line_group = 'REVENUE', basis, NULL) AS rev_key,
              IFF(pnl_line = 'Product revenue', amount_usd, 0) AS prod, IFF(pnl_line = 'Product revenue', basis, NULL) AS prod_key
       FROM FPA_LAB.PLAN.FCT_PNL),
s AS (SELECT fiscal_year, fiscal_quarter, basis, pnl_line, MIN(favorable_when) AS fw, SUM(IFF(version = 'ACTUAL', op, 0)) AS ao, SUM(IFF(version = 'BUDGET_FY2027', op, 0)) AS bo,
              SUM(IFF(version = 'ACTUAL', amt, 0)) AS aa, SUM(IFF(version = 'BUDGET_FY2027', amt, 0)) AS ba
       FROM p WHERE fiscal_year = 2027 AND line_group <> 'OTHER' AND version IN ('ACTUAL', 'BUDGET_FY2027') GROUP BY fiscal_year, fiscal_quarter, basis, pnl_line)
SELECT fiscal_year, fiscal_quarter, basis, pnl_line, ao - bo AS variance_to_income_usd, IFF(ROUND(aa - ba, 2) = 0, 'ON BUDGET', IFF((fw = 'ACTUAL_ABOVE_PLAN') = (aa > ba), 'FAVORABLE', 'UNFAVORABLE')) AS variance_direction, (IFF(ROUND(ROUND(ao / 1000, 1) - ROUND(bo / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(ao / 1000, 1) - ROUND(bo / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(ao / 1000, 1) - ROUND(bo / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS variance_display, (IFF(aa < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(aa) / 1000, 1), 'FM999,999,990.0') || 'K') AS actual_display, (IFF(ba < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(ba) / 1000, 1), 'FM999,999,990.0') || 'K') AS budget_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_LINE_VARIANCE_QUARTER TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_ADJ_VARIANCE_QUARTER AS
WITH s AS (SELECT fiscal_year, fiscal_quarter, adj_type, MIN(favorable_when) AS fw, SUM(IFF(version = 'ACTUAL', amount_usd, 0)) AS a, SUM(IFF(version = 'BUDGET_FY2027', amount_usd, 0)) AS b
       FROM FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT WHERE fiscal_year = 2027 AND version IN ('ACTUAL', 'BUDGET_FY2027') GROUP BY fiscal_year, fiscal_quarter, adj_type)
SELECT fiscal_year, fiscal_quarter, adj_type, a AS actual_usd, b AS budget_usd, a - b AS variance_usd,
       IFF(IFF(ROUND(a - b, 2) = 0, 'ON BUDGET', IFF((fw = 'ACTUAL_ABOVE_PLAN') = (a > b), 'FAVORABLE', 'UNFAVORABLE')) = 'UNFAVORABLE', 'UNFAVORABLE to GAAP income (charge above budget)', IFF(IFF(ROUND(a - b, 2) = 0, 'ON BUDGET', IFF((fw = 'ACTUAL_ABOVE_PLAN') = (a > b), 'FAVORABLE', 'UNFAVORABLE')) = 'FAVORABLE', 'FAVORABLE to GAAP income (charge below budget)', 'ON BUDGET')) AS variance_direction,
       (IFF(a < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(a) / 1000, 1), 'FM999,999,990.0') || 'K') AS actual_display, (IFF(b < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(b) / 1000, 1), 'FM999,999,990.0') || 'K') AS budget_display, (IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(a / 1000, 1) - ROUND(b / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS variance_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_ADJ_VARIANCE_QUARTER TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_FORECAST_REVENUE_YEAR AS
WITH p AS (SELECT basis, version, fiscal_year, fiscal_quarter, pnl_line, line_group, favorable_when, amount_usd AS amt,
              IFF(line_group <> 'OTHER', signed_amount, 0) AS op, IFF(line_group = 'REVENUE', amount_usd, 0) AS rev, IFF(line_group = 'REVENUE', basis, NULL) AS rev_key,
              IFF(pnl_line = 'Product revenue', amount_usd, 0) AS prod, IFF(pnl_line = 'Product revenue', basis, NULL) AS prod_key
       FROM FPA_LAB.PLAN.FCT_PNL),
s AS (SELECT fiscal_year, SUM(prod) / NULLIF(COUNT(DISTINCT prod_key), 0) AS pr, SUM(rev) / NULLIF(COUNT(DISTINCT rev_key), 0) AS tr FROM p WHERE version = 'FORECAST_BASE' GROUP BY fiscal_year)
SELECT fiscal_year, pr AS product_revenue_usd, tr AS total_revenue_usd, (IFF(pr < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(pr) / 1000, 1), 'FM999,999,990.0') || 'K') AS product_revenue_display, (IFF(tr < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(tr) / 1000, 1), 'FM999,999,990.0') || 'K') AS total_revenue_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_FORECAST_REVENUE_YEAR TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_ACCOUNT_VARIANCE_QUARTER AS
SELECT fiscal_year, fiscal_quarter, account_id, account_name, account_type, favorable_when, SUM(actual_usd) AS actual_usd, SUM(plan_usd) AS plan_usd, MAX(direction) AS direction,
       (IFF(SUM(actual_usd) < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(SUM(actual_usd)) / 1000, 1), 'FM999,999,990.0') || 'K') AS actual_display, (IFF(SUM(plan_usd) < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(SUM(plan_usd)) / 1000, 1), 'FM999,999,990.0') || 'K') AS plan_display, (IFF(ROUND(ROUND(SUM(actual_usd) / 1000, 1) - ROUND(SUM(plan_usd) / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(SUM(actual_usd) / 1000, 1) - ROUND(SUM(plan_usd) / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(SUM(actual_usd) / 1000, 1) - ROUND(SUM(plan_usd) / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS actual_minus_plan_display
FROM FPA_LAB.PLAN.V_ACCOUNT_VARIANCE
GROUP BY fiscal_year, fiscal_quarter, account_id, account_name, account_type, favorable_when;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_ACCOUNT_VARIANCE_QUARTER TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_CLOUD_SPEND_QUARTER AS
WITH s AS (SELECT fiscal_year, fiscal_quarter, vendor, category, SUM(amount_usd) AS spend FROM FPA_LAB.FIN.V_CLOUD_SPEND_SV GROUP BY fiscal_year, fiscal_quarter, vendor, category),
t AS (SELECT fiscal_year, fiscal_quarter, vendor, category, spend, SUM(spend) OVER (PARTITION BY fiscal_year, fiscal_quarter) AS qt, MAX(fiscal_year * 10 + fiscal_quarter) OVER () AS latest FROM s)
SELECT fiscal_year, fiscal_quarter, vendor, category, (fiscal_year * 10 + fiscal_quarter = latest) AS is_last_quarter, spend AS spend_usd,
       ('$' || TO_VARCHAR(ROUND(spend / 1000, 1), 'FM999,999,990.0') || 'K') AS spend_display, spend / NULLIF(qt, 0) AS share_of_quarter,
       ('$' || TO_VARCHAR(ROUND(qt / 1000, 1), 'FM999,999,990.0') || 'K') AS quarter_total_display
FROM t;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_CLOUD_SPEND_QUARTER TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE AS
WITH p AS (SELECT basis, version, fiscal_year, fiscal_quarter, pnl_line, line_group, favorable_when, amount_usd AS amt,
              IFF(line_group <> 'OTHER', signed_amount, 0) AS op, IFF(line_group = 'REVENUE', amount_usd, 0) AS rev, IFF(line_group = 'REVENUE', basis, NULL) AS rev_key,
              IFF(pnl_line = 'Product revenue', amount_usd, 0) AS prod, IFF(pnl_line = 'Product revenue', basis, NULL) AS prod_key
       FROM FPA_LAB.PLAN.FCT_PNL),
s AS (SELECT fiscal_year, basis, SUM(IFF(version = 'FCST_Q2_FY2027', op, 0)) AS a2, SUM(IFF(version = 'FCST_Q3_FY2027', op, 0)) AS a3, SUM(IFF(version = 'FCST_Q2_FY2027', rev, 0)) AS r2, SUM(IFF(version = 'FCST_Q3_FY2027', rev, 0)) AS r3
       FROM p WHERE fiscal_year = 2027 AND version IN ('FCST_Q2_FY2027', 'FCST_Q3_FY2027') GROUP BY fiscal_year, basis)
SELECT fiscal_year, basis, a2 AS forecast_q2_close_operating_income_usd, a3 AS forecast_q3_close_operating_income_usd, a3 - a2 AS change_usd, r2 AS forecast_q2_close_revenue_usd, r3 AS forecast_q3_close_revenue_usd,
       IFF(a3 - a2 > 0, 'FAVORABLE', IFF(a3 - a2 < 0, 'UNFAVORABLE', 'UNCHANGED')) AS change_direction, (IFF(a2 < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(a2) / 1000, 1), 'FM999,999,990.0') || 'K') AS forecast_q2_close_operating_income_display, (IFF(a3 < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(a3) / 1000, 1), 'FM999,999,990.0') || 'K') AS forecast_q3_close_operating_income_display, (IFF(ROUND(ROUND(a3 / 1000, 1) - ROUND(a2 / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(a3 / 1000, 1) - ROUND(a2 / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(a3 / 1000, 1) - ROUND(a2 / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS change_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE_LINE AS
WITH p AS (SELECT basis, version, fiscal_year, fiscal_quarter, pnl_line, line_group, favorable_when, amount_usd AS amt,
              IFF(line_group <> 'OTHER', signed_amount, 0) AS op, IFF(line_group = 'REVENUE', amount_usd, 0) AS rev, IFF(line_group = 'REVENUE', basis, NULL) AS rev_key,
              IFF(pnl_line = 'Product revenue', amount_usd, 0) AS prod, IFF(pnl_line = 'Product revenue', basis, NULL) AS prod_key
       FROM FPA_LAB.PLAN.FCT_PNL),
s AS (SELECT fiscal_year, basis, pnl_line, MIN(favorable_when) AS fw, SUM(IFF(version = 'FCST_Q2_FY2027', op, 0)) AS o2, SUM(IFF(version = 'FCST_Q3_FY2027', op, 0)) AS o3,
              SUM(IFF(version = 'FCST_Q2_FY2027', amt, 0)) AS m2, SUM(IFF(version = 'FCST_Q3_FY2027', amt, 0)) AS m3
       FROM p WHERE fiscal_year = 2027 AND line_group <> 'OTHER' AND version IN ('FCST_Q2_FY2027', 'FCST_Q3_FY2027') GROUP BY fiscal_year, basis, pnl_line)
SELECT fiscal_year, basis, pnl_line, o2 AS forecast_q2_close_usd, o3 AS forecast_q3_close_usd, o3 - o2 AS change_effect_on_income_usd, IFF(ROUND(m3 - m2, 2) = 0, 'UNCHANGED', IFF((fw = 'ACTUAL_ABOVE_PLAN') = (m3 > m2), 'FAVORABLE', 'UNFAVORABLE')) AS change_direction, (IFF(ROUND(ROUND(o3 / 1000, 1) - ROUND(o2 / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(o3 / 1000, 1) - ROUND(o2 / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(o3 / 1000, 1) - ROUND(o2 / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS change_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE_LINE TO ROLE FPA_VIEWER;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE_ADJ AS
WITH s AS (SELECT fiscal_year, adj_type, SUM(IFF(version = 'FCST_Q2_FY2027', amount_usd, 0)) AS c2, SUM(IFF(version = 'FCST_Q3_FY2027', amount_usd, 0)) AS c3
       FROM FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT WHERE fiscal_year = 2027 AND version IN ('FCST_Q2_FY2027', 'FCST_Q3_FY2027') GROUP BY fiscal_year, adj_type)
SELECT fiscal_year, adj_type, c2 AS forecast_q2_close_usd, c3 AS forecast_q3_close_usd, c3 - c2 AS change_usd, (IFF(c2 < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(c2) / 1000, 1), 'FM999,999,990.0') || 'K') AS forecast_q2_close_display, (IFF(c3 < 0, '-', '') || '$' || TO_VARCHAR(ROUND(ABS(c3) / 1000, 1), 'FM999,999,990.0') || 'K') AS forecast_q3_close_display, (IFF(ROUND(ROUND(c3 / 1000, 1) - ROUND(c2 / 1000, 1), 1) > 0, '+', IFF(ROUND(ROUND(c3 / 1000, 1) - ROUND(c2 / 1000, 1), 1) < 0, '-', '')) || '$' || TO_VARCHAR(ABS(ROUND(ROUND(c3 / 1000, 1) - ROUND(c2 / 1000, 1), 1)), 'FM999,999,990.0') || 'K') AS change_display
FROM s;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE_ADJ TO ROLE FPA_VIEWER;
-- <<< ANSWER VIEWS

CREATE OR REPLACE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW
  TABLES (
    pnl AS FPA_LAB.PLAN.FCT_PNL
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('P&L', 'income statement')
      COMMENT = 'Monthly P&L by line on a GAAP or NON_GAAP basis. Versions: ACTUAL (Feb 2023 - Jan 2027); BUDGET_FY2027 (Base budget); BUDGET_FY2027_LOW and BUDGET_FY2027_HIGH (Low and High budget cases); FCST_Q2_FY2027 and FCST_Q3_FY2027 (FY2027 full-year forecast at the Q2 and Q3 close); FORECAST_BASE (FY2028 - FY2030). Synthetic',
    adj AS FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT
      PRIMARY KEY (version, period, adj_type, pnl_line)
      WITH SYNONYMS ('adjustments', 'non-GAAP adjustments', 'add-backs')
      COMMENT = 'Non-GAAP adjustments by type and P&L line: SBC-related charges, amortization of acquired intangibles, acquisition-related, restructuring, office impairment',
    rec AS FPA_LAB.PLAN.PNL_RECON
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('bridge', 'reconciliation', 'GAAP to non-GAAP bridge')
      COMMENT = 'GAAP to non-GAAP reconciliation in earnings-release format for product gross profit, operating income, net income and free cash flow',
    con AS FPA_LAB.PLAN.CONSUMPTION_MONTHLY
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('consumption', 'consumption credits')
      COMMENT = 'Monthly consumption (credits, storage TB, product revenue) by customer tier, edition, cloud and region (actuals)',
    cloud AS FPA_LAB.FIN.V_CLOUD_SPEND_SV
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('cloud spend', 'hosting cost', 'AWS Azure GCP spend', 'cloud bill')
      COMMENT = 'Monthly cloud infrastructure spend by vendor (AWS, AZURE, GCP) and billing category (top 10), with usage and unit rate; ties to hosting cost in the GL (accounts 5000-5030 and R&D cloud 6700). Synthetic. Needs file 32 (FIN schema) and sql/31_polish.sql',
    acct AS FPA_LAB.ADM.V_ACCOUNT_ATTR
      PRIMARY KEY (account_id)
      WITH SYNONYMS ('chart of accounts', 'account type', 'account attributes')
      COMMENT = 'Chart of accounts with the account attributes that drive direction and the non-GAAP basis: account_type (REVENUE, CONTRA_REVENUE, COGS, OPEX, OTHER_INCOME, OTHER_EXPENSE, TAX, ASSET, LIABILITY, EQUITY), normal_balance, favorable_when (ACTUAL_ABOVE_PLAN for revenue-type accounts, ACTUAL_BELOW_PLAN for expense-type accounts) and the non-GAAP tags. Synthetic',
    avar AS FPA_LAB.PLAN.V_ACCOUNT_VARIANCE
      PRIMARY KEY (fiscal_year, fiscal_quarter, account_id)
      WITH SYNONYMS ('account variance', 'variance by account')
      COMMENT = 'FY2027 actual vs Base budget by account and fiscal quarter, with the FAVORABLE / UNFAVORABLE / ON PLAN direction computed by the shared function from the account type. Revenue above plan is favorable; expense above plan is unfavorable. Synthetic',
    cases AS FPA_LAB.PLAN.V_BUDGET_CASES
      PRIMARY KEY (line_order)
      WITH SYNONYMS ('budget cases', 'low base high', 'actuals vs budget cases', 'case comparison')
      COMMENT = 'FY2027 actuals against the Low, Base and High budget cases: one row per line (Revenue, Non-GAAP operating income, GAAP operating income). Every amount and variance is a ready display string in $K (variance = rounded actual minus rounded case); copy the strings, do no arithmetic. gap_display is non-GAAP minus GAAP operating income. Synthetic',
    oi_q AS FPA_LAB.PLAN.V_ANS_OI_QUARTER
      PRIMARY KEY (fiscal_year, fiscal_quarter, basis)
      WITH SYNONYMS ('operating income variance by quarter')
      COMMENT = 'ANSWER TABLE: FY2027 operating income vs Base budget by fiscal quarter and basis (GAAP, NON_GAAP), with variance, %, margins, direction and $K displays. Use for a quarter or each quarter.',
    oi_fy AS FPA_LAB.PLAN.V_ANS_OI_YEAR
      PRIMARY KEY (fiscal_year, basis)
      WITH SYNONYMS ('operating income vs budget full year')
      COMMENT = 'ANSWER TABLE: full fiscal year FY2027 operating income and operating margin vs Base budget by basis, with variance, %, direction and $K displays.',
    rev_fy AS FPA_LAB.PLAN.V_ANS_REVENUE_YEAR
      PRIMARY KEY (fiscal_year)
      WITH SYNONYMS ('revenue vs budget')
      COMMENT = 'ANSWER TABLE: total revenue vs Base budget for the fiscal year, one row (revenue is the same on both bases).',
    bridge_q AS FPA_LAB.PLAN.V_ANS_BRIDGE_QUARTER
      PRIMARY KEY (fiscal_year, fiscal_quarter, measure, step_order)
      WITH SYNONYMS ('bridge by quarter', 'quarterly GAAP to non-GAAP bridge')
      COMMENT = 'ANSWER TABLE: actual GAAP to non-GAAP bridge by fiscal quarter and measure; one row per bridge step (1 = GAAP, 2-6 adjustments, 9 = non-GAAP).',
    line_q AS FPA_LAB.PLAN.V_ANS_LINE_VARIANCE_QUARTER
      PRIMARY KEY (fiscal_year, fiscal_quarter, basis, pnl_line)
      WITH SYNONYMS ('line variance', 'variance drivers')
      COMMENT = 'ANSWER TABLE: FY2027 variance to Base budget by P&L line (operating lines only), fiscal quarter and basis: effect on income, direction from the line type and $K displays. Use for which lines drove a quarter variance.',
    adj_q AS FPA_LAB.PLAN.V_ANS_ADJ_VARIANCE_QUARTER
      PRIMARY KEY (fiscal_year, fiscal_quarter, adj_type)
      WITH SYNONYMS ('adjustments vs budget', 'SBC vs budget')
      COMMENT = 'ANSWER TABLE: FY2027 non-GAAP adjustments (charges) vs Base budget by fiscal quarter and adj_type, with direction to GAAP income and $K displays.',
    fcst_fy AS FPA_LAB.PLAN.V_ANS_FORECAST_REVENUE_YEAR
      PRIMARY KEY (fiscal_year)
      WITH SYNONYMS ('forecast revenue', 'FY2028 forecast')
      COMMENT = 'ANSWER TABLE: base forecast (FORECAST_BASE) product revenue and total revenue by fiscal year FY2028-FY2030, with $K displays.',
    acct_q AS FPA_LAB.PLAN.V_ANS_ACCOUNT_VARIANCE_QUARTER
      PRIMARY KEY (fiscal_year, fiscal_quarter, account_id)
      WITH SYNONYMS ('account variance by quarter')
      COMMENT = 'ANSWER TABLE: FY2027 actual vs Base budget by account and fiscal quarter with the FAVORABLE / UNFAVORABLE / ON PLAN direction from the account type and $K displays.',
    cloud_q AS FPA_LAB.PLAN.V_ANS_CLOUD_SPEND_QUARTER
      PRIMARY KEY (fiscal_year, fiscal_quarter, vendor, category)
      WITH SYNONYMS ('cloud spend by quarter')
      COMMENT = 'ANSWER TABLE: cloud spend by fiscal quarter, vendor and category with share of the quarter and $K displays; is_last_quarter marks the latest quarter in the data.',
    fchg AS FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE
      PRIMARY KEY (fiscal_year, basis)
      WITH SYNONYMS ('forecast change since last quarter')
      COMMENT = 'ANSWER TABLE: change in the FY2027 full-year forecast from the Q2-close forecast (FCST_Q2_FY2027) to the Q3-close forecast (FCST_Q3_FY2027) by basis: operating income, revenue, direction and $K displays.',
    fchg_line AS FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE_LINE
      PRIMARY KEY (fiscal_year, basis, pnl_line)
      WITH SYNONYMS ('forecast change by line')
      COMMENT = 'ANSWER TABLE: change in the FY2027 full-year forecast between the Q2 close and the Q3 close by basis and P&L line (operating lines): effect on income, direction and $K display.',
    fchg_adj AS FPA_LAB.PLAN.V_ANS_FORECAST_CHANGE_ADJ
      PRIMARY KEY (fiscal_year, adj_type)
      WITH SYNONYMS ('forecast adjustment change')
      COMMENT = 'ANSWER TABLE: change in forecast non-GAAP adjustments (FY2027) between the Q2-close and Q3-close forecasts by adj_type, with $K displays.',
    kpi AS FPA_LAB.PLAN.KPI_ANNUAL
      PRIMARY KEY (version, fiscal_year)
      WITH SYNONYMS ('KPIs', 'RPO', 'NRR')
      COMMENT = 'Year-end KPIs: NRR, customers over 1M USD trailing-12-month product revenue, G2000 customers (fictional), RPO, cRPO, deferred revenue'
  )
  RELATIONSHIPS (
    avar_to_acct AS avar (account_id) REFERENCES acct
  )
  FACTS (
    pnl.amount AS amount_usd COMMENT = 'Amount in US dollars (USD), not thousands or millions; revenue and costs are both positive numbers',
    pnl.signed AS signed_amount COMMENT = 'Signed amount in US dollars (USD), not thousands or millions; revenue positive, costs negative',
    pnl.revenue_amount AS IFF(line_group = 'REVENUE', amount_usd, 0) COMMENT = 'Revenue amount in US dollars (USD), not thousands or millions',
    pnl.product_revenue_amount AS IFF(pnl_line = 'Product revenue', amount_usd, 0) COMMENT = 'Product revenue amount in US dollars (USD), not thousands or millions',
    pnl.revenue_basis_key AS IFF(line_group = 'REVENUE', basis, NULL) COMMENT = 'Basis of a revenue row; used so that revenue metrics count each revenue row once even though every row exists on both GAAP and NON_GAAP bases',
    pnl.product_revenue_basis_key AS IFF(pnl_line = 'Product revenue', basis, NULL) COMMENT = 'Basis of a product revenue row; used so that product revenue counts each row once',
    pnl.product_cost_amount AS IFF(pnl_line = 'Cost of product revenue', amount_usd, 0) COMMENT = 'Cost of product revenue amount in US dollars (USD), not thousands or millions',
    pnl.cogs_amount AS IFF(line_group = 'COST_OF_REVENUE', amount_usd, 0) COMMENT = 'Cost of revenue amount in US dollars (USD), not thousands or millions',
    pnl.opex_amount AS IFF(line_group = 'OPEX', amount_usd, 0) COMMENT = 'Operating expense amount in US dollars (USD), not thousands or millions',
    pnl.operating_amount AS IFF(line_group <> 'OTHER', signed_amount, 0) COMMENT = 'Signed operating amount in US dollars (USD), not thousands or millions',
    adj.adjustment_amount AS amount_usd COMMENT = 'Adjustment amount in US dollars (USD), not thousands or millions',
    rec.recon_amount AS amount_usd COMMENT = 'Reconciliation amount in US dollars (USD), not thousands or millions',
    con.credits AS compute_credits COMMENT = 'Compute credits consumed in the month (a credit is the unit of compute billing)',
    con.storage AS storage_tb COMMENT = 'Average terabytes stored in the month; a balance, not a flow',
    con.product_rev AS product_rev_usd COMMENT = 'Product revenue in US dollars (USD), not thousands or millions',
    con.compute_rev AS compute_rev_usd COMMENT = 'Compute revenue in US dollars (USD), not thousands or millions',
    con.ai_rev AS ai_rev_usd COMMENT = 'AI services revenue in US dollars (USD), not thousands or millions',
    con.customers AS active_customers COMMENT = 'Customers with consumption in the month for the row segment',
    cloud.amount AS amount_usd COMMENT = 'Cloud spend in US dollars (USD), not thousands or millions',
    cloud.usage AS usage_qty COMMENT = 'Usage quantity in the row usage_unit (instance-hours, GB-hours, TB-months, GPU-hours ...); never add across different units',
    avar.actual AS actual_usd COMMENT = 'Actual amount in US dollars (USD), not thousands or millions',
    avar.plan AS plan_usd COMMENT = 'Base budget amount in US dollars (USD), not thousands or millions',
    kpi.nrr_value AS nrr COMMENT = 'Net revenue retention as a ratio (1.227 = 122.7%): this year product revenue of last year capacity customers over their last-year revenue',
    kpi.rpo_value AS rpo_usd COMMENT = 'RPO in US dollars (USD), not thousands or millions',
    kpi.crpo_value AS crpo_usd COMMENT = 'Current RPO in US dollars (USD), not thousands or millions',
    kpi.c1m_value AS customers_1m COMMENT = 'Capacity customers with trailing-12-month product revenue over 1M USD at year end',
    oi_q.actual_operating_income_usd AS actual_operating_income_usd COMMENT = 'Actual operating income in USD',
    oi_q.budget_operating_income_usd AS budget_operating_income_usd COMMENT = 'Base budget operating income in USD',
    oi_q.variance_usd AS variance_usd COMMENT = 'Actual minus Base budget in USD',
    oi_q.variance_pct AS variance_pct COMMENT = 'Variance as a decimal of the absolute budget',
    oi_q.actual_operating_margin AS actual_operating_margin COMMENT = 'Actual operating margin as a decimal',
    oi_q.budget_operating_margin AS budget_operating_margin COMMENT = 'Budget operating margin as a decimal',
    oi_fy.actual_operating_income_usd AS actual_operating_income_usd COMMENT = 'Actual operating income in USD',
    oi_fy.budget_operating_income_usd AS budget_operating_income_usd COMMENT = 'Base budget operating income in USD',
    oi_fy.variance_usd AS variance_usd COMMENT = 'Actual minus Base budget in USD',
    oi_fy.variance_pct AS variance_pct COMMENT = 'Variance as a decimal of the absolute budget',
    oi_fy.actual_operating_margin AS actual_operating_margin COMMENT = 'Actual operating margin as a decimal',
    oi_fy.budget_operating_margin AS budget_operating_margin COMMENT = 'Budget operating margin as a decimal',
    rev_fy.actual_revenue_usd AS actual_revenue_usd COMMENT = 'Actual total revenue in USD',
    rev_fy.budget_revenue_usd AS budget_revenue_usd COMMENT = 'Base budget total revenue in USD',
    rev_fy.variance_usd AS variance_usd COMMENT = 'Actual minus budget in USD',
    rev_fy.variance_pct AS variance_pct COMMENT = 'Variance as a decimal of budget',
    bridge_q.amount_usd AS amount_usd COMMENT = 'Amount in USD',
    line_q.variance_to_income_usd AS variance_to_income_usd COMMENT = 'Effect of the line variance on operating income in USD (positive helps income)',
    adj_q.actual_usd AS actual_usd COMMENT = 'Actual charge in USD',
    adj_q.budget_usd AS budget_usd COMMENT = 'Budget charge in USD',
    adj_q.variance_usd AS variance_usd COMMENT = 'Actual minus budget in USD',
    fcst_fy.product_revenue_usd AS product_revenue_usd COMMENT = 'Forecast product revenue in USD',
    fcst_fy.total_revenue_usd AS total_revenue_usd COMMENT = 'Forecast total revenue in USD',
    acct_q.actual_usd AS actual_usd COMMENT = 'Actual in USD',
    acct_q.plan_usd AS plan_usd COMMENT = 'Base budget in USD',
    cloud_q.spend_usd AS spend_usd COMMENT = 'Spend in USD',
    cloud_q.share_of_quarter AS share_of_quarter COMMENT = 'Share of the quarter total as a decimal',
    fchg.forecast_q2_close_operating_income_usd AS forecast_q2_close_operating_income_usd COMMENT = 'Q2-close forecast operating income in USD',
    fchg.forecast_q3_close_operating_income_usd AS forecast_q3_close_operating_income_usd COMMENT = 'Q3-close forecast operating income in USD',
    fchg.change_usd AS change_usd COMMENT = 'Q3-close minus Q2-close operating income in USD',
    fchg.forecast_q2_close_revenue_usd AS forecast_q2_close_revenue_usd COMMENT = 'Q2-close forecast revenue in USD',
    fchg.forecast_q3_close_revenue_usd AS forecast_q3_close_revenue_usd COMMENT = 'Q3-close forecast revenue in USD',
    fchg_line.forecast_q2_close_usd AS forecast_q2_close_usd COMMENT = 'Q2-close signed amount in USD',
    fchg_line.forecast_q3_close_usd AS forecast_q3_close_usd COMMENT = 'Q3-close signed amount in USD',
    fchg_line.change_effect_on_income_usd AS change_effect_on_income_usd COMMENT = 'Effect of the change on operating income in USD',
    fchg_adj.forecast_q2_close_usd AS forecast_q2_close_usd COMMENT = 'Q2-close forecast charge in USD',
    fchg_adj.forecast_q3_close_usd AS forecast_q3_close_usd COMMENT = 'Q3-close forecast charge in USD',
    fchg_adj.change_usd AS change_usd COMMENT = 'Q3-close minus Q2-close in USD'
  )
  DIMENSIONS (
    pnl.version      AS version      WITH SYNONYMS = ('scenario', 'actual or budget', 'budget case', 'forecast version') COMMENT = 'ACTUAL; BUDGET_FY2027 (Base budget); BUDGET_FY2027_LOW and BUDGET_FY2027_HIGH (FY2027 budget cases); FCST_Q2_FY2027 (forecast taken at the Q2 close: actuals Feb-Jul 2026 + forecast Aug 2026-Jan 2027) and FCST_Q3_FY2027 (forecast at the Q3 close: actuals Feb-Oct 2026 + forecast Nov 2026-Jan 2027); FORECAST_BASE (FY2028-FY2030 base forecast)' SAMPLE_VALUES ('ACTUAL', 'BUDGET_FY2027', 'BUDGET_FY2027_LOW', 'BUDGET_FY2027_HIGH', 'FCST_Q2_FY2027', 'FCST_Q3_FY2027', 'FORECAST_BASE') IS_ENUM,
    pnl.basis        AS basis        WITH SYNONYMS = ('GAAP or non-GAAP') COMMENT = 'GAAP or NON_GAAP (non-GAAP excludes the adjustment types)' SAMPLE_VALUES ('GAAP', 'NON_GAAP') IS_ENUM,
    pnl.period       AS period       COMMENT = 'First day of the month',
    pnl.fiscal_year  AS fiscal_year  WITH SYNONYMS = ('FY') COMMENT = 'Fiscal year ends Jan 31: FY2027 = Feb 2026 - Jan 2027',
    pnl.fiscal_quarter AS fiscal_quarter WITH SYNONYMS = ('FQ') COMMENT = 'Fiscal quarter 1-4: Q1 = Feb-Apr, Q2 = May-Jul, Q3 = Aug-Oct, Q4 = Nov-Jan',
    pnl.pnl_line     AS pnl_line     WITH SYNONYMS = ('P&L line') COMMENT = 'Product revenue, Professional services revenue, Cost of product revenue, Cost of professional services, Sales and marketing, Research and development, General and administrative, Interest income, Income taxes',
    pnl.is_actual LABELS = (FILTER) AS version = 'ACTUAL' COMMENT = 'Filter: actual results only (version ACTUAL)',
    pnl.is_base_budget LABELS = (FILTER) AS version = 'BUDGET_FY2027' COMMENT = 'Filter: the Base FY2027 budget only (budget with no case named means Base)',
    pnl.is_latest_forecast LABELS = (FILTER) AS version = 'FCST_Q3_FY2027' COMMENT = 'Filter: the latest FY2027 full-year forecast, taken at the Q3 close',
    pnl.is_operating_line LABELS = (FILTER) AS line_group <> 'OTHER' COMMENT = 'Filter: lines inside operating income (excludes interest income and income taxes)',
    pnl.line_group   AS line_group   COMMENT = 'REVENUE, COST_OF_REVENUE, OPEX or OTHER' SAMPLE_VALUES ('REVENUE', 'COST_OF_REVENUE', 'OPEX', 'OTHER') IS_ENUM,
    pnl.favorable_when AS favorable_when WITH SYNONYMS = ('direction rule', 'favorable direction') COMMENT = 'From the account type: ACTUAL_ABOVE_PLAN (revenue-type lines: above plan is FAVORABLE) or ACTUAL_BELOW_PLAN (expense-type lines: above plan is UNFAVORABLE)',
    adj.favorable_when AS favorable_when COMMENT = 'ACTUAL_BELOW_PLAN for adjustment charges (expense accounts): a charge above plan is UNFAVORABLE',
    acct.account_id  AS account_id   COMMENT = 'Chart of accounts id',
    acct.account_name AS account_name COMMENT = 'Account name' WITH CORTEX SEARCH SERVICE FPA_LAB.AI.FPA_ACCOUNT_NAME_SEARCH,
    acct.account_type AS account_type COMMENT = 'REVENUE, CONTRA_REVENUE, COGS, OPEX, OTHER_INCOME, OTHER_EXPENSE, TAX, ASSET, LIABILITY or EQUITY' SAMPLE_VALUES ('REVENUE', 'COGS', 'OPEX', 'OTHER_INCOME', 'TAX'),
    acct.normal_balance AS normal_balance COMMENT = 'DEBIT or CREDIT',
    acct.favorable_when AS favorable_when COMMENT = 'ACTUAL_ABOVE_PLAN (revenue-type) or ACTUAL_BELOW_PLAN (expense-type)',
    acct.is_non_gaap_adjustment LABELS = (FILTER) AS non_gaap_adjustment = 'Y' COMMENT = 'Filter: accounts tagged as non-GAAP adjustments',
    acct.non_gaap_adjustment AS non_gaap_adjustment COMMENT = 'Y when the account is a non-GAAP adjustment (tag on the account), else N',
    acct.non_gaap_category AS non_gaap_category COMMENT = 'Non-GAAP category tag: SBC, Amortization of acquired intangibles, Acquisition-related, Restructuring or Other',
    avar.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (ends Jan 31)',
    avar.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4 (Q3 = Aug-Oct)',
    avar.account_id  AS account_id   COMMENT = 'Chart of accounts id',
    avar.account_name AS account_name COMMENT = 'Account name' WITH CORTEX SEARCH SERVICE FPA_LAB.AI.FPA_ACCOUNT_NAME_SEARCH,
    avar.account_type AS account_type COMMENT = 'Account type that sets the direction',
    avar.favorable_when AS favorable_when COMMENT = 'ACTUAL_ABOVE_PLAN or ACTUAL_BELOW_PLAN',
    avar.direction   AS direction    WITH SYNONYMS = ('favorable or unfavorable') COMMENT = 'FAVORABLE, UNFAVORABLE or ON PLAN, from the account type via the shared function',
    adj.version      AS version      COMMENT = 'ACTUAL; BUDGET_FY2027 (Base budget); BUDGET_FY2027_LOW and BUDGET_FY2027_HIGH (FY2027 budget cases); FCST_Q2_FY2027 (forecast taken at the Q2 close: actuals Feb-Jul 2026 + forecast Aug 2026-Jan 2027) and FCST_Q3_FY2027 (forecast at the Q3 close: actuals Feb-Oct 2026 + forecast Nov 2026-Jan 2027); FORECAST_BASE (FY2028-FY2030 base forecast)' SAMPLE_VALUES ('ACTUAL', 'BUDGET_FY2027', 'BUDGET_FY2027_LOW', 'BUDGET_FY2027_HIGH', 'FCST_Q2_FY2027', 'FCST_Q3_FY2027', 'FORECAST_BASE') IS_ENUM,
    adj.period       AS period       COMMENT = 'First day of the month',
    adj.fiscal_year  AS fiscal_year  COMMENT = 'Fiscal year (ends Jan 31)',
    adj.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    adj.adj_type     AS adj_type     WITH SYNONYMS = ('adjustment', 'adjustment type') COMMENT = 'SBC_RELATED, AMORT_INTANGIBLES, ACQ_RELATED, RESTRUCTURING or OFFICE_IMPAIRMENT' SAMPLE_VALUES ('SBC_RELATED', 'AMORT_INTANGIBLES', 'ACQ_RELATED', 'RESTRUCTURING', 'OFFICE_IMPAIRMENT') IS_ENUM,
    adj.pnl_line     AS pnl_line     COMMENT = 'P&L line the adjustment is taken from',
    rec.version      AS version      COMMENT = 'ACTUAL; BUDGET_FY2027 (Base budget); BUDGET_FY2027_LOW and BUDGET_FY2027_HIGH (FY2027 budget cases); FCST_Q2_FY2027 (forecast taken at the Q2 close: actuals Feb-Jul 2026 + forecast Aug 2026-Jan 2027) and FCST_Q3_FY2027 (forecast at the Q3 close: actuals Feb-Oct 2026 + forecast Nov 2026-Jan 2027); FORECAST_BASE (FY2028-FY2030 base forecast)' SAMPLE_VALUES ('ACTUAL', 'BUDGET_FY2027', 'BUDGET_FY2027_LOW', 'BUDGET_FY2027_HIGH', 'FCST_Q2_FY2027', 'FCST_Q3_FY2027', 'FORECAST_BASE') IS_ENUM,
    rec.period       AS period       COMMENT = 'First day of the month',
    rec.fiscal_year  AS fiscal_year  COMMENT = 'Fiscal year (ends Jan 31)',
    rec.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4 (Q3 = Aug-Oct)',
    rec.measure      AS measure      COMMENT = 'PRODUCT_GROSS_PROFIT, OPERATING_INCOME, NET_INCOME or FREE_CASH_FLOW' SAMPLE_VALUES ('PRODUCT_GROSS_PROFIT', 'OPERATING_INCOME', 'NET_INCOME', 'FREE_CASH_FLOW') IS_ENUM,
    rec.step_order   AS step_order   COMMENT = '1 = GAAP starting point, 2-6 = adjustments, 9 = non-GAAP result',
    rec.step_label   AS step_label   COMMENT = 'Reconciliation line label as in the earnings release',
    rec.step_kind    AS step_kind    COMMENT = 'GAAP, ADJUSTMENT or NON_GAAP',
    rec.adj_type     AS adj_type     COMMENT = 'Adjustment type for ADJUSTMENT steps',
    con.period       AS period       COMMENT = 'Month of consumption',
    con.size_tier    AS size_tier    WITH SYNONYMS = ('customer size', 'tier') COMMENT = 'SMALL, MID or LARGE' SAMPLE_VALUES ('SMALL', 'MID', 'LARGE'),
    con.edition      AS edition      COMMENT = 'STANDARD, ENTERPRISE or BUSINESS_CRITICAL' SAMPLE_VALUES ('STANDARD', 'ENTERPRISE', 'BUSINESS_CRITICAL'),
    con.cloud        AS cloud        WITH SYNONYMS = ('hyperscaler') COMMENT = 'AWS, AZURE or GCP' SAMPLE_VALUES ('AWS', 'AZURE', 'GCP'),
    con.region       AS region       COMMENT = 'US, EU or APAC',
    con.billing_model AS billing_model COMMENT = 'CAPACITY (prepaid) or ON_DEMAND (billed in arrears)' SAMPLE_VALUES ('CAPACITY', 'ON_DEMAND'),
    cloud.period     AS period       COMMENT = 'First day of the month',
    cloud.fiscal_year AS fiscal_year COMMENT = 'Fiscal year ends Jan 31: FY2027 = Feb 2026 - Jan 2027',
    cloud.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4: Q1 = Feb-Apr, Q2 = May-Jul, Q3 = Aug-Oct, Q4 = Nov-Jan',
    cloud.vendor     AS vendor       WITH SYNONYMS = ('cloud provider') COMMENT = 'AWS, AZURE or GCP' SAMPLE_VALUES ('AWS', 'AZURE', 'GCP') IS_ENUM,
    cloud.category   AS category     WITH SYNONYMS = ('billing category', 'service category') COMMENT = 'Compute instances; Memory-optimized & cache instances; Managed databases & metadata; Networking & load balancing; Support plans & marketplace; Committed-use & reserved amortization; Object storage; Block storage; Data transfer & egress; GPU & AI accelerators',
    cloud.dept_id    AS dept_id      COMMENT = 'CORP for hosting in cost of revenue; RND for R&D cloud environments',
    cloud.pricing    AS pricing      COMMENT = 'ON_DEMAND or COMMITTED',
    cloud.usage_unit AS usage_unit   COMMENT = 'Unit of usage_qty for the category',
    cases.line_order AS line_order COMMENT = '1 = Revenue, 2 = Non-GAAP operating income, 3 = GAAP operating income',
    cases.line_label AS line_label COMMENT = 'Revenue (same on both bases), Non-GAAP operating income or GAAP operating income',
    cases.measure AS measure COMMENT = 'REVENUE or OPERATING_INCOME',
    cases.basis_scope AS basis_scope COMMENT = 'BOTH for revenue, NON_GAAP or GAAP for operating income',
    cases.actual_display AS actual_display COMMENT = 'FY2027 actual in $K, copy exactly',
    cases.low_display AS low_display COMMENT = 'Low budget case in $K, copy exactly',
    cases.base_display AS base_display COMMENT = 'Base budget case in $K, copy exactly',
    cases.high_display AS high_display COMMENT = 'High budget case in $K, copy exactly',
    cases.vs_low_display AS vs_low_display COMMENT = 'Actual minus the Low case in $K (rounded actual minus rounded case); + = actual above the case; copy exactly',
    cases.vs_base_display AS vs_base_display COMMENT = 'Actual minus the Base case in $K (rounded actual minus rounded case); copy exactly',
    cases.vs_high_display AS vs_high_display COMMENT = 'Actual minus the High case in $K (rounded actual minus rounded case); copy exactly',
    cases.vs_low_direction AS vs_low_direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON BUDGET versus the Low case',
    cases.vs_base_direction AS vs_base_direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON BUDGET versus the Base case',
    cases.vs_high_direction AS vs_high_direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON BUDGET versus the High case',
    cases.actual_position AS actual_position COMMENT = 'Where actual lands: below Low, between Low and Base, between Base and High, or above High',
    cases.gap_display AS gap_display COMMENT = 'Non-GAAP minus GAAP operating income gap for FY2027 actuals in $K (the same on every row); copy exactly',
    cases.comparison_display AS comparison_display COMMENT = 'One ready sentence for the line with the actual, Low, Base, High, all three variances with directions, the position and the gap; copy exactly',
    kpi.version      AS version      COMMENT = 'ACTUAL (reported year-end KPIs) or FORECAST_BASE (FY2028-FY2030 base forecast)' SAMPLE_VALUES ('ACTUAL', 'FORECAST_BASE') IS_ENUM,
    kpi.fiscal_year  AS fiscal_year  COMMENT = 'Fiscal year the KPI is measured at the end of (fiscal year ends Jan 31)',
    oi_q.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    oi_q.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    oi_q.basis AS basis COMMENT = 'GAAP or NON_GAAP',
    oi_fy.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    oi_fy.basis AS basis COMMENT = 'GAAP or NON_GAAP',
    rev_fy.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    bridge_q.fiscal_year AS fiscal_year COMMENT = 'Fiscal year',
    bridge_q.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    bridge_q.measure AS measure COMMENT = 'PRODUCT_GROSS_PROFIT, OPERATING_INCOME, NET_INCOME or FREE_CASH_FLOW',
    bridge_q.step_order AS step_order COMMENT = '1 = GAAP, 2-6 = adjustments, 9 = non-GAAP',
    line_q.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    line_q.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    line_q.basis AS basis COMMENT = 'GAAP or NON_GAAP',
    line_q.pnl_line AS pnl_line COMMENT = 'P&L line',
    adj_q.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    adj_q.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    adj_q.adj_type AS adj_type COMMENT = 'SBC_RELATED (SBC), AMORT_INTANGIBLES (amortization), ACQ_RELATED, RESTRUCTURING or OFFICE_IMPAIRMENT',
    fcst_fy.fiscal_year AS fiscal_year COMMENT = 'Fiscal year 2028-2030',
    acct_q.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    acct_q.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    acct_q.account_id AS account_id COMMENT = 'Account id',
    cloud_q.fiscal_year AS fiscal_year COMMENT = 'Fiscal year',
    cloud_q.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    cloud_q.vendor AS vendor COMMENT = 'AWS, AZURE or GCP',
    cloud_q.category AS category COMMENT = 'Billing category',
    fchg.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    fchg.basis AS basis COMMENT = 'GAAP or NON_GAAP',
    fchg_line.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    fchg_line.basis AS basis COMMENT = 'GAAP or NON_GAAP',
    fchg_line.pnl_line AS pnl_line COMMENT = 'P&L line',
    fchg_adj.fiscal_year AS fiscal_year COMMENT = 'Fiscal year (2027)',
    fchg_adj.adj_type AS adj_type COMMENT = 'SBC_RELATED (SBC), AMORT_INTANGIBLES (amortization), ACQ_RELATED, RESTRUCTURING or OFFICE_IMPAIRMENT',
    oi_q.variance_direction AS variance_direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON BUDGET',
    oi_q.actual_operating_income_display AS actual_operating_income_display COMMENT = 'Actual in $K, copy exactly',
    oi_q.budget_operating_income_display AS budget_operating_income_display COMMENT = 'Budget in $K, copy exactly',
    oi_q.variance_display AS variance_display COMMENT = 'Rounded actual minus rounded budget in $K, copy exactly',
    oi_fy.variance_direction AS variance_direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON BUDGET',
    oi_fy.actual_operating_income_display AS actual_operating_income_display COMMENT = 'Actual in $K, copy exactly',
    oi_fy.budget_operating_income_display AS budget_operating_income_display COMMENT = 'Budget in $K, copy exactly',
    oi_fy.variance_display AS variance_display COMMENT = 'Rounded actual minus rounded budget in $K, copy exactly',
    rev_fy.variance_direction AS variance_direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON BUDGET (revenue above budget is favorable)',
    rev_fy.actual_revenue_display AS actual_revenue_display COMMENT = 'Actual in $K, copy exactly',
    rev_fy.budget_revenue_display AS budget_revenue_display COMMENT = 'Budget in $K, copy exactly',
    rev_fy.variance_display AS variance_display COMMENT = 'Rounded actual minus rounded budget in $K, copy exactly',
    bridge_q.step_label AS step_label COMMENT = 'Bridge line label',
    bridge_q.amount_display AS amount_display COMMENT = 'Amount in $K, copy exactly',
    line_q.variance_direction AS variance_direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON BUDGET from the line type',
    line_q.variance_display AS variance_display COMMENT = 'Rounded effect on income in $K, copy exactly',
    line_q.actual_display AS actual_display COMMENT = 'Actual in $K',
    line_q.budget_display AS budget_display COMMENT = 'Budget in $K',
    adj_q.variance_direction AS variance_direction COMMENT = 'UNFAVORABLE / FAVORABLE to GAAP income or ON BUDGET',
    adj_q.actual_display AS actual_display COMMENT = 'Actual in $K',
    adj_q.budget_display AS budget_display COMMENT = 'Budget in $K',
    adj_q.variance_display AS variance_display COMMENT = 'Rounded actual minus rounded budget in $K',
    fcst_fy.product_revenue_display AS product_revenue_display COMMENT = 'Product revenue in $K, copy exactly',
    fcst_fy.total_revenue_display AS total_revenue_display COMMENT = 'Total revenue in $K, copy exactly',
    acct_q.account_name AS account_name COMMENT = 'Account name',
    acct_q.account_type AS account_type COMMENT = 'Account type',
    acct_q.favorable_when AS favorable_when COMMENT = 'ACTUAL_ABOVE_PLAN or ACTUAL_BELOW_PLAN',
    acct_q.direction AS direction COMMENT = 'FAVORABLE, UNFAVORABLE or ON PLAN',
    acct_q.actual_display AS actual_display COMMENT = 'Actual in $K',
    acct_q.plan_display AS plan_display COMMENT = 'Budget in $K',
    acct_q.actual_minus_plan_display AS actual_minus_plan_display COMMENT = 'Rounded actual minus rounded budget in $K',
    cloud_q.is_last_quarter AS is_last_quarter COMMENT = 'TRUE for the latest fiscal quarter in the data (last quarter)',
    cloud_q.spend_display AS spend_display COMMENT = 'Spend in $K, copy exactly',
    cloud_q.quarter_total_display AS quarter_total_display COMMENT = 'Quarter total in $K, copy exactly',
    fchg.change_direction AS change_direction COMMENT = 'FAVORABLE, UNFAVORABLE or UNCHANGED',
    fchg.forecast_q2_close_operating_income_display AS forecast_q2_close_operating_income_display COMMENT = 'Q2-close in $K',
    fchg.forecast_q3_close_operating_income_display AS forecast_q3_close_operating_income_display COMMENT = 'Q3-close in $K',
    fchg.change_display AS change_display COMMENT = 'Rounded Q3-close minus rounded Q2-close in $K',
    fchg_line.change_direction AS change_direction COMMENT = 'FAVORABLE, UNFAVORABLE or UNCHANGED',
    fchg_line.change_display AS change_display COMMENT = 'Rounded change in $K, copy exactly',
    fchg_adj.forecast_q2_close_display AS forecast_q2_close_display COMMENT = 'Q2-close in $K',
    fchg_adj.forecast_q3_close_display AS forecast_q3_close_display COMMENT = 'Q3-close in $K',
    fchg_adj.change_display AS change_display COMMENT = 'Rounded change in $K'
  )
  METRICS (
    pnl.total_amount  AS SUM(pnl.amount)         COMMENT = 'Sum of amount, in US dollars (USD), not thousands or millions',
    pnl.revenue       AS SUM(pnl.revenue_amount) / NULLIF(COUNT(DISTINCT pnl.revenue_basis_key), 0) WITH SYNONYMS = ('sales', 'top line') COMMENT = 'Total revenue in US dollars (USD), not thousands or millions. Every P&L row is stored once per basis, so this metric divides by the number of bases present: it is correct with no basis filter, with a basis filter, or grouped by basis. Do not add or double it',
    pnl.product_revenue AS SUM(pnl.product_revenue_amount) / NULLIF(COUNT(DISTINCT pnl.product_revenue_basis_key), 0) COMMENT = 'Product (consumption) revenue, in US dollars (USD), not thousands or millions. Correct with or without a basis filter (rows are stored once per basis and the metric divides by the bases present). FY2028 base forecast = version FORECAST_BASE, fiscal_year 2028',
    pnl.product_gross_profit AS SUM(pnl.product_revenue_amount) - SUM(pnl.product_cost_amount) COMMENT = 'Product revenue minus cost of product revenue, in US dollars (USD), not thousands or millions; filter basis to GAAP or NON_GAAP',
    pnl.product_gross_margin AS (SUM(pnl.product_revenue_amount) - SUM(pnl.product_cost_amount)) / NULLIF(SUM(pnl.product_revenue_amount), 0) COMMENT = 'Product gross margin as a decimal; filter basis to GAAP or NON_GAAP',
    pnl.gross_profit  AS SUM(pnl.revenue_amount) - SUM(pnl.cogs_amount) COMMENT = 'Revenue minus cost of revenue, in US dollars (USD), not thousands or millions',
    pnl.operating_expenses AS SUM(pnl.opex_amount) COMMENT = 'Sales and marketing plus R&D plus G&A, in US dollars (USD), not thousands or millions',
    pnl.operating_income AS SUM(pnl.operating_amount) WITH SYNONYMS = ('operating profit', 'operating loss') COMMENT = 'Operating income (loss), in US dollars (USD), not thousands or millions; filter basis to GAAP or NON_GAAP',
    pnl.operating_margin AS SUM(pnl.operating_amount) / NULLIF(SUM(pnl.revenue_amount), 0) COMMENT = 'Operating margin as a decimal; filter basis to GAAP or NON_GAAP',
    pnl.net_income    AS SUM(pnl.signed) COMMENT = 'Net income (loss) including interest income and income taxes, in US dollars (USD), not thousands or millions; filter basis',
    adj.total_adjustment AS SUM(adj.adjustment_amount) COMMENT = 'Amount excluded from non-GAAP results (add-back to income), in US dollars (USD), not thousands or millions; group by adj_type for the bridge',
    rec.bridge_amount AS SUM(rec.recon_amount) COMMENT = 'Reconciliation amount, in US dollars (USD), not thousands or millions; always filter measure and group by step_label or step_order',
    con.total_credits AS SUM(con.credits) COMMENT = 'Compute credits consumed',
    con.total_storage_tb AS SUM(con.storage) COMMENT = 'Average stored TB; do not sum across months',
    con.consumption_revenue AS SUM(con.product_rev) COMMENT = 'Product revenue from the consumption system, in US dollars (USD), not thousands or millions',
    con.ai_revenue AS SUM(con.ai_rev) COMMENT = 'AI services revenue, in US dollars (USD), not thousands or millions',
    con.price_per_credit AS SUM(con.compute_rev) / NULLIF(SUM(con.credits), 0) COMMENT = 'Realized compute price per credit, in US dollars (USD) per credit',
    con.active_customer_count AS SUM(con.customers) COMMENT = 'Active customers; filter to one month',
    cloud.cloud_spend AS SUM(cloud.amount) WITH SYNONYMS = ('cloud cost', 'hosting spend') COMMENT = 'Cloud spend in US dollars (USD), not thousands or millions; group by vendor and/or category and filter fiscal_year and fiscal_quarter',
    cloud.cloud_unit_cost AS SUM(cloud.amount) / NULLIF(SUM(cloud.usage), 0) COMMENT = 'US dollars per usage unit; only meaningful for one category and one vendor',
    avar.account_actual AS SUM(avar.actual) COMMENT = 'Actual in US dollars (USD), not thousands or millions',
    avar.account_plan AS SUM(avar.plan) COMMENT = 'Base budget in US dollars (USD), not thousands or millions',
    kpi.nrr_metric AS MAX(kpi.nrr_value) WITH SYNONYMS = ('net revenue retention') COMMENT = 'NRR as a ratio; filter to one year',
    kpi.rpo_metric AS MAX(kpi.rpo_value) WITH SYNONYMS = ('remaining performance obligations') COMMENT = 'RPO at year end, in US dollars (USD), not thousands or millions',
    kpi.crpo_metric AS MAX(kpi.crpo_value) COMMENT = 'Current RPO (next 12 months) at year end, in US dollars (USD), not thousands or millions',
    kpi.customers_1m_metric AS MAX(kpi.c1m_value) COMMENT = 'Capacity customers with trailing-12-month product revenue over 1M USD'
  )
  COMMENT = 'FP&A for Snowflake Jr. (Demo): GAAP and non-GAAP P&L, bridge, consumption and KPIs (fictional company; synthetic data)'
  AI_SQL_GENERATION 'Fiscal year ends Jan 31: FY2027 = Feb 2026 - Jan 2027; fiscal_quarter 3 = Aug-Oct. Versions: ACTUAL; BUDGET_FY2027 = Base budget (budget with no case named means Base); BUDGET_FY2027_LOW / _HIGH = Low and High cases; FCST_Q2_FY2027 and FCST_Q3_FY2027 = FY2027 full-year forecast at the Q2 and Q3 close (change since last quarter = Q3 minus Q2); FORECAST_BASE = FY2028-FY2030. ANSWER TABLES FIRST: tables whose description starts with ANSWER TABLE already hold every figure, display string, direction and percentage at the right row grain. When one fits the question, select from it alone: filter its key columns (fiscal_year, fiscal_quarter, measure, adj_type, is_last_quarter) to what is asked, return the grouping keys the question varies (basis, fiscal_quarter, pnl_line, adj_type, account_id, step_order, vendor, category) and ALL its other columns in table order, never aggregate, recompute, round or rename them. Routing: operating income vs budget for one quarter or each quarter -> oi_q (order fiscal_quarter, basis); for the full year, also operating margin -> oi_fy (order basis); revenue vs budget -> rev_fy (one row); GAAP to non-GAAP bridge -> bridge_q (filter measure; order step_order); P&L lines driving a quarter variance -> line_q (order basis, largest ABS(variance_to_income_usd) first); adjustments (SBC = SBC_RELATED, amortization = AMORT_INTANGIBLES, restructuring = RESTRUCTURING) vs budget by quarter -> adj_q, filter adj_type to the types named; base forecast revenue for a year -> fcst_fy; accounts favorable or unfavorable -> acct_q (largest ABS(actual_usd - plan_usd) first); cloud spend for last quarter -> cloud_q WHERE is_last_quarter (order vendor, spend_usd desc); forecast change since last quarter -> fchg; by line -> fchg_line (largest ABS(change_effect_on_income_usd) first); adjustments -> fchg_adj; Low, Base and High budget cases -> cases (all display columns, order line_order). With no basis named return both bases. Otherwise use the base tables: money is USD, show amounts in $K with one decimal (never $M), filter version to the versions compared, never sum across versions, never add GAAP and NON_GAAP, totals and margins come from the metrics, and report direction columns word for word.'
  AI_QUESTION_CATEGORIZATION 'Every question about this fictional company''s P&L, budget cases, forecasts, adjustments, bridge, consumption, cloud spend, accounts or KPIs is in scope: answer it, do not ask a clarifying question when a default applies. Defaults, never a reason to ask: budget with no case named means the Base budget; last quarter means the latest fiscal quarter in the data; a comparison of actuals with the Low, Base and High budget cases always covers all three cases and all three lines; with no basis named, answer on both GAAP and non-GAAP. Reject questions about an individual person (pay, performance or personal details) and questions unrelated to finance data, and say the data is a synthetic FP&A demo.'
  AI_VERIFIED_QUERIES (
    vq_q3_oi_variance AS (
      QUESTION 'What was the Q3 FY2027 operating income variance to budget, GAAP and non-GAAP?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION TRUE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __oi_q.basis, __oi_q.actual_operating_income_usd, __oi_q.budget_operating_income_usd, __oi_q.variance_usd, __oi_q.variance_pct, __oi_q.actual_operating_margin, __oi_q.budget_operating_margin, __oi_q.variance_direction, __oi_q.actual_operating_income_display, __oi_q.budget_operating_income_display, __oi_q.variance_display FROM __oi_q WHERE __oi_q.fiscal_year = 2027 AND __oi_q.fiscal_quarter = 3 ORDER BY __oi_q.basis'
    ),
    vq_fy_oi_variance AS (
      QUESTION 'How did FY2027 operating income and operating margin compare with budget?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION TRUE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __oi_fy.basis, __oi_fy.actual_operating_income_usd, __oi_fy.budget_operating_income_usd, __oi_fy.variance_usd, __oi_fy.variance_pct, __oi_fy.actual_operating_margin, __oi_fy.budget_operating_margin, __oi_fy.variance_direction, __oi_fy.actual_operating_income_display, __oi_fy.budget_operating_income_display, __oi_fy.variance_display FROM __oi_fy WHERE __oi_fy.fiscal_year = 2027 ORDER BY __oi_fy.basis'
    ),
    vq_q3_bridge AS (
      QUESTION 'What was the GAAP to non-GAAP operating income bridge in Q3 FY2027?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __bridge_q.step_order, __bridge_q.step_label, __bridge_q.amount_usd, __bridge_q.amount_display FROM __bridge_q WHERE __bridge_q.measure = ''OPERATING_INCOME'' AND __bridge_q.fiscal_year = 2027 AND __bridge_q.fiscal_quarter = 3 ORDER BY __bridge_q.step_order'
    ),
    vq_fy_revenue AS (
      QUESTION 'What was total revenue in FY2027 versus budget?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __rev_fy.actual_revenue_usd, __rev_fy.budget_revenue_usd, __rev_fy.variance_usd, __rev_fy.variance_pct, __rev_fy.variance_direction, __rev_fy.actual_revenue_display, __rev_fy.budget_revenue_display, __rev_fy.variance_display FROM __rev_fy WHERE __rev_fy.fiscal_year = 2027'
    ),
    vq_q3_line_variance AS (
      QUESTION 'Which P&L lines drove the Q3 FY2027 variance to budget?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __line_q.basis, __line_q.pnl_line, __line_q.variance_to_income_usd, __line_q.variance_direction, __line_q.variance_display, __line_q.actual_display, __line_q.budget_display FROM __line_q WHERE __line_q.fiscal_year = 2027 AND __line_q.fiscal_quarter = 3 ORDER BY __line_q.basis, ABS(__line_q.variance_to_income_usd) DESC'
    ),
    vq_oi_variance_by_quarter AS (
      QUESTION 'What was operating income versus budget in each quarter of FY2027, GAAP and non-GAAP?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __oi_q.fiscal_quarter, __oi_q.basis, __oi_q.actual_operating_income_usd, __oi_q.budget_operating_income_usd, __oi_q.variance_usd, __oi_q.variance_pct, __oi_q.actual_operating_margin, __oi_q.budget_operating_margin, __oi_q.variance_direction, __oi_q.actual_operating_income_display, __oi_q.budget_operating_income_display, __oi_q.variance_display FROM __oi_q WHERE __oi_q.fiscal_year = 2027 ORDER BY __oi_q.fiscal_quarter, __oi_q.basis'
    ),
    vq_adjustment_variance_by_quarter AS (
      QUESTION 'How did actual SBC, amortization and restructuring adjustments compare with budget by quarter in FY2027?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __adj_q.fiscal_quarter, __adj_q.adj_type, __adj_q.actual_usd, __adj_q.budget_usd, __adj_q.variance_usd, __adj_q.variance_direction, __adj_q.actual_display, __adj_q.budget_display, __adj_q.variance_display FROM __adj_q WHERE __adj_q.fiscal_year = 2027 AND __adj_q.adj_type IN (''SBC_RELATED'', ''AMORT_INTANGIBLES'', ''RESTRUCTURING'') ORDER BY __adj_q.fiscal_quarter, __adj_q.adj_type'
    ),
    vq_fy2028_forecast_revenue AS (
      QUESTION 'What is the FY2028 base forecast for product revenue and total revenue?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __fcst_fy.product_revenue_usd, __fcst_fy.total_revenue_usd, __fcst_fy.product_revenue_display, __fcst_fy.total_revenue_display FROM __fcst_fy WHERE __fcst_fy.fiscal_year = 2028'
    ),
    vq_fy2028_forecast_nrr AS (
      QUESTION 'What is the FY2028 forecast NRR?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT MAX(__kpi.nrr_value) AS nrr FROM __kpi WHERE __kpi.version = ''FORECAST_BASE'' AND __kpi.fiscal_year = 2028'
    ),
    vq_budget_cases AS (
      QUESTION 'Compare FY2027 actuals to the low, base and high budget cases'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION TRUE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __cases.line_label, __cases.actual_display, __cases.low_display, __cases.base_display, __cases.high_display, __cases.vs_low_display, __cases.vs_low_direction, __cases.vs_base_display, __cases.vs_base_direction, __cases.vs_high_display, __cases.vs_high_direction, __cases.actual_position, __cases.gap_display, __cases.comparison_display FROM __cases ORDER BY __cases.line_order'
    ),
    vq_q3_account_variance AS (
      QUESTION 'Show every account''s variance to budget in Q3 FY2027, with whether each is favorable or unfavorable.'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __acct_q.account_id, __acct_q.account_name, __acct_q.account_type, __acct_q.favorable_when, __acct_q.actual_usd, __acct_q.plan_usd, __acct_q.direction, __acct_q.actual_display, __acct_q.plan_display, __acct_q.actual_minus_plan_display FROM __acct_q WHERE __acct_q.fiscal_year = 2027 AND __acct_q.fiscal_quarter = 3 ORDER BY ABS(__acct_q.actual_usd - __acct_q.plan_usd) DESC'
    ),
    vq_cloud_spend_last_quarter AS (
      QUESTION 'Show cloud spend by vendor and category for last quarter'
      VERIFIED_AT 1797120000
      ONBOARDING_QUESTION TRUE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __cloud_q.vendor, __cloud_q.category, __cloud_q.spend_usd, __cloud_q.spend_display, __cloud_q.share_of_quarter, __cloud_q.quarter_total_display FROM __cloud_q WHERE __cloud_q.is_last_quarter ORDER BY __cloud_q.vendor, __cloud_q.spend_usd DESC'
    ),
    vq_forecast_change_total AS (
      QUESTION 'How did the FY2027 full-year forecast change since last quarter?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __fchg.basis, __fchg.forecast_q2_close_operating_income_usd, __fchg.forecast_q3_close_operating_income_usd, __fchg.change_usd, __fchg.forecast_q2_close_revenue_usd, __fchg.forecast_q3_close_revenue_usd, __fchg.change_direction, __fchg.forecast_q2_close_operating_income_display, __fchg.forecast_q3_close_operating_income_display, __fchg.change_display FROM __fchg WHERE __fchg.fiscal_year = 2027 ORDER BY __fchg.basis'
    ),
    vq_forecast_change_by_line AS (
      QUESTION 'Which lines drove the change in the FY2027 full-year forecast between the Q2 close and the Q3 close?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __fchg_line.basis, __fchg_line.pnl_line, __fchg_line.forecast_q2_close_usd, __fchg_line.forecast_q3_close_usd, __fchg_line.change_effect_on_income_usd, __fchg_line.change_direction, __fchg_line.change_display FROM __fchg_line WHERE __fchg_line.fiscal_year = 2027 ORDER BY __fchg_line.basis, ABS(__fchg_line.change_effect_on_income_usd) DESC'
    ),
    vq_forecast_change_adjustments AS (
      QUESTION 'How did forecast SBC, amortization and restructuring change between the Q2-close and Q3-close forecasts?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT __fchg_adj.adj_type, __fchg_adj.forecast_q2_close_usd, __fchg_adj.forecast_q3_close_usd, __fchg_adj.change_usd, __fchg_adj.forecast_q2_close_display, __fchg_adj.forecast_q3_close_display, __fchg_adj.change_display FROM __fchg_adj WHERE __fchg_adj.fiscal_year = 2027 AND __fchg_adj.adj_type IN (''SBC_RELATED'', ''AMORT_INTANGIBLES'', ''RESTRUCTURING'') ORDER BY __fchg_adj.adj_type'
    )
  );

DESCRIBE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW;

-- Query it directly (no LLM): FY2027 non-GAAP vs GAAP operating margin, actuals
SELECT basis, operating_margin, product_gross_margin FROM SEMANTIC_VIEW(
  FPA_LAB.AI.FPA_SEMANTIC_VIEW
  METRICS pnl.operating_margin, pnl.product_gross_margin
  DIMENSIONS pnl.basis
  WHERE pnl.fiscal_year = 2027 AND pnl.version = 'ACTUAL'
);

-- The Q3 FY27 operating income bridge (GAAP -> adjustments -> non-GAAP)
SELECT step_order, step_label, bridge_amount FROM SEMANTIC_VIEW(
  FPA_LAB.AI.FPA_SEMANTIC_VIEW
  METRICS rec.bridge_amount
  DIMENSIONS rec.step_order, rec.step_label
  WHERE rec.measure = 'OPERATING_INCOME' AND rec.version = 'ACTUAL' AND rec.fiscal_year = 2027 AND rec.fiscal_quarter = 3
) ORDER BY step_order;

GRANT SELECT ON TABLE PLAN.CONSUMPTION_MONTHLY TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.KPI_ANNUAL          TO ROLE FPA_VIEWER;
GRANT SELECT     ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
GRANT REFERENCES ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
