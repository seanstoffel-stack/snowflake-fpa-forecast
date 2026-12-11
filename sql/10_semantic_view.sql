/* =====================================================================
   10_semantic_view.sql  --  run as FPA_ADMIN
   Governed layer for Cortex Analyst: actuals, FY2026 budget and the FY2027-29
   driver forecast in one long table, plus ARR by segment.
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
SELECT 'FORECAST_BASE', period, fiscal_year, u.pnl_line, u.account_type, 'CORP', u.amount_usd
FROM PLAN.FORECAST_BASE
UNPIVOT INCLUDE NULLS (amount_usd FOR col IN (subscription_rev, overage_rev, hardware_rev, services_rev,
                                              compute_cogs, hardware_cogs, services_cogs, people_cost, other_opex)) p
JOIN (SELECT * FROM VALUES
        ('SUBSCRIPTION_REV','Subscription revenue','REVENUE'), ('OVERAGE_REV','Overage revenue','REVENUE'),
        ('HARDWARE_REV','Hardware revenue','REVENUE'), ('SERVICES_REV','Services revenue','REVENUE'),
        ('COMPUTE_COGS','Software COGS','COGS'), ('HARDWARE_COGS','Hardware COGS','COGS'),
        ('SERVICES_COGS','Services COGS','COGS'), ('PEOPLE_COST','People cost','OPEX'),
        ('OTHER_OPEX','Other opex','OPEX') AS v(col, pnl_line, account_type)) u
  ON u.col = p.col
) x;   -- row_id is the surrogate key for the semantic view

CREATE OR REPLACE TABLE PLAN.ARR_MONTHLY AS
SELECT month AS period, segment, logos, arr_usd::FLOAT AS arr_usd FROM FPA_LAB.CORE.V_ARR_MONTHLY;

CREATE OR REPLACE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW
  TABLES (
    fin AS FPA_LAB.PLAN.FCT_FINANCIALS
      PRIMARY KEY (row_id)
      WITH SYNONYMS ('P&L', 'financials', 'plan vs actual', 'income statement')
      COMMENT = 'Monthly P&L lines for actuals (2023-2026), FY2026 budget and FY2027-FY2029 base forecast (synthetic)',
    arr AS FPA_LAB.PLAN.ARR_MONTHLY
      PRIMARY KEY (period, segment)
      WITH SYNONYMS ('ARR', 'recurring revenue', 'customers')
      COMMENT = 'Annual recurring revenue and customer (logo) count by segment and month (actuals)'
  )
  FACTS (
    fin.amount AS amount_usd COMMENT = 'Amount in USD; revenue and costs are both positive numbers',
    fin.revenue_amount AS IFF(account_type = 'REVENUE', amount_usd, 0),
    fin.cost_amount    AS IFF(account_type IN ('COGS', 'OPEX'), amount_usd, 0),
    fin.cogs_amount    AS IFF(account_type = 'COGS', amount_usd, 0),
    arr.arr_amount AS arr_usd,
    arr.logo_count AS logos
  )
  DIMENSIONS (
    fin.version      AS version      WITH SYNONYMS = ('scenario', 'actual or budget') COMMENT = 'ACTUAL, BUDGET_FY2026 or FORECAST_BASE',
    fin.period       AS period       WITH SYNONYMS = ('month') COMMENT = 'First day of the month',
    fin.fiscal_year  AS fiscal_year  WITH SYNONYMS = ('year', 'FY') COMMENT = 'Fiscal year = calendar year',
    fin.pnl_line     AS pnl_line     WITH SYNONYMS = ('line item', 'P&L line') COMMENT = 'Subscription revenue, Overage revenue, Hardware revenue, Services revenue, Software COGS, Hardware COGS, Services COGS, People cost, Other opex',
    fin.account_type AS account_type COMMENT = 'REVENUE, COGS or OPEX',
    fin.dept_id      AS dept_id      WITH SYNONYMS = ('department') COMMENT = 'SALES, MARKETING, RND, CUSTOMER_SUCCESS, OPERATIONS, GA or CORP',
    arr.period       AS period       COMMENT = 'Month of the ARR snapshot',
    arr.segment      AS segment      WITH SYNONYMS = ('customer segment', 'tier') COMMENT = 'SMB, MID or ENT'
  )
  METRICS (
    fin.total_amount  AS SUM(fin.amount)         COMMENT = 'Sum of amount',
    fin.revenue       AS SUM(fin.revenue_amount) WITH SYNONYMS = ('sales', 'top line') COMMENT = 'Total revenue',
    fin.total_cost    AS SUM(fin.cost_amount)    COMMENT = 'COGS plus opex',
    fin.gross_profit  AS SUM(fin.revenue_amount) - SUM(fin.cogs_amount) COMMENT = 'Revenue minus COGS',
    fin.ebitda        AS SUM(fin.revenue_amount) - SUM(fin.cost_amount) WITH SYNONYMS = ('operating profit') COMMENT = 'Revenue minus COGS and opex (no D&A in actuals)',
    arr.total_arr     AS SUM(arr.arr_amount)     COMMENT = 'ARR in USD; sum across segments for one month only',
    arr.total_logos   AS SUM(arr.logo_count)     WITH SYNONYMS = ('customer count') COMMENT = 'Customers'
  )
  COMMENT = 'FP&A plan vs actuals for a fictional simulation SaaS + hardware company (synthetic data)'
  AI_SQL_GENERATION 'Variance = ACTUAL minus BUDGET_FY2026 for the same lines and months. Budget exists only for 2026. FORECAST_BASE covers 2027-2029. For ARR at a point in time, filter to a single month and do not sum ARR across months. Show USD rounded to whole dollars.';

DESCRIBE SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW;

-- Query it directly (no LLM): FY2026 revenue and EBITDA, actual vs budget
SELECT * FROM SEMANTIC_VIEW(
  FPA_LAB.AI.FPA_SEMANTIC_VIEW
  METRICS fin.revenue, fin.ebitda
  DIMENSIONS fin.version
  WHERE fin.fiscal_year = 2026
);

GRANT SELECT ON TABLE PLAN.FCT_FINANCIALS TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.ARR_MONTHLY    TO ROLE FPA_VIEWER;
GRANT SELECT     ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
GRANT REFERENCES ON SEMANTIC VIEW FPA_LAB.AI.FPA_SEMANTIC_VIEW TO ROLE FPA_VIEWER;
