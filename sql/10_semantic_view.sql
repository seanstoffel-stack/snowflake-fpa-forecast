/* =====================================================================
   10_semantic_view.sql  --  run as FPA_ADMIN
   Governed layer for Cortex Analyst: actuals, FY2026 budget and the FY2027-29
   driver forecast in one long table, plus consumption by customer tier,
   edition and cloud, and year-end KPIs (RPO, cRPO, NRR, $1M customers).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.PLAN;

CREATE OR REPLACE TABLE PLAN.FCT_FINANCIALS AS
SELECT ROW_NUMBER() OVER (ORDER BY version, period, pnl_line, dept_id) AS row_id, x.*
FROM (
SELECT 'ACTUAL' AS version, f.period, YEAR(f.period) AS fiscal_year, a.pnl_line, a.account_type, f.dept_id, f.amount_usd::FLOAT AS amount_usd
FROM FPA_LAB.CORE.FCT_GL_ACTUALS f JOIN FPA_LAB.CORE.DIM_ACCOUNT a USING (account_id)
UNION ALL
SELECT 'BUDGET_FY2026', b.period, YEAR(b.period), a.pnl_line, a.account_type, b.dept_id, b.amount_usd::FLOAT
FROM FPA_LAB.CORE.FCT_BUDGET b JOIN FPA_LAB.CORE.DIM_ACCOUNT a USING (account_id)
UNION ALL
SELECT 'FORECAST_BASE', period, fiscal_year, u.pnl_line, u.account_type, 'CORP', p.amount_usd
FROM PLAN.FORECAST_BASE
UNPIVOT INCLUDE NULLS (amount_usd FOR col IN (product_rev, services_rev, product_cogs, services_cogs,
                                              sm_opex, rnd_opex, ga_opex, sbc)) p
JOIN (SELECT * FROM VALUES
        ('PRODUCT_REV','Product revenue','REVENUE'), ('SERVICES_REV','Professional services revenue','REVENUE'),
        ('PRODUCT_COGS','Cost of product revenue','COGS'), ('SERVICES_COGS','Cost of services revenue','COGS'),
        ('SM_OPEX','Sales and marketing','OPEX'), ('RND_OPEX','Research and development','OPEX'),
        ('GA_OPEX','General and administrative','OPEX'), ('SBC','Stock-based compensation','SBC')
        AS v(col, pnl_line, account_type)) u
  ON u.col = p.col
) x;   -- row_id is the surrogate key for the semantic view
-- Note: actuals book people cost by account (People cost / Other opex); the forecast reports by function.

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
  SELECT YEAR(month) AS fiscal_year,
         COUNT_IF(billing_model = 'CAPACITY' AND t12m_product_rev_usd > 1000000) AS customers_1m,
         COUNT_IF(g2000_fictional) AS g2000_customers
  FROM FPA_LAB.CORE.V_CUSTOMER_T12M WHERE MONTH(month) = 12 GROUP BY 1
), cust_year AS (
  SELECT f.customer_id, YEAR(f.month) AS fiscal_year, SUM(f.product_rev_usd) AS rev
  FROM FPA_LAB.CORE.FCT_CONSUMPTION f JOIN FPA_LAB.CORE.DIM_CUSTOMER c USING (customer_id)
  WHERE c.billing_model = 'CAPACITY' GROUP BY 1, 2
), nrr AS (   -- cohort = capacity customers active in January of the prior year; churned count as zero
  SELECT y2.fiscal_year, SUM(COALESCE(cy2.rev, 0)) / SUM(cy1.rev) AS nrr
  FROM (SELECT DISTINCT YEAR(month) AS fiscal_year FROM FPA_LAB.CORE.FCT_CONSUMPTION) y2
  JOIN FPA_LAB.CORE.FCT_CONSUMPTION j ON j.month = DATE_FROM_PARTS(y2.fiscal_year - 1, 1, 1)
  JOIN FPA_LAB.CORE.DIM_CUSTOMER c ON c.customer_id = j.customer_id AND c.billing_model = 'CAPACITY'
  JOIN cust_year cy1 ON cy1.customer_id = j.customer_id AND cy1.fiscal_year = y2.fiscal_year - 1
  LEFT JOIN cust_year cy2 ON cy2.customer_id = j.customer_id AND cy2.fiscal_year = y2.fiscal_year
  GROUP BY y2.fiscal_year
)
SELECT 'ACTUAL' AS version, t.fiscal_year, n.nrr, t.customers_1m::FLOAT AS customers_1m,
       t.g2000_customers::FLOAT AS g2000_customers,
       IFF(t.fiscal_year = 2026, r.rpo_usd, NULL) AS rpo_usd, IFF(t.fiscal_year = 2026, r.crpo_usd, NULL) AS crpo_usd,
       IFF(t.fiscal_year = 2026, r.deferred_revenue_usd, NULL) AS deferred_revenue_usd
FROM t12 t LEFT JOIN nrr n USING (fiscal_year) CROSS JOIN FPA_LAB.CORE.V_RPO_SNAPSHOT r
UNION ALL
SELECT 'FORECAST_BASE', fiscal_year, MAX(nrr), MAX(customers_1m), MAX(g2000_customers),
       MAX_BY(rpo, period), MAX_BY(crpo, period), MAX_BY(deferred_rev, period)
FROM PLAN.FORECAST_BASE GROUP BY fiscal_year;

SELECT * FROM PLAN.KPI_ANNUAL ORDER BY version, fiscal_year;

CREATE OR REPLACE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW
  TABLES (
    fin AS FPA_LAB.PLAN.FCT_FINANCIALS
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('P&L', 'financials', 'plan vs actual', 'income statement')
      COMMENT = 'Monthly P&L lines for actuals (2023-2026), FY2026 budget and FY2027-FY2029 base forecast (synthetic)',
    con AS FPA_LAB.PLAN.CONSUMPTION_MONTHLY
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('consumption', 'usage', 'credits', 'customers')
      COMMENT = 'Monthly consumption (credits, storage TB, product revenue) by customer tier, edition, cloud and region (actuals)',
    kpi AS FPA_LAB.PLAN.KPI_ANNUAL
      PRIMARY KEY (version, fiscal_year)
      WITH SYNONYMS ('KPIs', 'metrics', 'RPO', 'NRR')
      COMMENT = 'Year-end KPIs: NRR, customers over 1M USD trailing-12-month product revenue, G2000 customers (fictional), RPO, cRPO, deferred revenue'
  )
  FACTS (
    fin.amount AS amount_usd COMMENT = 'Amount in USD; revenue and costs are both positive numbers',
    fin.revenue_amount AS IFF(account_type = 'REVENUE', amount_usd, 0),
    fin.product_revenue_amount AS IFF(pnl_line = 'Product revenue', amount_usd, 0),
    fin.product_cogs_amount AS IFF(pnl_line = 'Cost of product revenue', amount_usd, 0),
    fin.cost_amount    AS IFF(account_type IN ('COGS', 'OPEX'), amount_usd, 0),
    fin.cogs_amount    AS IFF(account_type = 'COGS', amount_usd, 0),
    con.credits AS compute_credits,
    con.storage AS storage_tb,
    con.product_rev AS product_rev_usd,
    con.compute_rev AS compute_rev_usd,
    con.ai_rev AS ai_rev_usd,
    con.customers AS active_customers,
    kpi.nrr_value AS nrr,
    kpi.rpo_value AS rpo_usd,
    kpi.crpo_value AS crpo_usd,
    kpi.c1m_value AS customers_1m
  )
  DIMENSIONS (
    fin.version      AS version      WITH SYNONYMS = ('scenario', 'actual or budget') COMMENT = 'ACTUAL, BUDGET_FY2026 or FORECAST_BASE',
    fin.period       AS period       WITH SYNONYMS = ('month') COMMENT = 'First day of the month',
    fin.fiscal_year  AS fiscal_year  WITH SYNONYMS = ('year', 'FY') COMMENT = 'Fiscal year = calendar year in this demo',
    fin.pnl_line     AS pnl_line     WITH SYNONYMS = ('line item', 'P&L line') COMMENT = 'Product revenue, Professional services revenue, Cost of product revenue, Cost of services revenue, People cost, Stock-based compensation, Other opex; forecast also uses Sales and marketing, Research and development, General and administrative',
    fin.account_type AS account_type COMMENT = 'REVENUE, COGS, OPEX or SBC (SBC is excluded from non-GAAP)',
    fin.dept_id      AS dept_id      WITH SYNONYMS = ('department') COMMENT = 'SALES, MARKETING, RND, SUPPORT, PROSERV, GA or CORP',
    con.period       AS period       COMMENT = 'Month of consumption',
    con.size_tier    AS size_tier    WITH SYNONYMS = ('customer size', 'tier') COMMENT = 'SMALL, MID or LARGE',
    con.edition      AS edition      COMMENT = 'STANDARD, ENTERPRISE or BUSINESS_CRITICAL',
    con.cloud        AS cloud        WITH SYNONYMS = ('hyperscaler') COMMENT = 'AWS, AZURE or GCP',
    con.region       AS region       COMMENT = 'US, EU or APAC',
    con.billing_model AS billing_model COMMENT = 'CAPACITY (prepaid) or ON_DEMAND (billed in arrears)',
    kpi.version      AS version      COMMENT = 'ACTUAL or FORECAST_BASE',
    kpi.fiscal_year  AS fiscal_year  COMMENT = 'Fiscal year (year end)'
  )
  METRICS (
    fin.total_amount  AS SUM(fin.amount)         COMMENT = 'Sum of amount',
    fin.revenue       AS SUM(fin.revenue_amount) WITH SYNONYMS = ('sales', 'top line') COMMENT = 'Total revenue',
    fin.product_revenue AS SUM(fin.product_revenue_amount) COMMENT = 'Product (consumption) revenue',
    fin.product_gross_margin AS (SUM(fin.product_revenue_amount) - SUM(fin.product_cogs_amount)) / NULLIF(SUM(fin.product_revenue_amount), 0) COMMENT = 'Product gross margin as a decimal',
    fin.total_cost    AS SUM(fin.cost_amount)    COMMENT = 'COGS plus opex, excluding SBC',
    fin.gross_profit  AS SUM(fin.revenue_amount) - SUM(fin.cogs_amount) COMMENT = 'Revenue minus COGS',
    fin.nongaap_operating_income AS SUM(fin.revenue_amount) - SUM(fin.cost_amount) WITH SYNONYMS = ('operating profit') COMMENT = 'Revenue minus COGS and opex, excluding SBC (forecast also deducts D&A in the procedure)',
    con.total_credits AS SUM(con.credits) COMMENT = 'Compute credits consumed',
    con.total_storage_tb AS SUM(con.storage) COMMENT = 'Average stored TB; do not sum across months',
    con.consumption_revenue AS SUM(con.product_rev) COMMENT = 'Product revenue from the consumption system',
    con.ai_revenue AS SUM(con.ai_rev) COMMENT = 'AI services revenue',
    con.price_per_credit AS SUM(con.compute_rev) / NULLIF(SUM(con.credits), 0) COMMENT = 'Realized compute price per credit',
    con.active_customer_count AS SUM(con.customers) COMMENT = 'Active customers; filter to one month',
    kpi.nrr_metric AS MAX(kpi.nrr_value) WITH SYNONYMS = ('net revenue retention') COMMENT = 'NRR as a ratio; filter to one year',
    kpi.rpo_metric AS MAX(kpi.rpo_value) WITH SYNONYMS = ('remaining performance obligations') COMMENT = 'RPO at year end',
    kpi.crpo_metric AS MAX(kpi.crpo_value) COMMENT = 'Current RPO (next 12 months) at year end',
    kpi.customers_1m_metric AS MAX(kpi.c1m_value) COMMENT = 'Capacity customers with trailing-12-month product revenue over 1M USD'
  )
  COMMENT = 'FP&A plan vs actuals for Snowflake Jr. (Demo) (fictional consumption-priced data platform; synthetic data)'
  AI_SQL_GENERATION 'Variance = ACTUAL minus BUDGET_FY2026 for the same lines and months. Budget exists only for 2026. FORECAST_BASE covers 2027-2029. Product revenue is consumption revenue (compute, storage, data transfer, AI services). For point-in-time KPIs (RPO, NRR, customer counts, storage TB) filter to a single period; never sum them across periods. Show USD rounded to whole dollars and ratios as percentages.';

DESCRIBE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW;

-- Query it directly (no LLM): FY2026 revenue and product gross margin, actual vs budget
SELECT * FROM SEMANTIC_VIEW(
  FPA_LAB.AI.FPA_SEMANTIC_VIEW
  METRICS fin.revenue, fin.product_gross_margin
  DIMENSIONS fin.version
  WHERE fin.fiscal_year = 2026
);

GRANT SELECT ON TABLE PLAN.FCT_FINANCIALS      TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.CONSUMPTION_MONTHLY TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.KPI_ANNUAL          TO ROLE FPA_VIEWER;
GRANT SELECT     ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
GRANT REFERENCES ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
