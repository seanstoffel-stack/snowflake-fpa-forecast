#!/usr/bin/env python3
"""Static checks for the Streamlit app and the SQL scripts. Exit code 1 on any failure.

  1. No SELECT * (or alias.*) in any streamlit/ file: every app query names its columns (Snowflake best practice).
  2. sql/ has no SELECT * except the listed, justified statements (matched on file plus the first 90 characters of the statement;
     stale entries also fail, so the list cannot rot).
  3. Shared navigation: fpa_app.py renders T.page_nav(nav) once, after st.navigation and before the filter bar and the page, for every page;
     page_nav links every page in nav with st.page_link; every page file/function is registered in nav; no page file or CSS can hide the sidebar toggle.

Usage: python3 scripts/check_app_static.py
"""
import glob, os, re, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
fails = []
KEYLEN = 90


def check(ok, msg):
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


def read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


STAR = re.compile(r"(?i)(select\s+(distinct\s+)?\*|\b[a-z_]\w*\.\*(?=\s*(,|from\b|\)|$))|,\s*\*\s+from\b|\*\s+exclude\b)", re.M)
COUNT_STAR = re.compile(r"(?i)count\s*\(\s*\*\s*\)")


def star_lines(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        s = COUNT_STAR.sub("", line)
        if s.strip().startswith(("--", "#")):
            continue
        if STAR.search(s):
            out.append((i, line.strip()))
    return out


# ---- 1. app: strict
app_files = sorted(glob.glob(os.path.join(ROOT, "streamlit", "**", "*.py"), recursive=True))
bad = [(os.path.relpath(p, ROOT), i, t) for p in app_files for i, t in star_lines(open(p, encoding="utf-8").read())]
for b in bad:
    print("   star: %s:%d: %s" % (b[0], b[1], b[2][:110]))
check(not bad, "streamlit/: no SELECT * or alias.* in %d app files (%d found)" % (len(app_files), len(bad)))

# ---- 2. sql/: allowlist with reasons (file, first 90 characters of the statement, reason)
ALLOW = [
    ["sql/03_core_model.sql","CREATE OR REPLACE TABLE CORE.DIM_CUSTOMER AS SELECT * FROM RAW.CUSTOMERS;","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/03_core_model.sql","CREATE OR REPLACE TABLE CORE.FCT_CONSUMPTION AS SELECT * FROM RAW.CONSUMPTION_MONTHLY;","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/03_core_model.sql","CREATE OR REPLACE TABLE CORE.FCT_CAPACITY_CONTRACTS AS SELECT * FROM RAW.CAPACITY_CONTRACT","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/03_core_model.sql","CREATE OR REPLACE TABLE CORE.FCT_CAPACITY_BALANCES AS SELECT * FROM RAW.CAPACITY_BALANCES;","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/03_core_model.sql","CREATE OR REPLACE TABLE CORE.DIM_PRICE_LIST AS SELECT * FROM RAW.PRICE_LIST;","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/03_core_model.sql","CREATE OR REPLACE TABLE CORE.FCT_DAILY_HOSTING_SPEND AS SELECT * FROM RAW.DAILY_HOSTING_SP","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/05_governance.sql","CREATE OR REPLACE TABLE CORE.EMPLOYEES AS SELECT * FROM RAW.EMPLOYEES;   -- not granted to","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/06_snowpark_forecast.sql","SELECT 'BASE' AS scenario, * FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));","adds the scenario label to the stored procedure's result set (the procedure defines the columns)"],
    ["sql/08_ml_forecast_anomaly.sql","SELECT * FROM ML.V_ML_VS_PLAN ORDER BY period;","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/09_cortex_ai_functions.sql","CREATE OR REPLACE TABLE AI.FPA_DOCUMENTS CHANGE_TRACKING = TRUE AS SELECT * FROM FPA_LAB.R","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/09_cortex_ai_functions.sql","CREATE OR REPLACE TABLE AI.CONTRACTS AS SELECT * FROM FPA_LAB.RAW.CONTRACTS;","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/09_cortex_ai_functions.sql","SELECT * FROM AI.VARIANCE_FY2027 ORDER BY ABS(variance_usd) DESC;","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/09_cortex_ai_functions.sql","SELECT * FROM AI.VARIANCE_FY2027 WHERE ABS(variance_pct) > 0.025 AND ABS(variance_usd) > 1","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/09b_pnl_gaap_nongaap.sql","SELECT * FROM VALUES","FROM VALUES list; star expands a literal table, not a stored table"],
    ["sql/09b_pnl_gaap_nongaap.sql","), basis AS (SELECT * FROM VALUES ('GAAP'), ('NON_GAAP') AS b(basis)),","FROM VALUES list; star expands a literal table, not a stored table"],
    ["sql/09b_pnl_gaap_nongaap.sql","meas AS (SELECT * FROM VALUES ('PRODUCT_GROSS_PROFIT'), ('OPERATING_INCOME'), ('NET_INCOME","FROM VALUES list; star expands a literal table, not a stored table"],
    ["sql/09b_pnl_gaap_nongaap.sql","SELECT ROW_NUMBER() OVER (ORDER BY version, period, measure, step_order) AS row_id, r.* FR","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/09b_pnl_gaap_nongaap.sql","SELECT * FROM PLAN.V_PNL_MARGINS ORDER BY version, fiscal_year, basis;","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/09c_headcount.sql","CREATE OR REPLACE TABLE CORE.HC_ROSTER AS SELECT * FROM RAW.HC_ROSTER;            -- not g","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/09c_headcount.sql","CREATE OR REPLACE TABLE PLAN.HC_OPEN_REQS AS SELECT * FROM RAW.HC_OPEN_REQS;","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/09c_headcount.sql","CREATE OR REPLACE TABLE PLAN.HC_HIRING_PLAN AS SELECT * FROM RAW.HC_HIRING_PLAN;","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/09c_headcount.sql","CREATE OR REPLACE TABLE PLAN.HC_ATTRITION_ASSUMPTIONS AS SELECT * FROM RAW.HC_ATTRITION_AS","CTAS copy of a RAW load table into CORE/AI/PLAN; the column set is the source table by design"],
    ["sql/22_ops_modules.sql","SELECT t.*,","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","WITH b AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY reference ORDER BY value_date, bank_l","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","g AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY reference ORDER BY posting_date, gl_line_i","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","SELECT m.*,","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","SELECT *, from_booked_usd - to_booked_usd AS difference_usd,","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","SELECT e.*,","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","SELECT *, f_weekend::INT + f_after_hours::INT + f_round_amount::INT + f_manual_revenue::IN","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","SELECT *, jan_2027_usd - dec_2026_usd AS change_usd,","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","SELECT i.*, COALESCE(p.paid_usd, 0) AS paid_usd, i.amount_usd - COALESCE(p.paid_usd, 0) AS","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/22_ops_modules.sql","SELECT * FROM OPS.V_CLOSE_KPIS;","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/22_ops_modules.sql","SELECT * FROM OPS.V_RECON_SUMMARY;","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/22_ops_modules.sql","SELECT * FROM OPS.V_P2P_BOTTLENECKS ORDER BY avg_wait_days DESC LIMIT 5;","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/23_ops_controls.sql","SELECT * FROM CTRL.ACCESS_REVIEW_SNAPSHOT","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/23_ops_controls.sql","LEFT JOIN (SELECT * FROM CTRL.CONTROL_TEST_RESULTS QUALIFY ROW_NUMBER() OVER (PARTITION BY","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/23_ops_controls.sql","SELECT * FROM FPA_LAB.CTRL.APPROVAL_LOG ORDER BY attempt_ts;","run-by-hand preview at the end of a setup script (not an app query and not a stored object)"],
    ["sql/32_account_attributes.sql","SELECT * FROM VALUES","FROM VALUES list; star expands a literal table, not a stored table"],
    ["sql/32_account_attributes.sql","), basis AS (SELECT * FROM VALUES ('GAAP'), ('NON_GAAP') AS b(basis)),","FROM VALUES list; star expands a literal table, not a stored table"],
    ["sql/32_account_attributes.sql","meas AS (SELECT * FROM VALUES ('PRODUCT_GROSS_PROFIT'), ('OPERATING_INCOME'), ('NET_INCOME","FROM VALUES list; star expands a literal table, not a stored table"],
    ["sql/32_account_attributes.sql","SELECT ROW_NUMBER() OVER (ORDER BY version, period, measure, step_order) AS row_id, r.* FR","view definition that keeps every column of its base and appends computed columns; the full column set is the point"],
    ["sql/14_verify.sql","UNION ALL SELECT 'ACCT displayed variances = rounded actual minus rounded comparator: reve","verification check that filters its own CTE; a check query, not an app query or stored object"],
    ["sql/14_verify.sql","UNION ALL SELECT 'ACCT displayed variances = rounded actual minus rounded plan: Q3 FY2027 ","verification check that filters its own CTE; a check query, not an app query or stored object"],
    ["sql/account_checks.sql","UNION ALL SELECT 'ACCT displayed variances = rounded actual minus rounded comparator: reve","verification check that filters its own CTE; a check query, not an app query or stored object"],
    ["sql/account_checks.sql","UNION ALL SELECT 'ACCT displayed variances = rounded actual minus rounded plan: Q3 FY2027 ","verification check that filters its own CTE; a check query, not an app query or stored object"],
]
allow = {(f, t): why for f, t, why in ALLOW}
seen = set()
unlisted = []
for p in sorted(glob.glob(os.path.join(ROOT, "sql", "*.sql"))):
    rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
    for i, t in star_lines(open(p, encoding="utf-8").read()):
        if (rel, t[:KEYLEN]) in allow:
            seen.add((rel, t[:KEYLEN]))
        else:
            unlisted.append((rel, i, t))
for u in unlisted:
    print("   unlisted star: %s:%d: %s" % (u[0], u[1], u[2][:110]))
check(not unlisted, "sql/: every SELECT * is on the justified allowlist (%d unlisted)" % len(unlisted))
stale = sorted(set(allow) - seen)
for s in stale:
    print("   stale allowlist entry: %s: %s" % (s[0], s[1][:100]))
check(not stale, "sql/: no stale allowlist entries (%d allowlisted statements, all still present)" % len(allow))

# ---- 3. shared navigation on every page
app = read("streamlit/fpa_app.py")
theme = read("streamlit/theme.py")
i_nav = app.find("_pg = st.navigation(")
i_pn = app.find("T.page_nav(nav)")
i_tf = app.find("T.top_filters(")
i_run = app.find("_pg.run()")
check(app.count("T.page_nav(nav)") == 1 and 0 < i_nav < i_pn < i_tf < i_run,
      "fpa_app.py: T.page_nav(nav) runs once, after st.navigation and before the filter bar and _pg.run() (so every page gets it)")
m = re.search(r"def page_nav\(nav.*?\n\n\n", theme, re.S)
body = m.group(0).split('"""', 2)[-1] if m else ""
check("nav.items()" in body and ".page_link(p)" in body and " if " not in body,
      "theme.page_nav: links every page in nav with st.page_link (no filtering)")
funcs = set(re.findall(r"^def (page_\w+)\(", app, re.M))
reg = set(re.findall(r"st\.Page\((page_\w+)", app))
check(funcs == reg and funcs, "fpa_app.py: every page_* function is registered in nav (%d of %d)" % (len(reg), len(funcs)))
sysf = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "streamlit", "sys_pages", "*.py")) if not os.path.basename(p).startswith("_"))
sysreg = set(re.findall(r'_sp\("([\w.]+\.py)"', app))
check(set(sysf) == sysreg, "fpa_app.py: every sys_pages file is registered in nav (%d of %d)" % (len(sysreg & set(sysf)), len(sysf)))
check('glob.glob(os.path.join(_here, "ops_pages", "*.py"))' in app and 'nav["Accounting"] = [st.Page(os.path.relpath(p, _here)) for p in ops' in app,
      "fpa_app.py: every ops_pages file is registered in nav through the glob")
