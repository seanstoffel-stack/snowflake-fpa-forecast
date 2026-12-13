"""Builds sql/30_full_system.sql from data/system/_schema.json, the views below and streamlit/sys_write.py.
The VIEWS text is also executed by the local DuckDB mock, so it sticks to portable SQL."""
import json, os
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = json.load(open(R + "/data/system/_schema.json"))
SCHEMA_OF = {**{t: "ADM" for t in ["entities", "departments", "cost_centers", "accounts", "app_roles", "app_users", "user_roles", "sod_rules", "access_reviews", "itgc_controls",
                                   "security_policies", "versions", "comments", "audit_log"]},
             **{t: "FIN" for t in ["cloud_spend", "cloud_commitments", "employee_attributes", "fixed_assets", "assumptions", "plan_line_items", "employee_leavers", "fa_depreciation_schedule"]},
             **{t: "ACCT" for t in ["gl_detail", "je_header", "je_lines_pending", "leases", "lease_schedule", "prepaids", "deferred_revenue_rollforward", "indirect_tax",
                                    "bank_accounts", "fx_rates", "bank_balances", "investments", "cash_forecast_13w", "rpo_rollforward"]}}
VIEWS = """
CREATE OR REPLACE VIEW FPA_LAB.FIN.V_PLAN_ROLLUP AS
SELECT version_id, period, account_id, dept_id, COUNT(*) AS line_items, SUM(amount_usd) AS amount_usd
FROM FPA_LAB.FIN.PLAN_LINE_ITEMS GROUP BY version_id, period, account_id, dept_id;

CREATE OR REPLACE VIEW FPA_LAB.ADM.V_USER_PERMISSIONS AS
SELECT u.user_id, MAX(IFF(r.can_plan, 1, 0)) AS can_plan, MAX(IFF(r.can_prepare_je, 1, 0)) AS can_prepare_je, MAX(IFF(r.can_approve_je, 1, 0)) AS can_approve_je,
       MAX(IFF(r.can_lock_version, 1, 0)) AS can_lock_version, MAX(IFF(r.can_admin_users, 1, 0)) AS can_admin_users
FROM FPA_LAB.ADM.USER_ROLES u JOIN FPA_LAB.ADM.APP_ROLES r ON r.app_role = u.app_role GROUP BY u.user_id;

CREATE OR REPLACE VIEW FPA_LAB.ADM.V_SOD_CONFLICTS AS
SELECT p.user_id, s.rule_id, s.risk, s.description
FROM FPA_LAB.ADM.V_USER_PERMISSIONS p CROSS JOIN FPA_LAB.ADM.SOD_RULES s
WHERE (CASE s.permission_a WHEN 'CAN_PREPARE_JE' THEN p.can_prepare_je WHEN 'CAN_ADMIN_USERS' THEN p.can_admin_users WHEN 'CAN_PLAN' THEN p.can_plan ELSE 0 END) = 1
  AND (CASE s.permission_b WHEN 'CAN_APPROVE_JE' THEN p.can_approve_je WHEN 'CAN_LOCK_VERSION' THEN p.can_lock_version ELSE 0 END) = 1;

CREATE OR REPLACE VIEW FPA_LAB.ADM.V_EDIT_PERMISSION AS
SELECT v.version_id, v.status, u.user_id,
       IFF(v.status = 'OPEN' AND p.can_plan = 1, TRUE, FALSE) AS can_edit,
       CASE WHEN v.status <> 'OPEN' THEN 'Version locked' WHEN p.can_plan = 1 THEN 'Allowed' ELSE 'No planning permission' END AS reason
FROM FPA_LAB.ADM.VERSIONS v CROSS JOIN FPA_LAB.ADM.V_USER_PERMISSIONS p JOIN FPA_LAB.ADM.APP_USERS u ON u.user_id = p.user_id;

CREATE OR REPLACE VIEW FPA_LAB.ACCT.V_JE_LINES AS
SELECT d.je_id, d.line_id, d.period, d.account_id, d.dept_id, d.entity_id,
       IFF(a.normal_balance = 'CREDIT', IFF(d.amount_usd < 0, -d.amount_usd, 0), IFF(d.amount_usd > 0, d.amount_usd, 0)) AS debit_usd,
       IFF(a.normal_balance = 'CREDIT', IFF(d.amount_usd > 0, d.amount_usd, 0), IFF(d.amount_usd < 0, -d.amount_usd, 0)) AS credit_usd, d.memo
FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id
UNION ALL
SELECT x.je_id, x.je_id || '-OFFSET', MIN(x.period), h.offset_account_id, 'CORP', MIN(x.entity_id),
       GREATEST(SUM(x.cr) - SUM(x.dr), 0), GREATEST(SUM(x.dr) - SUM(x.cr), 0), 'Balancing entry'
FROM (SELECT d.je_id, d.period, d.entity_id,
             IFF(a.normal_balance = 'CREDIT', IFF(d.amount_usd < 0, -d.amount_usd, 0), IFF(d.amount_usd > 0, d.amount_usd, 0)) AS dr,
             IFF(a.normal_balance = 'CREDIT', IFF(d.amount_usd > 0, d.amount_usd, 0), IFF(d.amount_usd < 0, -d.amount_usd, 0)) AS cr
      FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id) x
JOIN FPA_LAB.ACCT.JE_HEADER h ON h.je_id = x.je_id GROUP BY x.je_id, h.offset_account_id;

CREATE OR REPLACE VIEW FPA_LAB.FIN.V_COMMITMENT_BURN AS
SELECT m.commitment_id, m.vendor, m.start_date, m.end_date, m.total_commit_usd,
       COALESCE(SUM(c.amount_usd), 0) AS consumed_usd,
       m.total_commit_usd - COALESCE(SUM(c.amount_usd), 0) AS remaining_usd,
       COALESCE(SUM(c.amount_usd), 0) / m.total_commit_usd AS pct_burned
FROM FPA_LAB.FIN.CLOUD_COMMITMENTS m
LEFT JOIN FPA_LAB.FIN.CLOUD_SPEND c ON c.vendor = m.vendor AND c.period BETWEEN m.start_date AND m.end_date
GROUP BY m.commitment_id, m.vendor, m.start_date, m.end_date, m.total_commit_usd;

CREATE OR REPLACE VIEW FPA_LAB.FIN.V_FA_RECON AS
SELECT s.period, SUM(s.depreciation_usd) AS register_depreciation_usd, SUM(s.nbv_usd) AS register_nbv_usd,
       COALESCE((SELECT SUM(g.amount_usd) FROM FPA_LAB.ACCT.GL_DETAIL g WHERE g.account_id = '6900' AND g.period = s.period), 0) AS gl_posted_usd,
       SUM(s.depreciation_usd) - COALESCE((SELECT SUM(g.amount_usd) FROM FPA_LAB.ACCT.GL_DETAIL g WHERE g.account_id = '6900' AND g.period = s.period), 0) AS unposted_usd
FROM FPA_LAB.FIN.FA_DEPRECIATION_SCHEDULE s GROUP BY s.period;

CREATE OR REPLACE VIEW FPA_LAB.FIN.V_PLAN_ALLOC_MIX AS
SELECT x.account_id, x.dept_id, x.cost_center, x.region, x.entity_id, x.amt / t.tot AS share
FROM (SELECT account_id, dept_id, cost_center, region, entity_id, SUM(ABS(amount_usd)) AS amt FROM FPA_LAB.ACCT.GL_DETAIL
      WHERE period BETWEEN '2026-02-01' AND '2027-01-01' GROUP BY account_id, dept_id, cost_center, region, entity_id) x
JOIN (SELECT account_id, dept_id, SUM(ABS(amount_usd)) AS tot FROM FPA_LAB.ACCT.GL_DETAIL
      WHERE period BETWEEN '2026-02-01' AND '2027-01-01' GROUP BY account_id, dept_id) t ON t.account_id = x.account_id AND t.dept_id = x.dept_id;
"""
CHECKS = open(R + "/sql/system_checks.sql").read()


