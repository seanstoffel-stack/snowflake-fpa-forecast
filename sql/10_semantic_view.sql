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

SELECT * FROM PLAN.KPI_ANNUAL ORDER BY version, fiscal_year;

CREATE OR REPLACE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW
  TABLES (
    pnl AS FPA_LAB.PLAN.FCT_PNL
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('P&L', 'financials', 'plan vs actual', 'income statement')
      COMMENT = 'Monthly P&L by line on a GAAP or NON_GAAP basis: ACTUAL (Feb 2023 - Jan 2027), BUDGET_FY2027 and FORECAST_BASE (FY2028-FY2030). Synthetic',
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
      WITH SYNONYMS ('consumption', 'usage', 'credits', 'customers')
      COMMENT = 'Monthly consumption (credits, storage TB, product revenue) by customer tier, edition, cloud and region (actuals)',
    cloud AS FPA_LAB.FIN.V_CLOUD_SPEND_SV
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('cloud spend', 'hosting cost', 'AWS Azure GCP spend', 'cloud bill')
      COMMENT = 'Monthly cloud infrastructure spend by vendor (AWS, AZURE, GCP) and billing category (top 10), with usage and unit rate; ties to hosting cost in the GL (accounts 5000-5030 and R&D cloud 6700). Synthetic. Needs file 32 (FIN schema) and sql/31_polish.sql',
    kpi AS FPA_LAB.PLAN.KPI_ANNUAL
      PRIMARY KEY (version, fiscal_year)
      WITH SYNONYMS ('KPIs', 'metrics', 'RPO', 'NRR')
      COMMENT = 'Year-end KPIs: NRR, customers over 1M USD trailing-12-month product revenue, G2000 customers (fictional), RPO, cRPO, deferred revenue'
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
    con.credits AS compute_credits,
    con.storage AS storage_tb,
    con.product_rev AS product_rev_usd COMMENT = 'Product revenue in US dollars (USD), not thousands or millions',
    con.compute_rev AS compute_rev_usd COMMENT = 'Compute revenue in US dollars (USD), not thousands or millions',
    con.ai_rev AS ai_rev_usd COMMENT = 'AI services revenue in US dollars (USD), not thousands or millions',
    con.customers AS active_customers,
    cloud.amount AS amount_usd COMMENT = 'Cloud spend in US dollars (USD), not thousands or millions',
    cloud.usage AS usage_qty COMMENT = 'Usage quantity in the row usage_unit (instance-hours, GB-hours, TB-months, GPU-hours ...); never add across different units',
    kpi.nrr_value AS nrr,
    kpi.rpo_value AS rpo_usd COMMENT = 'RPO in US dollars (USD), not thousands or millions',
    kpi.crpo_value AS crpo_usd COMMENT = 'Current RPO in US dollars (USD), not thousands or millions',
    kpi.c1m_value AS customers_1m
  )
  DIMENSIONS (
    pnl.version      AS version      WITH SYNONYMS = ('scenario', 'actual or budget', 'budget case', 'forecast version') COMMENT = 'ACTUAL; BUDGET_FY2027 (Base budget); BUDGET_FY2027_LOW and BUDGET_FY2027_HIGH (FY2027 budget cases); FCST_Q2_FY2027 (forecast taken at the Q2 close: actuals Feb-Jul 2026 + forecast Aug 2026-Jan 2027) and FCST_Q3_FY2027 (forecast at the Q3 close: actuals Feb-Oct 2026 + forecast Nov 2026-Jan 2027); FORECAST_BASE (FY2028-FY2030 base forecast)',
    pnl.basis        AS basis        WITH SYNONYMS = ('GAAP or non-GAAP') COMMENT = 'GAAP or NON_GAAP (non-GAAP excludes the adjustment types)',
    pnl.period       AS period       WITH SYNONYMS = ('month') COMMENT = 'First day of the month',
    pnl.fiscal_year  AS fiscal_year  WITH SYNONYMS = ('year', 'FY') COMMENT = 'Fiscal year ends Jan 31: FY2027 = Feb 2026 - Jan 2027',
    pnl.fiscal_quarter AS fiscal_quarter WITH SYNONYMS = ('quarter', 'Q') COMMENT = 'Fiscal quarter 1-4: Q1 = Feb-Apr, Q2 = May-Jul, Q3 = Aug-Oct, Q4 = Nov-Jan',
    pnl.pnl_line     AS pnl_line     WITH SYNONYMS = ('line item', 'P&L line') COMMENT = 'Product revenue, Professional services revenue, Cost of product revenue, Cost of professional services, Sales and marketing, Research and development, General and administrative, Interest income, Income taxes',
    pnl.line_group   AS line_group   COMMENT = 'REVENUE, COST_OF_REVENUE, OPEX or OTHER',
    adj.version      AS version      COMMENT = 'ACTUAL; BUDGET_FY2027 (Base budget); BUDGET_FY2027_LOW and BUDGET_FY2027_HIGH (FY2027 budget cases); FCST_Q2_FY2027 (forecast taken at the Q2 close: actuals Feb-Jul 2026 + forecast Aug 2026-Jan 2027) and FCST_Q3_FY2027 (forecast at the Q3 close: actuals Feb-Oct 2026 + forecast Nov 2026-Jan 2027); FORECAST_BASE (FY2028-FY2030 base forecast)',
    adj.period       AS period       COMMENT = 'First day of the month',
    adj.fiscal_year  AS fiscal_year  COMMENT = 'Fiscal year (ends Jan 31)',
    adj.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4',
    adj.adj_type     AS adj_type     WITH SYNONYMS = ('adjustment', 'adjustment type') COMMENT = 'SBC_RELATED, AMORT_INTANGIBLES, ACQ_RELATED, RESTRUCTURING or OFFICE_IMPAIRMENT',
    adj.pnl_line     AS pnl_line     COMMENT = 'P&L line the adjustment is taken from',
    rec.version      AS version      COMMENT = 'ACTUAL; BUDGET_FY2027 (Base budget); BUDGET_FY2027_LOW and BUDGET_FY2027_HIGH (FY2027 budget cases); FCST_Q2_FY2027 (forecast taken at the Q2 close: actuals Feb-Jul 2026 + forecast Aug 2026-Jan 2027) and FCST_Q3_FY2027 (forecast at the Q3 close: actuals Feb-Oct 2026 + forecast Nov 2026-Jan 2027); FORECAST_BASE (FY2028-FY2030 base forecast)',
    rec.period       AS period       COMMENT = 'First day of the month',
    rec.fiscal_year  AS fiscal_year  COMMENT = 'Fiscal year (ends Jan 31)',
    rec.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4 (Q3 = Aug-Oct)',
    rec.measure      AS measure      COMMENT = 'PRODUCT_GROSS_PROFIT, OPERATING_INCOME, NET_INCOME or FREE_CASH_FLOW',
    rec.step_order   AS step_order   COMMENT = '1 = GAAP starting point, 2-6 = adjustments, 9 = non-GAAP result',
    rec.step_label   AS step_label   COMMENT = 'Reconciliation line label as in the earnings release',
    rec.step_kind    AS step_kind    COMMENT = 'GAAP, ADJUSTMENT or NON_GAAP',
    rec.adj_type     AS adj_type     COMMENT = 'Adjustment type for ADJUSTMENT steps',
    con.period       AS period       COMMENT = 'Month of consumption',
    con.size_tier    AS size_tier    WITH SYNONYMS = ('customer size', 'tier') COMMENT = 'SMALL, MID or LARGE',
    con.edition      AS edition      COMMENT = 'STANDARD, ENTERPRISE or BUSINESS_CRITICAL',
    con.cloud        AS cloud        WITH SYNONYMS = ('hyperscaler') COMMENT = 'AWS, AZURE or GCP',
    con.region       AS region       COMMENT = 'US, EU or APAC',
    con.billing_model AS billing_model COMMENT = 'CAPACITY (prepaid) or ON_DEMAND (billed in arrears)',
    cloud.period     AS period       COMMENT = 'First day of the month',
    cloud.fiscal_year AS fiscal_year COMMENT = 'Fiscal year ends Jan 31: FY2027 = Feb 2026 - Jan 2027',
    cloud.fiscal_quarter AS fiscal_quarter COMMENT = 'Fiscal quarter 1-4: Q1 = Feb-Apr, Q2 = May-Jul, Q3 = Aug-Oct, Q4 = Nov-Jan',
    cloud.vendor     AS vendor       WITH SYNONYMS = ('cloud provider', 'hyperscaler') COMMENT = 'AWS, AZURE or GCP',
    cloud.category   AS category     WITH SYNONYMS = ('billing category', 'service category') COMMENT = 'Compute instances; Memory-optimized & cache instances; Managed databases & metadata; Networking & load balancing; Support plans & marketplace; Committed-use & reserved amortization; Object storage; Block storage; Data transfer & egress; GPU & AI accelerators',
    cloud.dept_id    AS dept_id      COMMENT = 'CORP for hosting in cost of revenue; RND for R&D cloud environments',
    cloud.pricing    AS pricing      COMMENT = 'ON_DEMAND or COMMITTED',
    cloud.usage_unit AS usage_unit   COMMENT = 'Unit of usage_qty for the category',
    kpi.version      AS version      COMMENT = 'ACTUAL or FORECAST_BASE',
    kpi.fiscal_year  AS fiscal_year  COMMENT = 'Fiscal year (year end)'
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
    kpi.nrr_metric AS MAX(kpi.nrr_value) WITH SYNONYMS = ('net revenue retention') COMMENT = 'NRR as a ratio; filter to one year',
    kpi.rpo_metric AS MAX(kpi.rpo_value) WITH SYNONYMS = ('remaining performance obligations') COMMENT = 'RPO at year end, in US dollars (USD), not thousands or millions',
    kpi.crpo_metric AS MAX(kpi.crpo_value) COMMENT = 'Current RPO (next 12 months) at year end, in US dollars (USD), not thousands or millions',
    kpi.customers_1m_metric AS MAX(kpi.c1m_value) COMMENT = 'Capacity customers with trailing-12-month product revenue over 1M USD'
  )
  COMMENT = 'FP&A for Snowflake Jr. (Demo): GAAP and non-GAAP P&L, bridge, consumption and KPIs (fictional company; synthetic data)'
  AI_SQL_GENERATION 'Fiscal year ends Jan 31: FY2027 = Feb 2026 - Jan 2027; fiscal_quarter 3 = Aug-Oct. Variance = ACTUAL minus BUDGET_FY2027 for the same lines and months; budget exists only for FY2027; "budget" with no case named means the Base budget BUDGET_FY2027. Low, Base and High budget cases are BUDGET_FY2027_LOW, BUDGET_FY2027 and BUDGET_FY2027_HIGH. The full-year FY2027 forecast at the Q2 close is FCST_Q2_FY2027 and at the Q3 close (last quarter, the latest forecast) is FCST_Q3_FY2027; the forecast change since last quarter is FCST_Q3_FY2027 minus FCST_Q2_FY2027 for fiscal_year 2027. Always filter version to the versions being compared; never sum across versions; FORECAST_BASE covers FY2028-FY2030. Always filter basis to GAAP or NON_GAAP for margins and income; revenue is identical on both bases. For the GAAP to non-GAAP bridge or reconciliation use the rec table: filter measure (OPERATING_INCOME for operating income, PRODUCT_GROSS_PROFIT for product gross profit, NET_INCOME, FREE_CASH_FLOW), filter version and fiscal_year / fiscal_quarter, and group by step_order and step_label ordered by step_order; step 1 is GAAP, steps 2-6 are adjustments, step 9 is non-GAAP. For adjustment amounts by type use the adj table grouped by adj_type. Product revenue is consumption revenue. For point-in-time KPIs (RPO, NRR, customer counts, storage TB) filter to a single period; never sum them across periods. Every money amount and money metric is in US dollars (USD), not thousands or millions: a value of 2051762 means 2,051,762 dollars (about $2.05M), and a company total near 48 million dollars is about 48300000. Return money amounts in US dollars as stored; ratios as decimals. Totals, gross profit, operating income, operating margin and net income must come from the defined metrics (revenue, gross_profit, operating_expenses, operating_income, operating_margin, net_income) with basis filtered to exactly one of GAAP or NON_GAAP, or grouped by basis; never add P&L lines yourself and never sum across both bases, because NON_GAAP rows exclude the adjustment types and mixing bases double counts them. GAAP and non-GAAP operating income differ by the adjustments (SBC-related, amortization, acquisition-related, restructuring, office impairment), and actual adjustments differ from budget, so GAAP and non-GAAP variances are different numbers. Revenue and product revenue are stored once per basis, so the revenue and product_revenue metrics already divide by the bases present; never add GAAP and NON_GAAP revenue together. Every other metric needs basis filtered to one value or grouped by basis. For FY2028-FY2030 forecasts use version FORECAST_BASE and fiscal_year, never ACTUAL or budget, and state which version a figure comes from. Compute every variance and margin from the metrics for each version (variance = actual metric minus budget metric); never add up driver lines by hand to obtain a variance, and show drivers only as supporting detail. Money in bridges and variances is returned in dollars so it can be shown to the nearest $0.1K. Direction: for revenue and income, above budget is favorable; for costs and expenses, below budget is favorable and above budget is unfavorable; a negative operating income variance means the result is worse than budget. For a variance question return, per basis, actual and budget operating income, variance in USD and percent of the absolute budget, actual and budget operating margin, then the P&L lines with the largest variance. When a result has a variance_direction or change_direction column (FAVORABLE or UNFAVORABLE, already worked out from the account type and the sign of the effect on income), report that label exactly and never re-derive it from the sign of an expense line. For budget cases return one row per basis with operating_income_position and revenue_position (below Low, between Low and Base, between Base and High, above High); the position comes from that column, never from reading the numbers.'
  AI_VERIFIED_QUERIES (
    vq_q3_oi_variance AS (
      QUESTION 'What was the Q3 FY2027 operating income variance to budget, GAAP and non-GAAP?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION TRUE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT basis, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) AS actual_operating_income_usd, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS budget_operating_income_usd, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS variance_usd, (SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / ABS(NULLIF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)), 0)) AS variance_pct, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS actual_operating_margin, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS budget_operating_margin, IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''FAVORABLE'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''UNFAVORABLE'', ''ON BUDGET'')) AS variance_direction, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS actual_operating_income_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS budget_operating_income_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS variance_display FROM pnl WHERE version IN (''ACTUAL'', ''BUDGET_FY2027'') AND fiscal_year = 2027 AND fiscal_quarter = 3 GROUP BY basis ORDER BY basis'
    ),
    vq_fy_oi_variance AS (
      QUESTION 'How did FY2027 operating income and operating margin compare with budget?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION TRUE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT basis, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) AS actual_operating_income_usd, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS budget_operating_income_usd, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS variance_usd, (SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / ABS(NULLIF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)), 0)) AS variance_pct, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS actual_operating_margin, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS budget_operating_margin, IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''FAVORABLE'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''UNFAVORABLE'', ''ON BUDGET'')) AS variance_direction, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS actual_operating_income_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS budget_operating_income_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS variance_display FROM pnl WHERE version IN (''ACTUAL'', ''BUDGET_FY2027'') AND fiscal_year = 2027 GROUP BY basis ORDER BY basis'
    ),
    vq_q3_bridge AS (
      QUESTION 'What was the GAAP to non-GAAP operating income bridge in Q3 FY2027?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT step_order, step_label, SUM(amount_usd) AS amount_usd FROM rec WHERE measure = ''OPERATING_INCOME'' AND version = ''ACTUAL'' AND fiscal_year = 2027 AND fiscal_quarter = 3 GROUP BY step_order, step_label ORDER BY step_order'
    ),
    vq_fy_revenue AS (
      QUESTION 'What was total revenue in FY2027 versus budget?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT version, SUM(IFF(line_group = ''REVENUE'', amount_usd, 0)) AS revenue_usd FROM pnl WHERE fiscal_year = 2027 AND basis = ''GAAP'' AND version IN (''ACTUAL'', ''BUDGET_FY2027'') GROUP BY version'
    ),
    vq_q3_line_variance AS (
      QUESTION 'Which P&L lines drove the Q3 FY2027 variance to budget?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT basis, pnl_line, SUM(IFF(version = ''ACTUAL'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', signed_amount, 0)) AS variance_to_income_usd, IFF(SUM(IFF(version = ''ACTUAL'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', signed_amount, 0)) > 0, ''FAVORABLE'', IFF(SUM(IFF(version = ''ACTUAL'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', signed_amount, 0)) < 0, ''UNFAVORABLE'', ''ON BUDGET'')) AS variance_direction, (IFF(SUM(IFF(version = ''ACTUAL'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS variance_display FROM pnl WHERE fiscal_year = 2027 AND fiscal_quarter = 3 AND line_group <> ''OTHER'' AND version IN (''ACTUAL'', ''BUDGET_FY2027'') GROUP BY basis, pnl_line ORDER BY basis, ABS(variance_to_income_usd) DESC'
    ),
    vq_oi_variance_by_quarter AS (
      QUESTION 'What was operating income versus budget in each quarter of FY2027, GAAP and non-GAAP? Why is the GAAP variance bigger than the non-GAAP variance?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT fiscal_quarter, basis, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) AS actual_operating_income_usd, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS budget_operating_income_usd, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS variance_usd, (SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / ABS(NULLIF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)), 0)) AS variance_pct, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS actual_operating_margin, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS budget_operating_margin, IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''FAVORABLE'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''UNFAVORABLE'', ''ON BUDGET'')) AS variance_direction, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS actual_operating_income_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS budget_operating_income_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS variance_display FROM pnl WHERE version IN (''ACTUAL'', ''BUDGET_FY2027'') AND fiscal_year = 2027 GROUP BY fiscal_quarter, basis ORDER BY fiscal_quarter, basis'
    ),
    vq_adjustment_variance_by_quarter AS (
      QUESTION 'How did actual SBC, amortization and restructuring adjustments compare with budget by quarter in FY2027?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT fiscal_quarter, adj_type, SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) AS actual_usd, SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0)) AS budget_usd, SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0)) AS variance_usd, IFF(SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0)) > 0, ''UNFAVORABLE to GAAP income (charge above budget)'', IFF(SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0)) < 0, ''FAVORABLE to GAAP income (charge below budget)'', ''ON BUDGET'')) AS variance_direction, (IFF(SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS actual_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS budget_display, (IFF(SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS variance_display FROM adj WHERE fiscal_year = 2027 AND version IN (''ACTUAL'', ''BUDGET_FY2027'') GROUP BY fiscal_quarter, adj_type ORDER BY fiscal_quarter, adj_type'
    ),
    vq_fy2028_forecast_revenue AS (
      QUESTION 'What is the FY2028 base forecast for product revenue and total revenue?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT fiscal_year, SUM(IFF(pnl_line = ''Product revenue'', amount_usd, 0)) AS product_revenue_usd, SUM(IFF(line_group = ''REVENUE'', amount_usd, 0)) AS total_revenue_usd FROM pnl WHERE version = ''FORECAST_BASE'' AND basis = ''GAAP'' GROUP BY fiscal_year ORDER BY fiscal_year'
    ),
    vq_fy2028_forecast_nrr AS (
      QUESTION 'What is the FY2028 forecast NRR?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT fiscal_year, MAX(nrr_value) AS nrr FROM kpi WHERE version = ''FORECAST_BASE'' GROUP BY fiscal_year ORDER BY fiscal_year'
    ),
    vq_budget_cases AS (
      QUESTION 'Compare FY2027 actuals to the low, base and high budget cases'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT basis, SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) AS actual_revenue_usd, SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0)) AS low_revenue_usd, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) AS base_revenue_usd, SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0)) AS high_revenue_usd, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) AS actual_operating_income_usd, SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0)) AS low_operating_income_usd, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS base_operating_income_usd, SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0)) AS high_operating_income_usd, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS actual_operating_margin, SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS low_operating_margin, SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS base_operating_margin, SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0)) / NULLIF(SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0)), 0) AS high_operating_margin, CASE WHEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) < SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0)) THEN ''below Low'' WHEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) < SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) THEN ''between Low and Base'' WHEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) < SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0)) THEN ''between Base and High'' ELSE ''above High'' END AS operating_income_position, CASE WHEN SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) < SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0)) THEN ''below Low'' WHEN SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) < SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) THEN ''between Low and Base'' WHEN SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) < SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0)) THEN ''between Base and High'' ELSE ''above High'' END AS revenue_position, SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS operating_income_variance_to_base_usd, IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''FAVORABLE'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''UNFAVORABLE'', ''ON BUDGET'')) AS variance_direction_vs_base, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS actual_revenue_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS low_revenue_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS base_revenue_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS high_revenue_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS actual_operating_income_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS low_operating_income_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS base_operating_income_display, (IFF(SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS high_operating_income_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS operating_income_variance_to_base_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS revenue_variance_to_base_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS revenue_vs_low_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS revenue_vs_base_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group = ''REVENUE'', amount_usd, 0)) - SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group = ''REVENUE'', amount_usd, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS revenue_vs_high_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027_LOW'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS operating_income_vs_low_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS operating_income_vs_base_display, (IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''BUDGET_FY2027_HIGH'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS operating_income_vs_high_display, (IFF((SUM(CASE WHEN basis = ''NON_GAAP'' THEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) ELSE 0 END) OVER () - SUM(CASE WHEN basis = ''GAAP'' THEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) ELSE 0 END) OVER ()) > 0, ''+'', IFF((SUM(CASE WHEN basis = ''NON_GAAP'' THEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) ELSE 0 END) OVER () - SUM(CASE WHEN basis = ''GAAP'' THEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) ELSE 0 END) OVER ()) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS((SUM(CASE WHEN basis = ''NON_GAAP'' THEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) ELSE 0 END) OVER () - SUM(CASE WHEN basis = ''GAAP'' THEN SUM(IFF(version = ''ACTUAL'' AND line_group <> ''OTHER'', signed_amount, 0)) ELSE 0 END) OVER ())) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS non_gaap_minus_gaap_operating_income_gap_display FROM pnl WHERE fiscal_year = 2027 AND version IN (''ACTUAL'', ''BUDGET_FY2027_LOW'', ''BUDGET_FY2027'', ''BUDGET_FY2027_HIGH'') GROUP BY basis ORDER BY basis'
    ),
    vq_cloud_spend_last_quarter AS (
      QUESTION 'Show cloud spend by vendor and category for last quarter'
      VERIFIED_AT 1797120000
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT vendor, category, SUM(amount_usd) AS spend_usd, (''$'' || TO_VARCHAR(ROUND(SUM(amount_usd) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS spend_display, SUM(amount_usd) / NULLIF(SUM(SUM(amount_usd)) OVER (), 0) AS share_of_quarter, (''$'' || TO_VARCHAR(ROUND(SUM(SUM(amount_usd)) OVER () / 1000, 1), ''FM999,999,990.0'') || ''K'') AS quarter_total_display FROM cloud WHERE fiscal_year = 2027 AND fiscal_quarter = 4 GROUP BY vendor, category ORDER BY vendor, spend_usd DESC'
    ),
    vq_forecast_change_total AS (
      QUESTION 'How did the FY2027 full-year forecast change since last quarter?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT basis, SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS forecast_q2_close_operating_income_usd, SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS forecast_q3_close_operating_income_usd, SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) AS change_usd, SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) AS forecast_q2_close_revenue_usd, SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group = ''REVENUE'', amount_usd, 0)) AS forecast_q3_close_revenue_usd, IFF(SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''FAVORABLE'', IFF(SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''UNFAVORABLE'', ''UNCHANGED'')) AS change_direction, (IFF(SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS forecast_q2_close_operating_income_display, (IFF(SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''') || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS forecast_q3_close_operating_income_display, (IFF(SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''FCST_Q3_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'' AND line_group <> ''OTHER'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS change_display FROM pnl WHERE fiscal_year = 2027 AND version IN (''FCST_Q2_FY2027'', ''FCST_Q3_FY2027'') GROUP BY basis ORDER BY basis'
    ),
    vq_forecast_change_by_line AS (
      QUESTION 'Which lines drove the change in the FY2027 full-year forecast between the Q2 close and the Q3 close?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT basis, pnl_line, SUM(IFF(version = ''FCST_Q2_FY2027'', signed_amount, 0)) AS forecast_q2_close_usd, SUM(IFF(version = ''FCST_Q3_FY2027'', signed_amount, 0)) AS forecast_q3_close_usd, SUM(IFF(version = ''FCST_Q3_FY2027'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'', signed_amount, 0)) AS change_effect_on_income_usd, IFF(SUM(IFF(version = ''FCST_Q3_FY2027'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'', signed_amount, 0)) > 0, ''FAVORABLE'', IFF(SUM(IFF(version = ''FCST_Q3_FY2027'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'', signed_amount, 0)) < 0, ''UNFAVORABLE'', ''UNCHANGED'')) AS change_direction, (IFF(SUM(IFF(version = ''FCST_Q3_FY2027'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'', signed_amount, 0)) > 0, ''+'', IFF(SUM(IFF(version = ''FCST_Q3_FY2027'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'', signed_amount, 0)) < 0, ''-'', '''')) || ''$'' || TO_VARCHAR(ROUND(ABS(SUM(IFF(version = ''FCST_Q3_FY2027'', signed_amount, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'', signed_amount, 0))) / 1000, 1), ''FM999,999,990.0'') || ''K'') AS change_display FROM pnl WHERE fiscal_year = 2027 AND line_group <> ''OTHER'' AND version IN (''FCST_Q2_FY2027'', ''FCST_Q3_FY2027'') GROUP BY basis, pnl_line ORDER BY basis, ABS(change_effect_on_income_usd) DESC'
    ),
    vq_forecast_change_adjustments AS (
      QUESTION 'How did forecast SBC, amortization and restructuring change between the Q2-close and Q3-close forecasts?'
      VERIFIED_AT 1797033600
      ONBOARDING_QUESTION FALSE
      VERIFIED_BY '(STEWARD = fpa_team)'
      SQL 'SELECT adj_type, SUM(IFF(version = ''FCST_Q2_FY2027'', amount_usd, 0)) AS forecast_q2_close_usd, SUM(IFF(version = ''FCST_Q3_FY2027'', amount_usd, 0)) AS forecast_q3_close_usd, SUM(IFF(version = ''FCST_Q3_FY2027'', amount_usd, 0)) - SUM(IFF(version = ''FCST_Q2_FY2027'', amount_usd, 0)) AS change_usd FROM adj WHERE fiscal_year = 2027 AND version IN (''FCST_Q2_FY2027'', ''FCST_Q3_FY2027'') GROUP BY adj_type ORDER BY adj_type'
    )
  );

DESCRIBE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW;

-- Query it directly (no LLM): FY2027 non-GAAP vs GAAP operating margin, actuals
SELECT * FROM SEMANTIC_VIEW(
  FPA_LAB.AI.FPA_SEMANTIC_VIEW
  METRICS pnl.operating_margin, pnl.product_gross_margin
  DIMENSIONS pnl.basis
  WHERE pnl.fiscal_year = 2027 AND pnl.version = 'ACTUAL'
);

-- The Q3 FY27 operating income bridge (GAAP -> adjustments -> non-GAAP)
SELECT * FROM SEMANTIC_VIEW(
  FPA_LAB.AI.FPA_SEMANTIC_VIEW
  METRICS rec.bridge_amount
  DIMENSIONS rec.step_order, rec.step_label
  WHERE rec.measure = 'OPERATING_INCOME' AND rec.version = 'ACTUAL' AND rec.fiscal_year = 2027 AND rec.fiscal_quarter = 3
) ORDER BY step_order;

GRANT SELECT ON TABLE PLAN.CONSUMPTION_MONTHLY TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.KPI_ANNUAL          TO ROLE FPA_VIEWER;
GRANT SELECT     ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
GRANT REFERENCES ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
