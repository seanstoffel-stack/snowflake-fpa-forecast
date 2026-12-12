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
       IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd < 0, -d.amount_usd, 0), IFF(d.amount_usd > 0, d.amount_usd, 0)) AS debit_usd,
       IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd > 0, d.amount_usd, 0), IFF(d.amount_usd < 0, -d.amount_usd, 0)) AS credit_usd, d.memo
FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id
UNION ALL
SELECT x.je_id, x.je_id || '-OFFSET', MIN(x.period), h.offset_account_id, 'CORP', MIN(x.entity_id),
       GREATEST(SUM(x.cr) - SUM(x.dr), 0), GREATEST(SUM(x.dr) - SUM(x.cr), 0), 'Balancing entry'
FROM (SELECT d.je_id, d.period, d.entity_id,
             IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd < 0, -d.amount_usd, 0), IFF(d.amount_usd > 0, d.amount_usd, 0)) AS dr,
             IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd > 0, d.amount_usd, 0), IFF(d.amount_usd < 0, -d.amount_usd, 0)) AS cr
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


if __name__ == "__main__":
    main()