def ddl(t):
    sc = SCHEMA_OF[t]
    cols = ",\n  ".join(f"{c.lower()} {ty}" for c, ty in S[t])
    return (f"CREATE OR REPLACE TABLE FPA_LAB.{sc}.{t.upper()} (\n  {cols}\n);\n"
            f"COPY INTO FPA_LAB.{sc}.{t.upper()} FROM @FPA_LAB.RAW.LANDING/system/ FILES = ('{t}.csv') FILE_FORMAT = (FORMAT_NAME = 'FPA_LAB.RAW.CSV_STD') ON_ERROR = ABORT_STATEMENT FORCE = TRUE;\n")


ATTR_BLOCK = """-- >>> ADM LOOKUPS (the local mock builds these three objects from this block)
CREATE OR REPLACE TABLE FPA_LAB.ADM.ACCOUNT_TYPES (account_type VARCHAR, account_type_label VARCHAR, normal_balance VARCHAR, favorable_when VARCHAR, in_income_statement BOOLEAN, sort_order INT);
INSERT INTO FPA_LAB.ADM.ACCOUNT_TYPES VALUES
 ('REVENUE', 'Revenue', 'CREDIT', 'ACTUAL_ABOVE_PLAN', TRUE, 1),
 ('CONTRA_REVENUE', 'Contra-revenue (discounts, credits)', 'DEBIT', 'ACTUAL_BELOW_PLAN', TRUE, 2),
 ('COGS', 'Cost of revenue', 'DEBIT', 'ACTUAL_BELOW_PLAN', TRUE, 3),
 ('OPEX', 'Operating expense', 'DEBIT', 'ACTUAL_BELOW_PLAN', TRUE, 4),
 ('OTHER_INCOME', 'Other income', 'CREDIT', 'ACTUAL_ABOVE_PLAN', TRUE, 5),
 ('OTHER_EXPENSE', 'Other expense', 'DEBIT', 'ACTUAL_BELOW_PLAN', TRUE, 6),
 ('TAX', 'Income tax', 'DEBIT', 'ACTUAL_BELOW_PLAN', TRUE, 7),
 ('ASSET', 'Asset', 'DEBIT', 'ACTUAL_ABOVE_PLAN', FALSE, 8),
 ('LIABILITY', 'Liability', 'CREDIT', 'ACTUAL_BELOW_PLAN', FALSE, 9),
 ('EQUITY', 'Equity', 'CREDIT', 'ACTUAL_ABOVE_PLAN', FALSE, 10);
CREATE OR REPLACE TABLE FPA_LAB.ADM.NON_GAAP_CATEGORIES (non_gaap_category VARCHAR, adj_type VARCHAR, sort_order INT);
INSERT INTO FPA_LAB.ADM.NON_GAAP_CATEGORIES VALUES
 ('SBC', 'SBC_RELATED', 1), ('Amortization of acquired intangibles', 'AMORT_INTANGIBLES', 2), ('Acquisition-related', 'ACQ_RELATED', 3),
 ('Restructuring', 'RESTRUCTURING', 4), ('Other', 'OFFICE_IMPAIRMENT', 5);
-- THE shared source of account direction and non-GAAP tags: favorable_when comes from the type, adj_type from the category tag.
CREATE OR REPLACE VIEW FPA_LAB.ADM.V_ACCOUNT_ATTR AS
SELECT a.account_id, a.account_name, a.account_type, t.account_type_label, a.normal_balance, t.favorable_when,
       IFF(t.favorable_when = 'ACTUAL_ABOVE_PLAN', 1, -1) AS effect_sign, a.statement, a.statement_line, a.external_line,
       a.non_gaap_adjustment, IFF(a.non_gaap_adjustment = 'Y', a.non_gaap_category, NULL) AS non_gaap_category,
       IFF(a.non_gaap_adjustment = 'Y', c.adj_type, NULL) AS adj_type, a.sox_in_scope, a.owner, a.sort_order
FROM FPA_LAB.ADM.ACCOUNTS a
LEFT JOIN FPA_LAB.ADM.ACCOUNT_TYPES t ON t.account_type = a.account_type
LEFT JOIN FPA_LAB.ADM.NON_GAAP_CATEGORIES c ON c.non_gaap_category = a.non_gaap_category;
-- <<< ADM LOOKUPS
"""

