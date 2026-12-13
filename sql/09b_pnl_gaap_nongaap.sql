/* =====================================================================
   09b_pnl_gaap_nongaap.sql  --  run as FPA_ADMIN (after 06 and 08)
   GAAP and non-GAAP P&L, built the way Snowflake reports it:
     PLAN.DIM_ADJUSTMENT_TYPE  the non-GAAP adjustment categories in the Q3 FY27 earnings release
     PLAN.FCT_PNL_ADJUSTMENT   one row per version x period x adjustment type x P&L line
     PLAN.FCT_PNL              P&L fact with a BASIS dimension (GAAP / NON_GAAP)
     PLAN.V_RECON / PNL_RECON  reconciliation in the release format:
                               GAAP -> adjustments -> non-GAAP for product gross profit,
                               operating income, net income, and free cash flow (forecast)
   Versions: ACTUAL, BUDGET_FY2027 (from the GL) and FORECAST_BASE (from PLAN.FORECAST_BASE).
   Fiscal year ends Jan 31: FY2027 = Feb 2026 - Jan 2027; Q3 FY27 = Aug - Oct 2026.
   Sign convention: costs are positive in amount_usd; signed_amount is revenue (+) and cost (-).
   The Streamlit scenario version applies the same mapping to FORECAST_SCENARIO output.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.PLAN;

CREATE OR REPLACE TABLE PLAN.DIM_ADJUSTMENT_TYPE (adj_type VARCHAR PRIMARY KEY, adj_label VARCHAR, sort_order INT);
INSERT INTO PLAN.DIM_ADJUSTMENT_TYPE VALUES
 ('SBC_RELATED',       'Stock-based compensation-related charges', 1),
 ('AMORT_INTANGIBLES', 'Amortization of acquired intangibles', 2),
 ('ACQ_RELATED',       'Expenses (benefits) associated with acquisitions and strategic investments', 3),
 ('RESTRUCTURING',     'Restructuring (recoveries), net', 4),
 ('OFFICE_IMPAIRMENT', 'Asset impairment related to office facility exits, net of sublease income', 5);

-- Forecast columns -> (P&L line, adjustment type)
CREATE OR REPLACE TABLE PLAN.MAP_FORECAST_ADJUSTMENT (col VARCHAR, adj_type VARCHAR, pnl_line VARCHAR);
INSERT INTO PLAN.MAP_FORECAST_ADJUSTMENT VALUES
 ('SBC_COGS_PRODUCT',   'SBC_RELATED',       'Cost of product revenue'),
 ('SBC_COGS_SERVICES',  'SBC_RELATED',       'Cost of professional services'),
 ('SBC_SM',             'SBC_RELATED',       'Sales and marketing'),
 ('SBC_RND',            'SBC_RELATED',       'Research and development'),
 ('SBC_GA',             'SBC_RELATED',       'General and administrative'),
 ('AMORT_COGS_PRODUCT', 'AMORT_INTANGIBLES', 'Cost of product revenue'),
 ('AMORT_SM',           'AMORT_INTANGIBLES', 'Sales and marketing'),
 ('AMORT_RND',          'AMORT_INTANGIBLES', 'Research and development'),
 ('ACQ_EXPENSE',        'ACQ_RELATED',       'General and administrative'),
 ('RESTRUCTURING',      'RESTRUCTURING',     'General and administrative'),
 ('IMPAIRMENT',         'OFFICE_IMPAIRMENT', 'General and administrative');

CREATE OR REPLACE TABLE PLAN.MAP_FORECAST_PNL (col VARCHAR, pnl_line VARCHAR, line_group VARCHAR, sort_order INT);
INSERT INTO PLAN.MAP_FORECAST_PNL VALUES
 ('PRODUCT_REV',        'Product revenue',                'REVENUE',          10),
 ('SERVICES_REV',       'Professional services revenue',  'REVENUE',          20),
 ('GAAP_PRODUCT_COGS',  'Cost of product revenue',        'COST_OF_REVENUE',  30),
 ('GAAP_SERVICES_COGS', 'Cost of professional services',  'COST_OF_REVENUE',  40),
 ('GAAP_SM_OPEX',       'Sales and marketing',            'OPEX',             50),
 ('GAAP_RND_OPEX',      'Research and development',       'OPEX',             60),
 ('GAAP_GA_OPEX',       'General and administrative',     'OPEX',             70),
 ('INTEREST_INCOME',    'Interest income',                'OTHER',            80),
 ('INCOME_TAX',         'Income taxes',                   'OTHER',            90);

-- ---------------- adjustments (add-backs; positive = expense excluded from non-GAAP) ----------------
CREATE OR REPLACE TABLE PLAN.FCT_PNL_ADJUSTMENT AS
SELECT version, period, YEAR(DATEADD(month, 11, period)) AS fiscal_year, QUARTER(DATEADD(month, 11, period)) AS fiscal_quarter,
       adj_type, pnl_line, SUM(amount_usd)::FLOAT AS amount_usd
FROM CORE.V_GL_PNL WHERE adj_type IS NOT NULL
GROUP BY version, period, adj_type, pnl_line
UNION ALL
SELECT 'FORECAST_BASE', p.period, p.fiscal_year, p.fiscal_quarter, m.adj_type, m.pnl_line, p.amount_usd
FROM PLAN.FORECAST_BASE
UNPIVOT INCLUDE NULLS (amount_usd FOR col IN (sbc_cogs_product, sbc_cogs_services, sbc_sm, sbc_rnd, sbc_ga,
                                              amort_cogs_product, amort_sm, amort_rnd, acq_expense, restructuring, impairment)) p
JOIN PLAN.MAP_FORECAST_ADJUSTMENT m ON m.col = p.col;

-- ---------------- P&L fact: GAAP rows, then NON_GAAP = GAAP - adjustments ----------------
CREATE OR REPLACE TABLE PLAN.FCT_PNL AS
WITH gaap AS (
  SELECT version, period, pnl_line, SUM(amount_usd)::FLOAT AS amount_usd
  FROM CORE.V_GL_PNL GROUP BY version, period, pnl_line
  UNION ALL
  SELECT 'FORECAST_BASE', p.period, m.pnl_line, p.amount_usd
  FROM PLAN.FORECAST_BASE
  UNPIVOT INCLUDE NULLS (amount_usd FOR col IN (product_rev, services_rev, gaap_product_cogs, gaap_services_cogs,
                                                gaap_sm_opex, gaap_rnd_opex, gaap_ga_opex, interest_income, income_tax)) p
  JOIN PLAN.MAP_FORECAST_PNL m ON m.col = p.col
), adj AS (
  SELECT version, period, pnl_line, SUM(amount_usd) AS adj_usd FROM PLAN.FCT_PNL_ADJUSTMENT GROUP BY ALL
), lines AS (
  SELECT * FROM VALUES
   ('Product revenue','REVENUE',10), ('Professional services revenue','REVENUE',20),
   ('Cost of product revenue','COST_OF_REVENUE',30), ('Cost of professional services','COST_OF_REVENUE',40),
   ('Sales and marketing','OPEX',50), ('Research and development','OPEX',60), ('General and administrative','OPEX',70),
   ('Interest income','OTHER',80), ('Income taxes','OTHER',90) AS l(pnl_line, line_group, sort_order)
), basis AS (SELECT * FROM VALUES ('GAAP'), ('NON_GAAP') AS b(basis)),
x AS (
  SELECT g.version, g.period, b.basis, g.pnl_line, l.line_group, l.sort_order,
         g.amount_usd - IFF(b.basis = 'NON_GAAP', COALESCE(a.adj_usd, 0), 0) AS amount_usd
  FROM gaap g CROSS JOIN basis b
  JOIN lines l ON l.pnl_line = g.pnl_line
  LEFT JOIN adj a ON a.version = g.version AND a.period = g.period AND a.pnl_line = g.pnl_line
)
SELECT ROW_NUMBER() OVER (ORDER BY version, period, basis, sort_order) AS row_id, version, period,
       YEAR(DATEADD(month, 11, period)) AS fiscal_year, QUARTER(DATEADD(month, 11, period)) AS fiscal_quarter,
       basis, pnl_line, line_group, amount_usd,
       IFF(line_group IN ('REVENUE') OR pnl_line = 'Interest income', amount_usd, -amount_usd) AS signed_amount
FROM x;

SELECT version, basis, fiscal_year, ROUND(SUM(signed_amount), 0) AS net_income_usd
FROM PLAN.FCT_PNL GROUP BY ALL ORDER BY version, fiscal_year, basis;

-- ---------------- reconciliation in the release format ----------------
CREATE OR REPLACE VIEW PLAN.V_RECON AS
WITH periods AS (SELECT DISTINCT version, period FROM PLAN.FCT_PNL),
meas AS (SELECT * FROM VALUES ('PRODUCT_GROSS_PROFIT'), ('OPERATING_INCOME'), ('NET_INCOME') AS m(measure)),
start_rows AS (
  SELECT version, period, 'PRODUCT_GROSS_PROFIT' AS measure,
         SUM(IFF(pnl_line = 'Product revenue', amount_usd, 0)) - SUM(IFF(pnl_line = 'Cost of product revenue', amount_usd, 0)) AS amount_usd
  FROM PLAN.FCT_PNL WHERE basis = 'GAAP' GROUP BY version, period
  UNION ALL
  SELECT version, period, 'OPERATING_INCOME', SUM(signed_amount)
  FROM PLAN.FCT_PNL WHERE basis = 'GAAP' AND line_group <> 'OTHER' GROUP BY version, period
  UNION ALL
  SELECT version, period, 'NET_INCOME', SUM(signed_amount)
  FROM PLAN.FCT_PNL WHERE basis = 'GAAP' GROUP BY version, period
), steps AS (
  SELECT version, period, measure, 1 AS step_order,
         CASE measure WHEN 'PRODUCT_GROSS_PROFIT' THEN 'GAAP product gross profit'
                      WHEN 'OPERATING_INCOME' THEN 'GAAP operating income (loss)' ELSE 'GAAP net income (loss)' END AS step_label,
         'GAAP' AS step_kind, NULL AS adj_type, amount_usd
  FROM start_rows
  UNION ALL
  SELECT p.version, p.period, m.measure, 1 + t.sort_order, t.adj_label, 'ADJUSTMENT', t.adj_type,
         COALESCE(SUM(a.amount_usd), 0)
  FROM periods p CROSS JOIN meas m CROSS JOIN PLAN.DIM_ADJUSTMENT_TYPE t
  LEFT JOIN PLAN.FCT_PNL_ADJUSTMENT a
    ON a.version = p.version AND a.period = p.period AND a.adj_type = t.adj_type
   AND (m.measure <> 'PRODUCT_GROSS_PROFIT' OR a.pnl_line = 'Cost of product revenue')
  GROUP BY p.version, p.period, m.measure, t.sort_order, t.adj_label, t.adj_type
)
SELECT version, period, YEAR(DATEADD(month, 11, period)) AS fiscal_year, QUARTER(DATEADD(month, 11, period)) AS fiscal_quarter,
       measure, step_order, step_label, step_kind, adj_type, amount_usd::FLOAT AS amount_usd
FROM steps
UNION ALL
SELECT version, period, YEAR(DATEADD(month, 11, period)), QUARTER(DATEADD(month, 11, period)), measure, 9,
       CASE measure WHEN 'PRODUCT_GROSS_PROFIT' THEN 'Non-GAAP product gross profit'
                    WHEN 'OPERATING_INCOME' THEN 'Non-GAAP operating income' ELSE 'Non-GAAP net income' END,
       'NON_GAAP', NULL, SUM(amount_usd)::FLOAT
FROM steps GROUP BY version, period, measure
UNION ALL   -- free cash flow bridge (forecast only: the demo GL has no cash-flow statement)
SELECT 'FORECAST_BASE', period, fiscal_year, fiscal_quarter, 'FREE_CASH_FLOW', 1, 'Free cash flow', 'GAAP', NULL, free_cash_flow
FROM PLAN.FORECAST_BASE
UNION ALL
SELECT 'FORECAST_BASE', period, fiscal_year, fiscal_quarter, 'FREE_CASH_FLOW', 2,
       'Employer payroll tax on employee stock transactions', 'ADJUSTMENT', 'PAYROLL_TAX_EQUITY', payroll_tax_equity
FROM PLAN.FORECAST_BASE
UNION ALL
SELECT 'FORECAST_BASE', period, fiscal_year, fiscal_quarter, 'FREE_CASH_FLOW', 9, 'Adjusted free cash flow', 'NON_GAAP', NULL, adjusted_fcf
FROM PLAN.FORECAST_BASE;

-- Materialized copy with a surrogate key for the semantic view
CREATE OR REPLACE TABLE PLAN.PNL_RECON AS
SELECT ROW_NUMBER() OVER (ORDER BY version, period, measure, step_order) AS row_id, r.version, r.period, r.fiscal_year, r.fiscal_quarter, r.measure, r.step_order, r.step_label, r.step_kind, r.adj_type, r.amount_usd FROM PLAN.V_RECON r;

-- Annual margins on both bases, straight from the fact
CREATE OR REPLACE VIEW PLAN.V_PNL_MARGINS AS
SELECT version, fiscal_year, basis,
       SUM(IFF(pnl_line = 'Product revenue', amount_usd, 0)) AS product_revenue,
       SUM(IFF(line_group = 'REVENUE', amount_usd, 0)) AS revenue,
       (SUM(IFF(pnl_line = 'Product revenue', amount_usd, 0)) - SUM(IFF(pnl_line = 'Cost of product revenue', amount_usd, 0)))
         / NULLIF(SUM(IFF(pnl_line = 'Product revenue', amount_usd, 0)), 0) AS product_gross_margin,
       SUM(IFF(line_group <> 'OTHER', signed_amount, 0)) AS operating_income,
       SUM(IFF(line_group <> 'OTHER', signed_amount, 0)) / NULLIF(SUM(IFF(line_group = 'REVENUE', amount_usd, 0)), 0) AS operating_margin
FROM PLAN.FCT_PNL GROUP BY version, fiscal_year, basis;

SELECT * FROM PLAN.V_PNL_MARGINS ORDER BY version, fiscal_year, basis;

-- Q3 FY27 operating income bridge (Aug - Oct 2026 actuals)
SELECT step_order, step_label, ROUND(SUM(amount_usd), 0) AS amount_usd
FROM PLAN.V_RECON
WHERE version = 'ACTUAL' AND fiscal_year = 2027 AND fiscal_quarter = 3 AND measure = 'OPERATING_INCOME'
GROUP BY step_order, step_label ORDER BY step_order;

GRANT SELECT ON TABLE PLAN.DIM_ADJUSTMENT_TYPE  TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.FCT_PNL_ADJUSTMENT   TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.FCT_PNL              TO ROLE FPA_VIEWER;
GRANT SELECT ON TABLE PLAN.PNL_RECON            TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  PLAN.V_RECON              TO ROLE FPA_VIEWER;
GRANT SELECT ON VIEW  PLAN.V_PNL_MARGINS        TO ROLE FPA_VIEWER;