pagefiles = [p for p in app_files if os.sep + "sys_pages" + os.sep in p or os.sep + "ops_pages" + os.sep in p]
offenders = [os.path.relpath(p, ROOT) for p in pagefiles if re.search(r"st\.(set_page_config|navigation)\(", open(p, encoding="utf-8").read())]
check(not offenders, "page files do not call st.set_page_config or st.navigation themselves (%d page files; offenders: %s)" % (len(pagefiles), offenders or "none"))
css_all = "\n".join(open(p, encoding="utf-8").read() for p in app_files)
hide = re.findall(r"(?is)(stExpandSidebarButton|stSidebarCollapsedControl|stSidebarCollapseButton|stHeader|stSidebar)[^{}]*\{[^}]*(display\s*:\s*none|visibility\s*:\s*hidden)", css_all)
check(not hide, "no CSS hides the sidebar, its toggle or the header (%d rules)" % len(hide))
check('[data-testid="stExpandSidebarButton"]' in theme and "display: flex !important; visibility: visible !important" in theme,
      "theme.py: CSS forces the sidebar toggle visible")
check(re.search(r"\.sj-appbar \{[^}]*background: transparent;[^}]*pointer-events: none", theme) is not None,
      "theme.py: the app bar is transparent and click-through, so it cannot cover the sidebar toggle")
check('initial_sidebar_state="auto"' in app, 'fpa_app.py: initial_sidebar_state="auto" (open on desktop, behind the toggle on a phone)')

print("\nFAILS %d" % len(fails))
sys.exit(1 if fails else 0)