PNL_BLOCK = """-- >>> P&L LAYER (account_type and the non-GAAP tags now drive direction and the non-GAAP basis)
-- Account attributes -> every GL row (replaces the hard-coded adj_type column and the 7000 / 7500 special cases in sql/03)
CREATE OR REPLACE VIEW FPA_LAB.CORE.V_GL_PNL AS
SELECT x.version, x.period, YEAR(DATEADD(month, 11, x.period)) AS fiscal_year,
       QUARTER(DATEADD(month, 11, x.period)) AS fiscal_quarter, x.account_id, x.dept_id, t.adj_type, x.amount_usd,
       CASE WHEN t.account_type IN ('REVENUE', 'CONTRA_REVENUE', 'OTHER_INCOME', 'OTHER_EXPENSE', 'TAX') THEN a.pnl_line
            WHEN x.dept_id = 'SUPPORT' OR (x.dept_id = 'CORP' AND x.account_id LIKE '5%') THEN 'Cost of product revenue'
            WHEN x.dept_id = 'PROSERV' THEN 'Cost of professional services'
            WHEN x.dept_id IN ('SALES', 'MARKETING') THEN 'Sales and marketing'
            WHEN x.dept_id = 'RND' THEN 'Research and development'
            WHEN x.dept_id = 'GA' THEN 'General and administrative' END AS pnl_line,
       t.account_type, t.favorable_when
FROM (SELECT 'ACTUAL' AS version, period, account_id, dept_id, amount_usd FROM FPA_LAB.CORE.FCT_GL_ACTUALS
      UNION ALL
      SELECT 'BUDGET_FY2027', period, account_id, dept_id, amount_usd FROM FPA_LAB.CORE.FCT_BUDGET
      UNION ALL
      SELECT version, period, account_id, dept_id, amount_usd FROM FPA_LAB.CORE.FCT_PLAN_VERSIONS) x
JOIN FPA_LAB.CORE.DIM_ACCOUNT a ON a.account_id = x.account_id
JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR t ON t.account_id = x.account_id;

-- Direction of each P&L line, from the accounts that feed it (one value per line; the check suite asserts there is exactly one)
CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_PNL_LINE_DIRECTION AS
SELECT pnl_line, MIN(favorable_when) AS favorable_when, COUNT(DISTINCT favorable_when) AS n_directions
FROM FPA_LAB.CORE.V_GL_PNL WHERE version = 'ACTUAL' GROUP BY pnl_line;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT AS
SELECT a.version, a.period, a.fiscal_year, a.fiscal_quarter, a.adj_type, a.pnl_line, a.amount_usd, d.favorable_when
FROM (
  SELECT version, period, YEAR(DATEADD(month, 11, period)) AS fiscal_year, QUARTER(DATEADD(month, 11, period)) AS fiscal_quarter,
         adj_type, pnl_line, SUM(amount_usd)::FLOAT AS amount_usd
  FROM FPA_LAB.CORE.V_GL_PNL WHERE adj_type IS NOT NULL
  GROUP BY version, period, adj_type, pnl_line
  -- >>> forecast
  UNION ALL
  SELECT 'FORECAST_BASE', p.period, p.fiscal_year, p.fiscal_quarter, m.adj_type, m.pnl_line, p.amount_usd
  FROM FPA_LAB.PLAN.FORECAST_BASE
  UNPIVOT INCLUDE NULLS (amount_usd FOR col IN (sbc_cogs_product, sbc_cogs_services, sbc_sm, sbc_rnd, sbc_ga,
                                                amort_cogs_product, amort_sm, amort_rnd, acq_expense, restructuring, impairment)) p
  JOIN FPA_LAB.PLAN.MAP_FORECAST_ADJUSTMENT m ON m.col = p.col
  -- <<< forecast
) a JOIN FPA_LAB.PLAN.V_PNL_LINE_DIRECTION d ON d.pnl_line = a.pnl_line;

CREATE OR REPLACE VIEW FPA_LAB.PLAN.FCT_PNL AS
WITH gaap AS (
  SELECT version, period, pnl_line, SUM(amount_usd)::FLOAT AS amount_usd
  FROM FPA_LAB.CORE.V_GL_PNL GROUP BY version, period, pnl_line
  -- >>> forecast
  UNION ALL
  SELECT 'FORECAST_BASE', p.period, m.pnl_line, p.amount_usd
  FROM FPA_LAB.PLAN.FORECAST_BASE
  UNPIVOT INCLUDE NULLS (amount_usd FOR col IN (product_rev, services_rev, gaap_product_cogs, gaap_services_cogs,
                                                gaap_sm_opex, gaap_rnd_opex, gaap_ga_opex, interest_income, income_tax)) p
  JOIN FPA_LAB.PLAN.MAP_FORECAST_PNL m ON m.col = p.col
  -- <<< forecast
), adj AS (
  SELECT version, period, pnl_line, SUM(amount_usd) AS adj_usd FROM FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT GROUP BY version, period, pnl_line
), lines AS (
  SELECT * FROM VALUES
   ('Product revenue','REVENUE',10), ('Professional services revenue','REVENUE',20),
   ('Cost of product revenue','COST_OF_REVENUE',30), ('Cost of professional services','COST_OF_REVENUE',40),
   ('Sales and marketing','OPEX',50), ('Research and development','OPEX',60), ('General and administrative','OPEX',70),
   ('Interest income','OTHER',80), ('Income taxes','OTHER',90) AS l(pnl_line, line_group, sort_order)
), basis AS (SELECT * FROM VALUES ('GAAP'), ('NON_GAAP') AS b(basis)),
x AS (
  SELECT g.version, g.period, b.basis, g.pnl_line, l.line_group, l.sort_order, d.favorable_when,
         g.amount_usd - IFF(b.basis = 'NON_GAAP', COALESCE(a.adj_usd, 0), 0) AS amount_usd
  FROM gaap g CROSS JOIN basis b
  JOIN lines l ON l.pnl_line = g.pnl_line
  JOIN FPA_LAB.PLAN.V_PNL_LINE_DIRECTION d ON d.pnl_line = g.pnl_line
  LEFT JOIN adj a ON a.version = g.version AND a.period = g.period AND a.pnl_line = g.pnl_line
)
SELECT ROW_NUMBER() OVER (ORDER BY version, period, basis, sort_order) AS row_id, version, period,
       YEAR(DATEADD(month, 11, period)) AS fiscal_year, QUARTER(DATEADD(month, 11, period)) AS fiscal_quarter,
       basis, pnl_line, line_group, amount_usd,
       IFF(favorable_when = 'ACTUAL_ABOVE_PLAN', amount_usd, -amount_usd) AS signed_amount, favorable_when
FROM x;
-- <<< P&L LAYER
"""

TAIL_BLOCK = """
CREATE OR REPLACE VIEW FPA_LAB.PLAN.PNL_RECON AS
SELECT ROW_NUMBER() OVER (ORDER BY version, period, measure, step_order) AS row_id, r.version, r.period, r.fiscal_year, r.fiscal_quarter, r.measure, r.step_order, r.step_label, r.step_kind, r.adj_type, r.amount_usd FROM FPA_LAB.PLAN.V_RECON r;

-- Account-level plan vs actual with the direction from the shared UDF (FY2027: ACTUAL vs BUDGET_FY2027)
CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_ACCOUNT_VARIANCE AS
SELECT g.fiscal_year, g.fiscal_quarter, g.account_id, t.account_name, t.account_type, t.favorable_when,
       SUM(IFF(g.version = 'ACTUAL', g.amount_usd, 0))::FLOAT AS actual_usd,
       SUM(IFF(g.version = 'BUDGET_FY2027', g.amount_usd, 0))::FLOAT AS plan_usd,
       SUM(IFF(g.version = 'ACTUAL', g.amount_usd, 0)) - SUM(IFF(g.version = 'BUDGET_FY2027', g.amount_usd, 0)) AS variance_usd,
       FPA_LAB.PLAN.UDF_VARIANCE_DIRECTION(t.favorable_when, SUM(IFF(g.version = 'ACTUAL', g.amount_usd, 0))::FLOAT,
                                           SUM(IFF(g.version = 'BUDGET_FY2027', g.amount_usd, 0))::FLOAT) AS direction
FROM FPA_LAB.CORE.V_GL_PNL g JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR t ON t.account_id = g.account_id
WHERE g.fiscal_year = 2027 AND g.version IN ('ACTUAL', 'BUDGET_FY2027')
GROUP BY g.fiscal_year, g.fiscal_quarter, g.account_id, t.account_name, t.account_type, t.favorable_when;
"""


def build_32():
    c09b = open(R + "/sql/09b_pnl_gaap_nongaap.sql").read()
    def grab(name):
        i = c09b.index(f"CREATE OR REPLACE VIEW PLAN.{name} AS")
        return c09b[i:c09b.index(";\n", i) + 2].replace("PLAN.", "FPA_LAB.PLAN.").replace("FPA_LAB.FPA_LAB.", "FPA_LAB.")
    code = open(R + "/streamlit/sys_write.py").read()
    out = ["/* =====================================================================",
           "   32_account_attributes.sql  --  GENERATED by scripts/build_system_sql.py. Run as FPA_ADMIN after sql/30 and sql/31.",
           "   Chart-of-accounts attributes as the single source of truth:",
           "     account_type  (REVENUE, CONTRA_REVENUE, COGS, OPEX, OTHER_INCOME, OTHER_EXPENSE, TAX, ASSET, LIABILITY, EQUITY)",
           "                   -> normal_balance and favorable_when (ACTUAL_ABOVE_PLAN / ACTUAL_BELOW_PLAN), looked up in ADM.ACCOUNT_TYPES",
           "     non_gaap_adjustment (Y/N) + non_gaap_category (SBC, Amortization of acquired intangibles, Acquisition-related,",
           "                   Restructuring, Other) -> the non-GAAP basis and the GAAP-to-non-GAAP bridge",
           "   PLAN.FCT_PNL, PLAN.FCT_PNL_ADJUSTMENT and PLAN.PNL_RECON become VIEWS over the tags (09b built them as tables), so a tag",
           "   edit on Admin > Master data flows straight into the bridge. Numbers are unchanged: the tags reproduce the old mapping exactly.",
           "   Re-running sql/09b after this file would rebuild the old tables; do not.",
           "   ===================================================================== */",
           "USE ROLE FPA_ADMIN;", "USE WAREHOUSE FPA_WH;", "USE DATABASE FPA_LAB;", "",
           "-- 0) Replace the 09b TABLES with views (no-op when they are already views). The data is fully derived; nothing is lost.",
           "EXECUTE IMMEDIATE $$",
           "DECLARE c CURSOR FOR SELECT table_name AS n FROM FPA_LAB.INFORMATION_SCHEMA.TABLES WHERE table_schema = 'PLAN' AND table_type = 'BASE TABLE'",
           "            AND table_name IN ('FCT_PNL', 'FCT_PNL_ADJUSTMENT', 'PNL_RECON');",
           "BEGIN",
           "  FOR r IN c DO",
           "    EXECUTE IMMEDIATE 'DROP TABLE FPA_LAB.PLAN.' || r.n;",
           "  END FOR;",
           "END;",
           "$$;", "",
           ATTR_BLOCK,
           "-- Shared direction function: used by PLAN.V_ACCOUNT_VARIANCE, the verify suite and mirrored one-to-one by theme.variance_direction() in the app",
           "CREATE OR REPLACE FUNCTION FPA_LAB.PLAN.UDF_VARIANCE_DIRECTION(FAVORABLE_WHEN VARCHAR, ACTUAL_AMT FLOAT, PLAN_AMT FLOAT)",
           "  RETURNS VARCHAR",
           "  AS $$ IFF(ROUND(ACTUAL_AMT - PLAN_AMT, 2) = 0, 'ON PLAN', IFF((FAVORABLE_WHEN = 'ACTUAL_ABOVE_PLAN') = (ACTUAL_AMT > PLAN_AMT), 'FAVORABLE', 'UNFAVORABLE')) $$;",
           "", PNL_BLOCK, grab("V_RECON"), TAIL_BLOCK, grab("V_PNL_MARGINS"),
           "-- grants (CREATE OR REPLACE drops them)"]
    for o in ("TABLE FPA_LAB.ADM.ACCOUNT_TYPES", "TABLE FPA_LAB.ADM.NON_GAAP_CATEGORIES", "VIEW FPA_LAB.ADM.V_ACCOUNT_ATTR", "VIEW FPA_LAB.CORE.V_GL_PNL", "VIEW FPA_LAB.PLAN.V_PNL_LINE_DIRECTION",
              "VIEW FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT", "VIEW FPA_LAB.PLAN.FCT_PNL", "VIEW FPA_LAB.PLAN.V_RECON", "VIEW FPA_LAB.PLAN.PNL_RECON", "VIEW FPA_LAB.PLAN.V_ACCOUNT_VARIANCE", "VIEW FPA_LAB.PLAN.V_PNL_MARGINS"):
        out.append(f"GRANT SELECT ON {o} TO ROLE FPA_VIEWER;")
    out.append("GRANT USAGE ON FUNCTION FPA_LAB.PLAN.UDF_VARIANCE_DIRECTION(VARCHAR, FLOAT, FLOAT) TO ROLE FPA_VIEWER;")
    out += ["", "-- Write procedure with the new master-data action UPDATE_ACCOUNT_ATTRS (FINANCE_ADMIN only; audited). Source: streamlit/sys_write.py",
            "CREATE OR REPLACE PROCEDURE FPA_LAB.ADM.SP_APP_WRITE(ACTION STRING, PAYLOAD STRING)",
            "  RETURNS STRING LANGUAGE PYTHON RUNTIME_VERSION = '3.11' PACKAGES = ('snowflake-snowpark-python') HANDLER = 'main' EXECUTE AS OWNER",
            "AS $$", code, "\ndef main(session, action, payload):\n    return run(session, action, payload)", "$$;",
            "GRANT USAGE ON PROCEDURE FPA_LAB.ADM.SP_APP_WRITE(STRING, STRING) TO ROLE FPA_APP;"]
    open(R + "/sql/32_account_attributes.sql", "w").write("\n".join(out) + "\n")


def main():
    code = open(R + "/streamlit/sys_write.py").read()
    out = ["/* =====================================================================",
           "   30_full_system.sql  --  GENERATED by scripts/build_system_sql.py. Run as FPA_ADMIN.",
           "   Finance & admin system: schemas FIN, ACCT, ADM (managed access), synthetic subledgers that tie to the GL,",
           "   plan line items below account x department, comments, versions and locks, users/roles/SoD, audit log.",
           "   Only NEW tables are created or replaced here; no existing table is changed. No user grants.",
           "   ===================================================================== */",
           "USE ROLE FPA_ADMIN;", "USE WAREHOUSE FPA_WH;", "USE DATABASE FPA_LAB;", ""]
    for sc, cmt in (("FIN", "Finance subledgers and line-item planning (synthetic)"), ("ACCT", "Accounting subledgers (synthetic)"), ("ADM", "Admin master data, versions, users, SoD, audit (synthetic)")):
        out.append(f"CREATE SCHEMA IF NOT EXISTS FPA_LAB.{sc} WITH MANAGED ACCESS COMMENT = '{cmt}';")
        for role in ("FPA_VIEWER", "FPA_AUDITOR"):
            out.append(f"GRANT USAGE ON SCHEMA FPA_LAB.{sc} TO ROLE {role};")
            out.append(f"GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.{sc} TO ROLE {role};")
            out.append(f"GRANT SELECT ON FUTURE VIEWS  IN SCHEMA FPA_LAB.{sc} TO ROLE {role};")
    out += ["", "COPY FILES INTO @FPA_LAB.RAW.LANDING/system/ FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/system/ PATTERN = '.*[.]csv';",
            "ALTER STAGE FPA_LAB.RAW.LANDING REFRESH;", ""]
    for t in S: out.append(ddl(t))
    out.append(VIEWS)
    out.append("-- Future grants cover new tables/views; re-issue explicitly for objects that already existed:")
    for t in S:
        out.append(f"GRANT SELECT ON TABLE FPA_LAB.{SCHEMA_OF[t]}.{t.upper()} TO ROLE FPA_VIEWER;")
    for v in ("FIN.V_COMMITMENT_BURN", "FIN.V_FA_RECON", "FIN.V_PLAN_ALLOC_MIX", "FIN.V_PLAN_ROLLUP", "ADM.V_USER_PERMISSIONS", "ADM.V_SOD_CONFLICTS", "ADM.V_EDIT_PERMISSION", "ACCT.V_JE_LINES"):
        out.append(f"GRANT SELECT ON VIEW FPA_LAB.{v} TO ROLE FPA_VIEWER;")
    out += ["", "-- Owner's-rights write procedure (the only write path from the app). Source: streamlit/sys_write.py",
            "CREATE OR REPLACE PROCEDURE FPA_LAB.ADM.SP_APP_WRITE(ACTION STRING, PAYLOAD STRING)",
            "  RETURNS STRING LANGUAGE PYTHON RUNTIME_VERSION = '3.11' PACKAGES = ('snowflake-snowpark-python') HANDLER = 'main' EXECUTE AS OWNER",
            "AS $$", code, "\ndef main(session, action, payload):\n    return run(session, action, payload)", "$$;",
            "GRANT USAGE ON PROCEDURE FPA_LAB.ADM.SP_APP_WRITE(STRING, STRING) TO ROLE FPA_APP;", "",
            "-- Smoke test: an edit on a LOCKED version must be rejected (writes one REJECTED audit row)",
            "CALL FPA_LAB.ADM.SP_APP_WRITE('SAVE_PLAN_LINES', '{\"user\": \"maya.lindqvist\", \"version\": \"BUDGET_FY2027\", \"period\": \"2026-02-01\", \"account_id\": \"6100\", \"dept_id\": \"GA\", \"lines\": []}');",
            "", "-- System checks (also appended to sql/14_verify.sql):", "WITH checks(check_name, actual, expected, tol) AS (", CHECKS.strip()[len("UNION ALL "):], ")",
            "SELECT check_name, ROUND(actual, 4) AS actual, expected, CASE WHEN ABS(actual - expected) <= tol THEN 'PASS' ELSE 'FAIL' END AS result FROM checks;"]
    open(R + "/sql/30_full_system.sql", "w").write("\n".join(out) + "\n")
    open(R + "/data/system/_views.sql", "w").write(VIEWS)
    build_32()


if __name__ == "__main__":
    main()
