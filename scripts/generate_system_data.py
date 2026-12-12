"""Synthetic finance & admin system data (deterministic, seed 2027). Writes data/system/*.csv and data/system/_schema.json.
Every subledger that overlaps the GL is split so it ties EXACTLY (to the cent) to CORE.FCT_GL_ACTUALS / budget cells:
  ACCT.GL_DETAIL      transaction lines per (period, account, dept) = GL actuals cell
  FIN.CLOUD_SPEND     vendor x category per (period, hosting account, dept) = GL cell (5000-5030, 6700)
  PLAN.PLAN_LINE_ITEMS line items per (version, period, account, dept) = plan cell (BUDGET_FY2027, FCST_Q3_FY2027, WIP)
All names are fictional."""
import json, os, random
from collections import defaultdict
import numpy as np, pandas as pd

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); D = R + "/data"; O = D + "/system"
os.makedirs(O, exist_ok=True)
rng = random.Random(2027); np.random.seed(2027)
rd = lambda p: pd.read_csv(p, dtype={"ACCOUNT_ID": str})
GL = pd.concat([rd(D + "/gl_actuals.csv"), rd(D + "/incoming/gl_actuals_2027_01.csv")], ignore_index=True)
BUD = rd(D + "/budget_fy2027.csv"); PV = rd(D + "/plan_versions_fy2027.csv")
CONS = pd.read_csv(D + "/consumption_monthly.csv"); CUST = pd.read_csv(D + "/customers.csv")
ROS = pd.read_csv(D + "/headcount/hc_roster.csv"); REQS = pd.read_csv(D + "/headcount/hc_open_reqs.csv")
VEND = pd.read_csv(D + "/ops/vendors.csv"); DRV = pd.read_csv(D + "/drivers.csv"); CONTR = pd.read_csv(D + "/capacity_contracts.csv")
SCHEMA = {}

def cents(x): return int(round(float(x) * 100))
def split(total, weights):
    """split total (dollars) by weights into cent-exact parts that sum to total"""
    t = cents(total); w = np.array(weights, float); w = w / w.sum() if w.sum() else np.ones(len(w)) / len(w)
    parts = [int(np.floor(t * x)) for x in w]; parts[-1] += t - sum(parts)
    return [p / 100 for p in parts]
def fy(p): p = pd.Timestamp(p); return p.year + (1 if p.month >= 2 else 0)
def fq(p): p = pd.Timestamp(p); return ((p.month - 2) % 12) // 3 + 1
def out(name, rows, cols):
    df = pd.DataFrame(rows, columns=[c for c, _ in cols]); df.to_csv(f"{O}/{name}.csv", index=False); SCHEMA[name] = cols; return df

V, N, D2, TS, B, I = "VARCHAR", "NUMBER(18,2)", "DATE", "TIMESTAMP_NTZ", "BOOLEAN", "NUMBER(18,0)"
F6 = "NUMBER(18,6)"

# ------------------------------------------------------------------ ADMIN: entities, departments, cost centers, accounts
ENT = [("SFJR-US", "Snowflake Jr. Inc.", "United States", "USD", None, "Parent", "US-FED", "AMER"),
       ("SFJR-UK", "Snowflake Jr. UK Ltd", "United Kingdom", "GBP", "SFJR-US", "Full", "UK", "EMEA"),
       ("SFJR-NL", "Snowflake Jr. B.V.", "Netherlands", "EUR", "SFJR-US", "Full", "NL", "EMEA"),
       ("SFJR-DE", "Snowflake Jr. GmbH", "Germany", "EUR", "SFJR-NL", "Full", "DE", "EMEA"),
       ("SFJR-AU", "Snowflake Jr. Pty Ltd", "Australia", "AUD", "SFJR-US", "Full", "AU", "APAC"),
       ("SFJR-JP", "Snowflake Jr. G.K.", "Japan", "JPY", "SFJR-US", "Full", "JP", "APAC")]
out("entities", ENT, [("ENTITY_ID", V), ("ENTITY_NAME", V), ("COUNTRY", V), ("FUNCTIONAL_CCY", V), ("PARENT_ENTITY_ID", V), ("CONSOLIDATION", V), ("TAX_JURISDICTION", V), ("REGION", V)])
USERS = [("maya.lindqvist", "Maya Lindqvist", "Director, FP&A", "GA", "PLANNER"), ("theo.okafor", "Theo Okafor", "Senior Financial Analyst", "GA", "PLANNER"),
         ("priya.raman", "Priya Raman", "Corporate Controller", "GA", "CONTROLLER"), ("lucas.moreau", "Lucas Moreau", "Accounting Manager", "GA", "APPROVER"),
         ("nina.sato", "Nina Sato", "Staff Accountant", "GA", "PREPARER"), ("omar.haddad", "Omar Haddad", "Senior Accountant", "GA", "PREPARER"),
         ("grace.ellison", "Grace Ellison", "VP Sales", "SALES", "BUDGET_OWNER"), ("diego.marin", "Diego Marin", "VP Marketing", "MARKETING", "BUDGET_OWNER"),
         ("hana.kim", "Hana Kim", "VP Engineering", "RND", "BUDGET_OWNER"), ("samuel.price", "Samuel Price", "VP Customer Support", "SUPPORT", "BUDGET_OWNER"),
         ("ines.duarte", "Ines Duarte", "VP Professional Services", "PROSERV", "BUDGET_OWNER"), ("victor.chen", "Victor Chen", "Chief Financial Officer", "GA", "FINANCE_ADMIN"),
         ("leah.brandt", "Leah Brandt", "Treasury Manager", "GA", "TREASURY"), ("ravi.menon", "Ravi Menon", "Tax Director", "GA", "TAX"),
         ("elena.petrova", "Elena Petrova", "Finance Systems Lead", "GA", "SYSTEM_ADMIN"), ("ada.walsh", "Ada Walsh", "Internal Audit (read only)", "GA", "AUDITOR")]
VP = {"SALES": "grace.ellison", "MARKETING": "diego.marin", "RND": "hana.kim", "SUPPORT": "samuel.price", "PROSERV": "ines.duarte", "GA": "victor.chen", "CORP": "victor.chen"}
DEPTS = [("SALES", "Sales", "Go-to-market", "S&M", "Sales", "OPEX", 10), ("MARKETING", "Marketing", "Go-to-market", "S&M", "Marketing", "OPEX", 20),
         ("RND", "Research & Development", "Product & Engineering", "R&D", "Engineering", "OPEX", 30), ("GA", "General & Administrative", "G&A", "G&A", "Finance, legal, people", "OPEX", 40),
         ("SUPPORT", "Customer Support & SRE", "Cost of revenue", "COGS", "Support and platform reliability", "COGS", 50),
         ("PROSERV", "Professional Services", "Cost of revenue", "COGS", "Services delivery", "COGS", 60), ("CORP", "Corporate (revenue, hosting, other)", "Corporate", "Corporate", "Company-level ledgers", "MIXED", 70)]
out("departments", [(d, n, g, x, f, o, VP[d], "TOTAL", s) for d, n, g, x, f, o, s in DEPTS],
    [("DEPT_ID", V), ("DEPT_NAME", V), ("DEPT_GROUP", V), ("EXTERNAL_ROLLUP", V), ("FUNCTION", V), ("OPEX_COGS", V), ("VP_OWNER", V), ("PARENT_DEPT", V), ("SORT_ORDER", I)])
REG_ENT = {"AMER": "SFJR-US", "EMEA": "SFJR-UK", "APAC": "SFJR-AU"}
CC = []
for d, *_ in DEPTS:
    for r in (["AMER"] if d == "CORP" else ["AMER", "EMEA", "APAC"]):
        ent = "SFJR-NL" if (d in ("RND", "SUPPORT") and r == "EMEA") else REG_ENT[r]
        CC.append((f"{d}-{r}", f"{d.title()} {r}", d, r, ent, VP[d]))
out("cost_centers", CC, [("COST_CENTER", V), ("COST_CENTER_NAME", V), ("DEPT_ID", V), ("REGION", V), ("ENTITY_ID", V), ("OWNER", V)])
CC_ENT = {c[0]: c[4] for c in CC}
core = open(R + "/sql/03_core_model.sql").read()
import re
ACC = re.findall(r"\('(\d{4})','([^']*)','([^']*)','(\w+)',(\d+),(NULL|'\w+')\)", core)
EXT = {"Product revenue": "Product revenue", "Professional services revenue": "Professional services and other revenue", "Cost of product revenue": "Cost of revenue - product",
       "Cost of services revenue": "Cost of revenue - professional services", "Amortization of acquired intangibles": "Allocated by function", "People cost": "Allocated by function",
       "Stock-based compensation": "Allocated by function", "Other opex": "Allocated by function", "Interest income": "Interest income", "Acquisition, restructuring and impairment": "Allocated by function", "Income taxes": "Provision for income taxes"}
# Account attributes. account_type is one of the ten types below; normal_balance and favorable_when are DERIVED from the type
# (the same lookup is ADM.ACCOUNT_TYPES in sql/32). Non-GAAP treatment is two tags per account: non_gaap_adjustment (Y/N) and
# non_gaap_category (SBC, Amortization of acquired intangibles, Acquisition-related, Restructuring, Other).
ACCOUNT_TYPES = {  # type: (normal balance, favorable when)
    "REVENUE": ("CREDIT", "ACTUAL_ABOVE_PLAN"), "CONTRA_REVENUE": ("DEBIT", "ACTUAL_BELOW_PLAN"), "COGS": ("DEBIT", "ACTUAL_BELOW_PLAN"),
    "OPEX": ("DEBIT", "ACTUAL_BELOW_PLAN"), "OTHER_INCOME": ("CREDIT", "ACTUAL_ABOVE_PLAN"), "OTHER_EXPENSE": ("DEBIT", "ACTUAL_BELOW_PLAN"),
    "TAX": ("DEBIT", "ACTUAL_BELOW_PLAN"), "ASSET": ("DEBIT", "ACTUAL_ABOVE_PLAN"), "LIABILITY": ("CREDIT", "ACTUAL_BELOW_PLAN"), "EQUITY": ("CREDIT", "ACTUAL_ABOVE_PLAN")}
CATEGORY = {"SBC_RELATED": "SBC", "AMORT_INTANGIBLES": "Amortization of acquired intangibles", "ACQ_RELATED": "Acquisition-related",
            "RESTRUCTURING": "Restructuring", "OFFICE_IMPAIRMENT": "Other"}
CORE_TYPE = {"REVENUE": "REVENUE", "COGS": "COGS", "OPEX": "OPEX", "SBC": "OPEX"}


def acc_row(a, n, typ, stmt, line, ext, adj, owner, sort, nb=None):
    nb0, fav = ACCOUNT_TYPES[typ]
    return (a, n, typ, nb or nb0, fav, stmt, line, ext, "Y" if adj else "N", CATEGORY[adj] if adj else None, True, owner, sort)


acc_rows = []
for a, n, line, t, s, adj in ACC:
    typ = {"7000": "OTHER_INCOME", "7500": "TAX"}.get(a) or CORE_TYPE[t]
    acc_rows.append(acc_row(a, n, typ, "IS", line, EXT.get(line, line), adj.strip("'") if adj != "NULL" else None, "maya.lindqvist" if t != "OTHER" else "priya.raman", int(s)))
for a, n, t, nb, line, s in [("1000", "Cash and cash equivalents", "ASSET", "DEBIT", "Cash", 100), ("1010", "Short-term investments", "ASSET", "DEBIT", "Investments", 101),
                             ("1200", "Accounts receivable", "ASSET", "DEBIT", "Accounts receivable", 102), ("1300", "Prepaid expenses", "ASSET", "DEBIT", "Prepaids and other", 103),
                             ("1500", "Property and equipment", "ASSET", "DEBIT", "Property and equipment, net", 104), ("1510", "Accumulated depreciation", "ASSET", "CREDIT", "Property and equipment, net", 105),
                             ("1600", "Operating lease right-of-use assets", "ASSET", "DEBIT", "ROU assets", 106), ("2000", "Accounts payable", "LIABILITY", "CREDIT", "Accounts payable", 110),
                             ("2100", "Accrued expenses", "LIABILITY", "CREDIT", "Accrued expenses", 111), ("2200", "Accrued compensation", "LIABILITY", "CREDIT", "Accrued expenses", 112),
                             ("2300", "Deferred revenue", "LIABILITY", "CREDIT", "Deferred revenue", 113), ("2400", "Operating lease liabilities", "LIABILITY", "CREDIT", "Operating lease liabilities", 114),
                             ("2500", "Indirect taxes payable", "LIABILITY", "CREDIT", "Accrued expenses", 115), ("2600", "Income taxes payable", "LIABILITY", "CREDIT", "Accrued expenses", 116),
                             ("3000", "Additional paid-in capital", "EQUITY", "CREDIT", "Stockholders' equity", 120)]:
    acc_rows.append(acc_row(a, n, t, "BS", line, line, None, "priya.raman", s, nb))      # 1510 is a contra-asset: its normal balance is CREDIT by exception
acc_rows.append(acc_row("6900", "Depreciation and amortization (memo: mapped, not posted in the GL extract)", "OPEX", "MEMO", "Depreciation (memo)", "Allocated by function", None, "priya.raman", 130))
out("accounts", acc_rows, [("ACCOUNT_ID", V), ("ACCOUNT_NAME", V), ("ACCOUNT_TYPE", V), ("NORMAL_BALANCE", V), ("FAVORABLE_WHEN", V), ("STATEMENT", V), ("STATEMENT_LINE", V), ("EXTERNAL_LINE", V),
                           ("NON_GAAP_ADJUSTMENT", V), ("NON_GAAP_CATEGORY", V), ("SOX_IN_SCOPE", B), ("OWNER", V), ("SORT_ORDER", I)])
ROLE_DEF = [("PLANNER", "Edit plan line items in open versions, comment", "FPA_APP", True, True, False, False, False, False),
            ("BUDGET_OWNER", "View own department, edit own department line items in open versions, comment", "FPA_EMEA_OWNER", True, True, False, False, False, False),
            ("PREPARER", "Prepare manual journal entries", "FPA_OPS_PREPARER", True, False, True, False, False, False),
            ("APPROVER", "Approve or reject manual journal entries", "FPA_OPS_APPROVER", True, False, False, True, False, False),
            ("CONTROLLER", "Approve JEs, lock and unlock versions", "FPA_OPS_APPROVER", True, False, False, True, True, False),
            ("FINANCE_ADMIN", "Create, copy, lock and unlock versions", "FPA_ADMIN", True, True, False, False, True, False),
            ("TREASURY", "View treasury, prepare cash entries", "FPA_OPS_PREPARER", True, False, True, False, False, False),
            ("TAX", "View tax, prepare tax entries", "FPA_OPS_PREPARER", True, False, True, False, False, False),
            ("SYSTEM_ADMIN", "Administer users, roles and master data (no financial posting)", "FPA_ADMIN", True, False, False, False, False, True),
            ("AUDITOR", "Read-only access to evidence", "FPA_AUDITOR", True, False, False, False, False, False)]
out("app_roles", ROLE_DEF, [("APP_ROLE", V), ("DESCRIPTION", V), ("SNOWFLAKE_ROLE", V), ("CAN_VIEW", B), ("CAN_PLAN", B), ("CAN_PREPARE_JE", B), ("CAN_APPROVE_JE", B), ("CAN_LOCK_VERSION", B), ("CAN_ADMIN_USERS", B)])
urows, uroles = [], []
for i, (u, n, t, d, r) in enumerate(USERS):
    urows.append((u, n, f"{u}@snowflakejr.example", t, d, "ACTIVE", "victor.chen" if u != "victor.chen" else None, f"2027-01-{10 + i % 18:02d} 09:{i:02d}:00", True))
    uroles.append((u, r, "elena.petrova", "2026-02-02"))
uroles.append(("omar.haddad", "APPROVER", "elena.petrova", "2026-11-03"))   # seeded SoD conflict: preparer + approver
uroles.append(("elena.petrova", "FINANCE_ADMIN", "victor.chen", "2026-06-15"))  # seeded: admin of users who can also lock versions
out("app_users", urows, [("USER_ID", V), ("DISPLAY_NAME", V), ("EMAIL", V), ("TITLE", V), ("DEPT_ID", V), ("STATUS", V), ("MANAGER_ID", V), ("LAST_LOGIN", TS), ("MFA_ENABLED", B)])
out("user_roles", uroles, [("USER_ID", V), ("APP_ROLE", V), ("GRANTED_BY", V), ("GRANTED_AT", D2)])
out("sod_rules", [("SOD-01", "CAN_PREPARE_JE", "CAN_APPROVE_JE", "High", "Same person can prepare and approve a journal entry"),
                  ("SOD-02", "CAN_ADMIN_USERS", "CAN_LOCK_VERSION", "High", "User administrator can also unlock approved plan versions"),
                  ("SOD-03", "CAN_PLAN", "CAN_LOCK_VERSION", "Medium", "Planner can unlock the version they edit"),
                  ("SOD-04", "CAN_ADMIN_USERS", "CAN_APPROVE_JE", "High", "User administrator can approve journal entries")],
    [("RULE_ID", V), ("PERMISSION_A", V), ("PERMISSION_B", V), ("RISK", V), ("DESCRIPTION", V)])
ar = []
for q, dt in (("FY2027-Q2", "2026-08-20"), ("FY2027-Q3", "2026-11-18")):
    for u, r, *_ in uroles:
        dec = "PENDING" if (q == "FY2027-Q3" and u in ("omar.haddad", "elena.petrova")) else "KEEP"
        ar.append((f"AR-{q}-{u}-{r}", q, u, r, "priya.raman" if r not in ("SYSTEM_ADMIN",) else "victor.chen", dec, None if dec == "PENDING" else dt))
out("access_reviews", ar, [("REVIEW_ID", V), ("REVIEW_PERIOD", V), ("USER_ID", V), ("APP_ROLE", V), ("REVIEWER", V), ("DECISION", V), ("DECIDED_AT", D2)])
IT = [("ITGC-AC-01", "Access", "Quarterly user access review of finance app roles", "Quarterly", "priya.raman", "Collected", "2026-11-18", "PASS"),
      ("ITGC-AC-02", "Access", "New user provisioning requires manager approval", "Per event", "elena.petrova", "Collected", "2026-12-01", "PASS"),
      ("ITGC-AC-03", "Access", "Terminated users removed within 24 hours", "Per event", "elena.petrova", "Collected", "2026-12-01", "PASS"),
      ("ITGC-AC-04", "Access", "Privileged roles (FPA_ADMIN) limited and reviewed", "Quarterly", "victor.chen", "Pending", "2026-08-20", "OPEN"),
      ("ITGC-AC-05", "Access", "Segregation-of-duties conflicts resolved or mitigated", "Quarterly", "priya.raman", "Exception", "2026-11-18", "EXCEPTION"),
      ("ITGC-CM-01", "Change", "App and SQL changes deployed only from main via Git (no direct edits)", "Per change", "elena.petrova", "Collected", "2026-12-11", "PASS"),
      ("ITGC-CM-02", "Change", "Changes peer-reviewed and tested before deploy", "Per change", "elena.petrova", "Collected", "2026-12-11", "PASS"),
      ("ITGC-CM-03", "Change", "Plan version locks and unlocks logged", "Per event", "maya.lindqvist", "Collected", "2026-12-11", "PASS"),
      ("ITGC-OP-01", "Operations", "Daily load jobs monitored; failures resolved", "Daily", "elena.petrova", "Collected", "2026-12-10", "PASS"),
      ("ITGC-OP-02", "Operations", "Backups and Time Travel retention verified", "Quarterly", "elena.petrova", "Pending", "2026-09-30", "OPEN"),
      ("ITGC-SD-01", "SDLC", "AI agents read-only; every tool call logged", "Continuous", "elena.petrova", "Collected", "2026-12-11", "PASS"),
      ("ITGC-SD-02", "SDLC", "Manual JE approval enforced in workflow (preparer != approver)", "Per event", "priya.raman", "Collected", "2026-12-11", "PASS")]
out("itgc_controls", IT, [("CONTROL_ID", V), ("DOMAIN", V), ("CONTROL_NAME", V), ("FREQUENCY", V), ("OWNER", V), ("EVIDENCE_STATUS", V), ("LAST_TESTED", D2), ("RESULT", V)])
out("security_policies", [("CORE.MP_COMPENSATION", "MASKING", "CORE.EMPLOYEES / roster", "salary columns", "Full value for FPA_ADMIN; salary bands for budget owners; NULL otherwise"),
                          ("CORE.MP_PCT", "MASKING", "CORE roster", "bonus / benefits %", "Full value for FPA_ADMIN only"),
                          ("CORE.RAP_REGION", "ROW ACCESS", "CORE roster views", "REGION", "FPA_EMEA_OWNER sees EMEA rows only; admins and viewers see all"),
                          ("Managed access schemas", "SCHEMA", "RAW, CORE, PLAN, OPS, CTRL, FIN, ACCT, ADM", "-", "Only FPA_ADMIN issues grants; object owners cannot re-grant"),
                          ("Write procedures", "PROCEDURE", "ADM.SP_SAVE_PLAN_LINES, SP_ADD_COMMENT, SP_SET_COMMENT_STATUS, SP_VERSION_ACTION", "-", "Owner's rights; check version lock and app role; every call writes ADM.AUDIT_LOG")],
    [("POLICY_NAME", V), ("POLICY_TYPE", V), ("APPLIES_TO", V), ("COLUMN_OR_KEY", V), ("LOGIC", V)])

# ------------------------------------------------------------------ versions
VERS = [("ACTUAL", "ACTUALS", None, "LOCKED", None, "system", "2023-02-01", "system", "2027-02-04", "Closed books"),
        ("BUDGET_FY2027", "BUDGET", 2027, "LOCKED", None, "maya.lindqvist", "2025-12-01", "victor.chen", "2026-01-28", "Board-approved FY2027 Base budget"),
        ("BUDGET_FY2027_LOW", "BUDGET_CASE", 2027, "LOCKED", "BUDGET_FY2027", "maya.lindqvist", "2026-01-10", "victor.chen", "2026-01-28", "Low case"),
        ("BUDGET_FY2027_HIGH", "BUDGET_CASE", 2027, "LOCKED", "BUDGET_FY2027", "maya.lindqvist", "2026-01-10", "victor.chen", "2026-01-28", "High case"),
        ("FCST_Q2_FY2027", "FORECAST", 2027, "LOCKED", "BUDGET_FY2027", "theo.okafor", "2026-08-05", "priya.raman", "2026-08-25", "Forecast at Q2 close"),
        ("FCST_Q3_FY2027", "FORECAST", 2027, "LOCKED", "FCST_Q2_FY2027", "theo.okafor", "2026-11-04", "priya.raman", "2026-11-24", "Forecast at Q3 close"),
        ("FCST_Q4_FY2027_WIP", "FORECAST", 2027, "OPEN", "FCST_Q3_FY2027", "theo.okafor", "2027-02-02", None, None, "Working forecast at Q4 close (open for input)"),
        ("FORECAST_BASE", "MODEL", 2028, "LOCKED", None, "system", "2026-12-01", "system", "2026-12-01", "Driver model FY2028-FY2030")]
out("versions", VERS, [("VERSION_ID", V), ("VERSION_TYPE", V), ("FISCAL_YEAR", I), ("STATUS", V), ("COPIED_FROM", V), ("CREATED_BY", V), ("CREATED_AT", D2), ("LOCKED_BY", V), ("LOCKED_AT", D2), ("DESCRIPTION", V)])

# ------------------------------------------------------------------ cloud spend (ties to GL hosting cells)
CAT = {"5000": [("Compute instances", .50, "instance-hours", .92), ("Memory-optimized & cache instances", .14, "GB-hours", .011), ("Managed databases & metadata", .08, "vCPU-hours", .38),
                ("Networking & load balancing", .06, "LCU-hours", .024), ("Support plans & marketplace", .05, "USD", 1.0), ("Committed-use & reserved amortization", .17, "USD", 1.0)],
       "5010": [("Object storage", .68, "TB-months", 21.5), ("Block storage", .32, "GB-months", .085)], "5020": [("Data transfer & egress", 1.0, "TB", 62.0)],
       "5030": [("GPU & AI accelerators", 1.0, "GPU-hours", 3.4)],
       "6700": [("Compute instances", .45, "instance-hours", .92), ("Memory-optimized & cache instances", .10, "GB-hours", .011), ("GPU & AI accelerators", .12, "GPU-hours", 3.4),
                ("Object storage", .10, "TB-months", 21.5), ("Block storage", .10, "GB-months", .085), ("Data transfer & egress", .06, "TB", 62.0), ("Networking & load balancing", .07, "LCU-hours", .024)]}
_NR = np.random.default_rng(777)
_NOISE = {}
_P0 = pd.Timestamp("2023-02-01")
def RATE_TREND(period, cat, vendor):
    """Unit prices drift down over the window (committed-use discounts, instance generations, GPU price cuts) with +/-1.2% monthly noise; mix stays constant."""
    t = (pd.Timestamp(period).year - _P0.year) * 12 + pd.Timestamp(period).month - _P0.month
    k = (t, cat, vendor)
    if k not in _NOISE: _NOISE[k] = 1 + _NR.uniform(-.012, .012)
    slope = .22 if cat.startswith("GPU") else .12 if cat.startswith("Compute") else .07
    step = .03 if (t >= 28 and vendor == "AWS") else 0.0     # larger committed-use tier from mid-2025
    return (1 - slope * t / 47 - step) * _NOISE[k]
VMIX = {"AWS": .72, "AZURE": .18, "GCP": .10}; VADJ = {"AWS": 1.0, "AZURE": 1.06, "GCP": .97}
cloud = []
for _, g in GL[GL.ACCOUNT_ID.isin(CAT)].iterrows():
    keys, w = [], []
    for c, cw, unit, rate in CAT[g.ACCOUNT_ID]:
        for v, vw in VMIX.items():
            keys.append((c, unit, rate, v)); w.append(cw * vw * (1 + .08 * np.sin(pd.Timestamp(g.PERIOD).month + len(v))))
    for (c, unit, rate, v), amt in zip(keys, split(g.AMOUNT_USD, w)):
        r = rate * VADJ[v] * RATE_TREND(g.PERIOD, c, v)
        cloud.append((g.PERIOD, v, c, g.ACCOUNT_ID, g.DEPT_ID, round(amt / r, 2) if unit != "USD" else round(amt, 2), unit, round(r, 6),
                      "COMMITTED" if c.startswith("Committed") else "ON_DEMAND", amt))
CS = out("cloud_spend", cloud, [("PERIOD", D2), ("VENDOR", V), ("CATEGORY", V), ("ACCOUNT_ID", V), ("DEPT_ID", V), ("USAGE_QTY", N), ("USAGE_UNIT", V), ("UNIT_RATE_USD", F6), ("PRICING", V), ("AMOUNT_USD", N)])
yr = CS[CS.PERIOD >= "2026-02-01"].groupby("VENDOR").AMOUNT_USD.sum()
out("cloud_commitments", [("CMT-AWS-2023", "AWS", "2023-06-01", "2028-05-31", round(yr["AWS"] * 4.3, -4), "Aggregate spend commitment, no annual minimum; shortfall payable at end (mirrors a 10-K disclosed structure)"),
                          ("CMT-AZURE-2025", "AZURE", "2025-11-01", "2030-10-31", round(yr["AZURE"] * 5.6, -4), "Aggregate spend commitment over five years; up to 20% creditable for 12 months after end"),
                          ("CMT-GCP-2024", "GCP", "2024-08-01", "2027-07-31", round(yr["GCP"] * 2.9, -4), "Committed-use discount agreement, three years")],
    [("COMMITMENT_ID", V), ("VENDOR", V), ("START_DATE", D2), ("END_DATE", D2), ("TOTAL_COMMIT_USD", N), ("TERMS", V)])

# ------------------------------------------------------------------ employees, leases, prepaids, investments (feed GL detail)
emp = ROS.copy()
mgr = {}
for d, g in emp.groupby("DEPT_ID"):
    ms = g[g.JOB_LEVEL.str.startswith("M")].EMPLOYEE_ID.tolist() or [g.EMPLOYEE_ID.iloc[0]]
    for i, e in enumerate(g.EMPLOYEE_ID):
        mgr[e] = None if e == ms[0] else (ms[0] if e in ms else ms[i % len(ms)])
emp["MANAGER_ID"] = emp.EMPLOYEE_ID.map(mgr)
emp["COST_CENTER"] = emp.DEPT_ID + "-" + emp.REGION
emp["ENTITY_ID"] = emp.COST_CENTER.map(CC_ENT)
emp["VP_OWNER"] = emp.DEPT_ID.map(VP)
emp["RAMP_MONTHS"] = np.where(emp.DEPT_ID == "SALES", 6, np.where(emp.DEPT_ID == "RND", 3, 2))
emp["ANNUAL_QUOTA_USD"] = np.where(emp.JOB_TITLE.str.contains("Account Exec|Sales Manager"), 1_200_000.0, 0.0)
out("employee_attributes", emp[["EMPLOYEE_ID", "MANAGER_ID", "COST_CENTER", "ENTITY_ID", "VP_OWNER", "RAMP_MONTHS", "ANNUAL_QUOTA_USD"]].values.tolist(),
    [("EMPLOYEE_ID", V), ("MANAGER_ID", V), ("COST_CENTER", V), ("ENTITY_ID", V), ("VP_OWNER", V), ("RAMP_MONTHS", I), ("ANNUAL_QUOTA_USD", N)])
emp["MONTHLY_LOADED"] = emp.BASE_SALARY_USD * (1 + emp.BONUS_TARGET_PCT * .5 + emp.BENEFITS_LOAD_PCT) / 12
emp["MONTHLY_SBC"] = emp.SBC_GRANT_USD / (emp.SBC_VEST_YEARS * 12)

LEASES = [("LS-SM01", "SFJR-US", "San Mateo, CA", "2023-02-01", 84, 21000.0, .055), ("LS-NY01", "SFJR-US", "New York, NY", "2023-02-01", 60, 14000.0, .055),
          ("LS-LN01", "SFJR-UK", "London, UK", "2023-02-01", 60, 9000.0, .06), ("LS-BE01", "SFJR-NL", "Berlin, DE", "2024-02-01", 60, 7500.0, .05),
          ("LS-SY01", "SFJR-AU", "Sydney, AU", "2024-08-01", 36, 3200.0, .065)]
lease_sched, lease_cost = [], defaultdict(float)
PERIODS = sorted(GL.PERIOD.unique())
for lid, ent, loc, st, term, pay, rate in LEASES:
    r = rate / 12; pv = pay * (1 - (1 + r) ** -term) / r; liab = pv; rou = pv; s = pd.Timestamp(st)
    for k in range(term):
        p = (s + pd.DateOffset(months=k)).strftime("%Y-%m-%d")
        interest = liab * r; liab = liab + interest - pay; sl = pay; rou = rou - (sl - interest)
        lease_sched.append((lid, p, round(pay, 2), round(interest, 2), round(pay - interest, 2), round(max(liab, 0), 2), round(max(rou, 0), 2), round(sl, 2)))
        lease_cost[p] += sl
out("leases", [(l[0], l[1], l[2], l[3], l[4], l[5], l[6], "Operating") for l in LEASES],
    [("LEASE_ID", V), ("ENTITY_ID", V), ("LOCATION", V), ("COMMENCEMENT_DATE", D2), ("TERM_MONTHS", I), ("MONTHLY_PAYMENT_USD", N), ("DISCOUNT_RATE", F6), ("CLASSIFICATION", V)])
out("lease_schedule", lease_sched, [("LEASE_ID", V), ("PERIOD", D2), ("PAYMENT_USD", N), ("INTEREST_USD", N), ("PRINCIPAL_USD", N), ("LIABILITY_END_USD", N), ("ROU_END_USD", N), ("LEASE_COST_USD", N)])
PREP = [("PP-001", "Collaboration suite (annual)", "6100", 12), ("PP-002", "CRM platform (annual)", "6100", 12), ("PP-003", "Security tooling (annual)", "6100", 12), ("PP-004", "D&O insurance", "6500", 12)]
pre_rows, pre_amort = [], defaultdict(float)
for fyr in (2024, 2025, 2026, 2027):
    for pid, desc, acct, m in PREP:
        start = pd.Timestamp(f"{fyr - 1}-02-01")
        cell = GL[(GL.ACCOUNT_ID == acct) & (GL.PERIOD >= start.strftime("%Y-%m-%d"))].groupby("PERIOD").AMOUNT_USD.sum()
        total = round(float(cell.head(12).min()) * (.06 if acct == "6100" else .12) * 12, 2)
        pre_rows.append((f"{pid}-FY{fyr}", desc, acct, "GA", start.strftime("%Y-%m-%d"), m, total))
        for k, a in enumerate(split(total, [1] * m)):
            pre_amort[((start + pd.DateOffset(months=k)).strftime("%Y-%m-%d"), acct, f"{pid}-FY{fyr}")] += a
out("prepaids", pre_rows, [("PREPAID_ID", V), ("DESCRIPTION", V), ("ACCOUNT_ID", V), ("DEPT_ID", V), ("START_PERIOD", D2), ("AMORT_MONTHS", I), ("TOTAL_USD", N)])

# ------------------------------------------------------------------ GL detail (exact split of every GL actuals cell)
top_c = defaultdict(list)
cm = CONS.merge(CUST[["CUSTOMER_ID", "REGION", "SIZE_TIER"]], on="CUSTOMER_ID")
for m, g in cm.groupby("MONTH"):
    top_c[m] = g.sort_values("PRODUCT_REV_USD", ascending=False)
REVCOL = {"4000": "COMPUTE_REV_USD", "4010": "STORAGE_REV_USD", "4020": "TRANSFER_REV_USD", "4030": "AI_REV_USD"}
vend_by_acct = defaultdict(list)
for _, v in VEND.iterrows(): vend_by_acct[str(v.DEFAULT_ACCOUNT_ID)].append((v.VENDOR_ID, v.VENDOR_NAME))
GENERIC = {"6100": ["Software vendor A", "Software vendor B"], "6200": ["Events agency", "Digital media network", "Content studio"], "6300": ["Travel management co.", "Airline (corporate card)"],
           "6400": ["Facilities services co."], "6500": ["Outside counsel LLP", "Audit firm LLP", "Tax advisors"], "7100": ["Deal advisors LLP"], "7200": ["Severance (payroll)"],
           "7300": ["Office exit (landlord)"], "5300": ["Intangible amortization (system)"], "6800": ["Intangible amortization (system)"], "4100": ["Services customers"]}
REGW = {"AMER": .62, "EMEA": .28, "APAC": .10}
det, je_seen, accruals = [], {}, []
lid = 0
def add(p, a, d, cc, src, ctype, cid, cname, dtype, did, memo, amt, cat=None, je=None):
    global lid; lid += 1
    je = je or f"JE-{p[:7].replace('-', '')}-{src}-{d}"
    je_seen.setdefault(je, (p, src, d))
    det.append((f"GL{lid:07d}", je, p, (pd.Timestamp(p) + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d"), a, d, cc, cc.split("-")[-1], CC_ENT.get(cc, "SFJR-US"), src, ctype, cid, cname, dtype, did, cat, memo, amt))
prev_accr = {}
for _, g in GL.sort_values(["PERIOD", "ACCOUNT_ID", "DEPT_ID"]).iterrows():
    p, a, d, amt = g.PERIOD, g.ACCOUNT_ID, g.DEPT_ID, float(g.AMOUNT_USD); ym = p[:7].replace("-", "")
    if a in REVCOL:
        t = top_c[p]; top = t.head(6); w = list(top[REVCOL[a]].clip(lower=0) + 1e-6) + [max(t[REVCOL[a]].iloc[6:].sum(), 1e-6)]
        names = list(top.CUSTOMER_ID) + [f"All other customers ({len(t) - 6})"]
        for (cid, x) in zip(names, split(amt, w)):
            reg = top.set_index("CUSTOMER_ID").REGION.get(cid, "US") if not cid.startswith("All") else "US"
            add(p, a, d, "CORP-AMER", "REVENUE", "CUSTOMER", cid, cid, "USAGE_STATEMENT", f"US-{ym}-{cid[:9]}", f"Consumption revenue {REVCOL[a][:-8].lower()}", x)
    elif a in CAT:
        sub = CS[(CS.PERIOD == p) & (CS.ACCOUNT_ID == a) & (CS.DEPT_ID == d)]
        for _, c in sub.iterrows():
            add(p, a, d, f"{d}-AMER", "CLOUD", "VENDOR", c.VENDOR, {"AWS": "Cloud Infrastructure Provider A", "AZURE": "Cloud Infrastructure Provider B", "GCP": "Cloud Infrastructure Provider C"}[c.VENDOR],
                "CLOUD_INVOICE", f"CI-{ym}-{c.VENDOR}", f"{c.CATEGORY} ({c.PRICING.lower().replace('_', '-')})", float(c.AMOUNT_USD), cat=c.CATEGORY)
    elif a in ("6000", "5100", "6050", "6600", "5200") and d != "CORP":
        e = emp[(emp.DEPT_ID == d) & (emp.START_DATE <= (pd.Timestamp(p) + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d"))]
        if a == "6600": e = e[e.JOB_TITLE.str.contains("Account|Sales")]
        if a == "5200":
            parts = split(amt, [.7, .3]); people, contr = parts
            if len(e):
                for (_, r), x in zip(e.iterrows(), split(people, list(e.MONTHLY_LOADED))):
                    add(p, a, d, r.COST_CENTER, "PAYROLL", "EMPLOYEE", r.EMPLOYEE_ID, r.EMPLOYEE_NAME, "PAYROLL_RUN", f"PR-{ym}", "Delivery team payroll", x)
            else: add(p, a, d, f"{d}-AMER", "PAYROLL", "EMPLOYEE", "FORMER", "Former employees", "PAYROLL_RUN", f"PR-{ym}", "Delivery team payroll", people)
            add(p, a, d, f"{d}-AMER", "AP", "VENDOR", "V-SUBK", "Delivery subcontractor", "AP_INVOICE", f"AP-{ym}-SUBK", "Subcontracted delivery", contr); continue
        col = "MONTHLY_SBC" if a == "6050" else "MONTHLY_LOADED"
        if len(e):
            for (_, r), x in zip(e.iterrows(), split(amt, list(e[col]))):
                add(p, a, d, r.COST_CENTER, "PAYROLL" if a != "6050" else "EQUITY", "EMPLOYEE", r.EMPLOYEE_ID, r.EMPLOYEE_NAME, "PAYROLL_RUN" if a != "6050" else "EQUITY_EXPENSE",
                    f"PR-{ym}" if a != "6050" else f"SBC-{ym}", {"6000": "Salaries, bonus accrual and benefits", "5100": "Support and SRE payroll", "6050": "Stock comp and employer payroll tax on equity", "6600": "Sales commissions (ASC 340-40 amortization)"}[a], x)
        else: add(p, a, d, f"{d}-AMER", "PAYROLL", "EMPLOYEE", "FORMER", "Former employees", "PAYROLL_RUN", f"PR-{ym}", "Payroll", amt)
    elif a == "7000":
        for (sec, x) in zip(["UST-BILL-3M", "UST-NOTE-1Y", "CP-A1", "MMF-GOVT"], split(amt, [.35, .3, .2, .15])):
            add(p, a, d, "CORP-AMER", "TREASURY", "SECURITY", sec, {"UST-BILL-3M": "US Treasury bills", "UST-NOTE-1Y": "US Treasury notes", "CP-A1": "Commercial paper (A-1)", "MMF-GOVT": "Government money market fund"}[sec],
                "INVESTMENT_STATEMENT", f"INV-{ym}", "Interest and accretion", x)
    elif a == "7500":
        for (j, x) in zip(["US-FED", "US-STATE", "UK", "NL", "AU"], split(amt, [.48, .12, .18, .14, .08])):
            add(p, a, d, "CORP-AMER", "TAX", "TAX_AUTHORITY", j, f"Tax authority {j}", "TAX_PROVISION", f"TP-{ym}", "Income tax provision", x)
    else:
        rem = amt; lines = []
        if a == "6400" and lease_cost.get(p):
            share = {"SALES": .3, "RND": .3, "GA": .15, "MARKETING": .1, "SUPPORT": .1, "PROSERV": .05}.get(d, 0)
            lc = round(min(lease_cost[p] * share, amt * .7), 2); lines.append(("LEASE", "LESSOR", "LEASES", "Landlords (operating leases)", "LEASE_SCHEDULE", f"LS-{ym}", "Straight-line operating lease cost", lc)); rem -= lc
        if a in ("6100", "6500") and d == "GA":
            for (pp, acct2, pid), x in [(k, v) for k, v in pre_amort.items() if k[0] == p and k[1] == a]:
                x = round(min(x, rem * .5), 2); lines.append(("PREPAID", "VENDOR", pid, "Prepaid amortization " + pid, "PREPAID_SCHEDULE", pid, "Monthly amortization of prepaid", x)); rem -= x
        if a in ("6500", "6200") and d in ("GA", "MARKETING"):
            accr = round(rem * .25, 2); rev = prev_accr.get((a, d), 0.0)
            lines.append(("ACCRUAL", "VENDOR", "ACCR", "Month-end accrual (uninvoiced services)", "ACCRUAL_JE", f"MJE-{ym}-ACR-{a}", "Accrual for services received, not invoiced", accr))
            if rev: lines.append(("REVERSAL", "VENDOR", "ACCR", "Reversal of prior-month accrual", "REVERSAL_JE", f"MJE-{ym}-REV-{a}", "Auto-reversal of prior-month accrual", -rev))
            accruals.append((f"MJE-{ym}-ACR-{a}", p, a, d, accr)); prev_accr[(a, d)] = accr; rem -= accr - rev
        vs = vend_by_acct.get(a) or [(f"V-{a}-{i}", n) for i, n in enumerate(GENERIC.get(a, ["General vendor"]))]
        ws = [rng.uniform(.5, 1.5) for _ in vs]
        for (vid, vn), x in zip(vs, split(rem, ws)):
            lines.append(("AP", "VENDOR", vid, vn, "AP_INVOICE", f"AP-{ym}-{vid}", f"{vn} invoice", x))
        ccs = [f"{d}-{r}" for r in (["AMER"] if d == "CORP" else REGW)]
        for src, ct, cid, cn, dt, did, memo, x in lines:
            if src in ("AP",) and len(ccs) > 1:
                for cc, y in zip(ccs, split(x, [REGW[c.split('-')[-1]] for c in ccs])):
                    add(p, a, d, cc, src, ct, cid, cn, dt, did, memo, y)
            else:
                je = did if src in ("ACCRUAL", "REVERSAL") else None
                add(p, a, d, ccs[0], src, ct, cid, cn, dt, did, memo, x, je=je)
GD = out("gl_detail", det, [("LINE_ID", V), ("JE_ID", V), ("PERIOD", D2), ("POST_DATE", D2), ("ACCOUNT_ID", V), ("DEPT_ID", V), ("COST_CENTER", V), ("REGION", V), ("ENTITY_ID", V),
                            ("SOURCE", V), ("COUNTERPARTY_TYPE", V), ("COUNTERPARTY_ID", V), ("COUNTERPARTY_NAME", V), ("DOC_TYPE", V), ("DOC_ID", V), ("CLOUD_CATEGORY", V), ("MEMO", V), ("AMOUNT_USD", N)])
chk = GD.groupby(["PERIOD", "ACCOUNT_ID", "DEPT_ID"]).AMOUNT_USD.sum().round(2) - GL.set_index(["PERIOD", "ACCOUNT_ID", "DEPT_ID"]).AMOUNT_USD
assert chk.abs().max() < 0.005, chk.abs().max()

# ------------------------------------------------------------------ JE headers (+ open-period manual JEs awaiting approval)
OFF = {"REVENUE": "1200", "CLOUD": "2000", "PAYROLL": "2200", "EQUITY": "3000", "AP": "2000", "TREASURY": "1010", "TAX": "2600", "LEASE": "2400", "PREPAID": "1300", "ACCRUAL": "2100", "REVERSAL": "2100"}
PREPARER = {"ACCRUAL": "nina.sato", "REVERSAL": "system", "TAX": "ravi.menon", "TREASURY": "leah.brandt"}
jh = []
for je, (p, src, d) in je_seen.items():
    manual = src in ("ACCRUAL",)
    jh.append((je, p, "MANUAL" if manual else ("AUTO_REVERSAL" if src == "REVERSAL" else "SUBLEDGER"), src, OFF.get(src, "2000"), "POSTED", PREPARER.get(src, "system"),
               "lucas.moreau" if manual else None, None, src == "ACCRUAL", None))
pending = [("MJE-202702-001", "6500", "GA", 48200.0, "Legal fees accrual - February", "nina.sato"), ("MJE-202702-002", "6200", "MARKETING", 125000.0, "Event sponsorship accrual", "omar.haddad"),
           ("MJE-202702-003", "6100", "RND", 22750.5, "Reclass tooling from G&A to R&D", "nina.sato"), ("MJE-202702-004", "6300", "SALES", 15400.0, "Sales kickoff travel accrual", "omar.haddad"),
           ("MJE-202702-005", "5000", "CORP", 310000.0, "Cloud usage true-up accrual", "nina.sato"), ("MJE-202702-006", "6400", "GA", -9800.0, "Reverse duplicate facilities accrual", "omar.haddad")]
jl = []
for je, a, d, amt, desc, prep in pending:
    jh.append((je, "2027-02-01", "MANUAL", "MANUAL", "2100", "PENDING_APPROVAL", prep, None, None, True, desc))
    jl += [(je, 1, a, d, f"{d}-AMER", max(amt, 0), max(-amt, 0), desc), (je, 2, "2100", "CORP", "CORP-AMER", max(-amt, 0), max(amt, 0), desc)]
jh.append(("MJE-202701-REJ", "2027-01-01", "MANUAL", "MANUAL", "2100", "REJECTED", "omar.haddad", "lucas.moreau", None, False, "Bonus accrual true-up (rejected: no support attached)"))
out("je_header", jh, [("JE_ID", V), ("PERIOD", D2), ("JE_TYPE", V), ("SOURCE", V), ("OFFSET_ACCOUNT_ID", V), ("STATUS", V), ("PREPARED_BY", V), ("APPROVED_BY", V), ("REVERSAL_OF", V), ("AUTO_REVERSE", B), ("DESCRIPTION", V)])
out("je_lines_pending", jl, [("JE_ID", V), ("LINE_NO", I), ("ACCOUNT_ID", V), ("DEPT_ID", V), ("COST_CENTER", V), ("DEBIT_USD", N), ("CREDIT_USD", N), ("MEMO", V)])

# ------------------------------------------------------------------ revenue recognition: billings and deferred revenue rollforward (monthly)
bills = defaultdict(float)
for _, c in CONTR.iterrows():
    s = pd.Timestamp(c.START_MONTH); e = pd.Timestamp(c.END_MONTH)
    k = 0
    while s + pd.DateOffset(years=k) <= e:
        bills[(s + pd.DateOffset(years=k)).strftime("%Y-%m-%d")] += float(c.ANNUAL_COMMIT_USD); k += 1
capcust = set(CUST[CUST.BILLING_MODEL != "ON_DEMAND"].CUSTOMER_ID) if "BILLING_MODEL" in CUST else set()
rv = CONS.assign(CAP=CONS.CUSTOMER_ID.isin(capcust)).groupby(["MONTH", "CAP"]).PRODUCT_REV_USD.sum().unstack(fill_value=0)
BAL = pd.read_csv(D + "/capacity_balances.csv")
SNAP_DEF = round(float(BAL.PREPAID_BALANCE_USD.sum()), 2); SNAP_RPO = round(float(BAL.REMAINING_COMMIT_USD.sum()), 2)
MONTHS = sorted(rv.index)
def roll(scale):
    """Forward rollforward. ADJ = rollover credits, amendments and true-ups booked with each renewal billing (scale x billing)."""
    rows, bal = [], 0.0
    for m in MONTHS:
        b = round(bills.get(m, 0.0), 2); adj = round(b * scale, 2); cap_rev = round(float(rv.loc[m].get(True, 0.0)), 2); od = round(float(rv.loc[m].get(False, 0.0)), 2)
        from_def = min(cap_rev, bal + b + adj); overage = round(cap_rev - from_def, 2); end = round(bal + b + adj - from_def, 2)
        rows.append((m, round(bal, 2), b, adj, round(from_def, 2), end, overage, od, round(cap_rev + od, 2))); bal = end
    return rows
lo, hi = 0.0, 5.0
for _ in range(60):
    mid = (lo + hi) / 2
    if roll(mid)[-1][5] < SNAP_DEF: lo = mid
    else: hi = mid
drf = roll(hi)
fix = round(SNAP_DEF - drf[-1][5], 2)           # cents left after bisection go to the last month's adjustment
r = list(drf[-1]); r[3] = round(r[3] + fix, 2); r[5] = round(r[5] + fix, 2); drf[-1] = tuple(r)
assert abs(drf[-1][5] - SNAP_DEF) < 0.005 and all(x[5] >= -0.005 for x in drf)
out("deferred_revenue_rollforward", drf, [("PERIOD", D2), ("OPENING_USD", N), ("BILLINGS_CAPACITY_USD", N), ("ADJUSTMENTS_USD", N), ("RECOGNIZED_FROM_DEFERRED_USD", N), ("CLOSING_USD", N),
                                          ("OVERAGE_BILLED_IN_ARREARS_USD", N), ("ON_DEMAND_REVENUE_USD", N), ("PRODUCT_REVENUE_USD", N)])
# RPO rollforward: opening + new bookings (contract TCV at start) - capacity consumption + adjustments (expiries, rollover, amendments) = closing; Jan 2027 closes at the billing-system snapshot
book = defaultdict(float)
for _, c in CONTR.iterrows(): book[c.START_MONTH] += float(c.TOTAL_COMMIT_USD)
cons = {m: round(float(rv.loc[m].get(True, 0.0)), 2) for m in MONTHS}
tot_adj = SNAP_RPO - (sum(book.get(m, 0.0) for m in MONTHS) - sum(cons.values()))
rpo, ob = [], 0.0
bk_total = sum(book.get(m, 0.0) for m in MONTHS)
for m in MONTHS:
    nb = round(book.get(m, 0.0), 2); adj = round(tot_adj * nb / bk_total, 2); end = round(ob + nb - cons[m] + adj, 2)
    rpo.append((m, round(ob, 2), nb, cons[m], adj, end)); ob = end
d = round(SNAP_RPO - rpo[-1][5], 2); r = list(rpo[-1]); r[4] = round(r[4] + d, 2); r[5] = round(r[5] + d, 2); rpo[-1] = tuple(r)
assert abs(rpo[-1][5] - SNAP_RPO) < 0.005 and all(x[5] > 0 for x in rpo), [x for x in rpo if x[5] <= 0][:3]
SNAP_CRPO = 19368322.10
out("rpo_rollforward", [x + (round(x[5] * SNAP_CRPO / SNAP_RPO, 2),) for x in rpo],
    [("PERIOD", D2), ("OPENING_RPO_USD", N), ("NEW_BOOKINGS_USD", N), ("CONSUMED_USD", N), ("ADJUSTMENTS_USD", N), ("CLOSING_RPO_USD", N), ("CRPO_USD", N)])
print("deferred adj total", sum(x[3] for x in drf), "rpo adj total", tot_adj, "bookings", bk_total)

# ------------------------------------------------------------------ tax: provision split and indirect tax by jurisdiction
JUR = {"US": [("US-CA", "Sales/use tax", .0, .30), ("US-NY", "Sales/use tax", .08875, .18), ("US-TX", "Sales/use tax", .0625, .16), ("US-WA", "Sales/use tax", .065, .12), ("US-OTHER", "Sales/use tax", .0, .24)],
       "EU": [("UK", "VAT", .20, .35), ("DE", "VAT (reverse charge B2B)", .0, .30), ("NL", "VAT", .21, .20), ("FR", "VAT (reverse charge B2B)", .0, .15)],
       "APAC": [("AU", "GST", .10, .55), ("JP", "Consumption tax", .10, .30), ("SG", "GST", .09, .15)]}
itx = []
for (m, reg), x in cm.groupby(["MONTH", "REGION"]).PRODUCT_REV_USD.sum().items():
    for (j, tt, rate, w), amt in zip(JUR[reg], split(x, [w for *_, w in JUR[reg]])):
        tax = round(amt * rate, 2)
        itx.append((m, j, tt, amt, rate, tax, tax if m < "2027-01-01" else 0.0, (pd.Timestamp(m) + pd.DateOffset(months=1, days=19)).strftime("%Y-%m-%d"), "FILED" if m < "2027-01-01" else "DUE"))
out("indirect_tax", itx, [("PERIOD", D2), ("JURISDICTION", V), ("TAX_TYPE", V), ("TAXABLE_SALES_USD", N), ("RATE", F6), ("TAX_COLLECTED_USD", N), ("TAX_REMITTED_USD", N), ("FILING_DUE", D2), ("FILING_STATUS", V)])

# ------------------------------------------------------------------ treasury
BANKS = [("BA-US-OP", "First Coastal Bank", "SFJR-US", "USD", "Operating"), ("BA-US-PAY", "First Coastal Bank", "SFJR-US", "USD", "Payroll"), ("BA-US-MM", "Harbor Trust", "SFJR-US", "USD", "Money market sweep"),
         ("BA-UK-OP", "Thames Commercial", "SFJR-UK", "GBP", "Operating"), ("BA-NL-OP", "Lowlands Bank", "SFJR-NL", "EUR", "Operating"), ("BA-DE-OP", "Lowlands Bank", "SFJR-DE", "EUR", "Operating"),
         ("BA-AU-OP", "Southern Cross Bank", "SFJR-AU", "AUD", "Operating"), ("BA-JP-OP", "Pacific Ginko", "SFJR-JP", "JPY", "Operating")]
out("bank_accounts", [b + (f"x{1000 + i * 37}",) for i, b in enumerate(BANKS)], [("BANK_ACCOUNT_ID", V), ("BANK_NAME", V), ("ENTITY_ID", V), ("CURRENCY", V), ("ACCOUNT_PURPOSE", V), ("ACCOUNT_MASK", V)])
FX = {"USD": 1.0, "GBP": 1.27, "EUR": 1.09, "AUD": .66, "JPY": .0067}
fx_rows = []
for i, m in enumerate(PERIODS):
    for c, r in FX.items():
        fx_rows.append((m, c, round(r * (1 + (.03 * np.sin(i / 5 + len(c)) if c != "USD" else 0)), 6)))
FXD = out("fx_rates", fx_rows, [("PERIOD", D2), ("CURRENCY", V), ("USD_PER_UNIT", F6)]).set_index(["PERIOD", "CURRENCY"]).USD_PER_UNIT
W = [.42, .08, .2, .1, .07, .04, .05, .04]
bb = []
for i, m in enumerate(PERIODS[-24:]):
    total = 30_000_000 * (1 + .015 * i)
    for (bid, _, ent, ccy, _), usd in zip(BANKS, split(total, W)):
        bb.append((m, bid, round(usd / FXD[(m, ccy)], 2), FXD[(m, ccy)], usd))
out("bank_balances", bb, [("PERIOD", D2), ("BANK_ACCOUNT_ID", V), ("BALANCE_LOCAL", N), ("FX_USD_PER_UNIT", F6), ("BALANCE_USD", N)])
INV = [("UST-BILL-3M", "US Treasury bills", "Treasury", "2026-11-15", "2027-02-15", 9_000_000, .0425), ("UST-NOTE-1Y", "US Treasury notes", "Treasury", "2026-06-01", "2027-06-01", 8_000_000, .041),
       ("CP-A1", "Commercial paper (A-1)", "Commercial paper", "2026-12-10", "2027-03-10", 5_000_000, .046), ("MMF-GOVT", "Government money market fund", "Money market", "2025-02-01", None, 4_000_000, .039),
       ("CORP-AA-27", "Corporate bond (AA)", "Corporate debt", "2026-03-01", "2027-09-01", 3_000_000, .048)]
out("investments", [(a, b, c, d, e, f, round(f * .998, 2), g, "SFJR-US") for a, b, c, d, e, f, g in INV],
    [("SECURITY_ID", V), ("DESCRIPTION", V), ("ASSET_TYPE", V), ("PURCHASE_DATE", D2), ("MATURITY_DATE", D2), ("PAR_USD", N), ("COST_USD", N), ("YIELD", F6), ("ENTITY_ID", V)])
cf = []
wk0 = pd.Timestamp("2027-02-01")
for w in range(13):
    ws = (wk0 + pd.Timedelta(weeks=w)).strftime("%Y-%m-%d")
    cf += [(ws, "Customer receipts (AR)", round(2_900_000 * (1.4 if w % 4 == 1 else .9) + 25_000 * w, 2)), (ws, "Payroll and benefits", -round(1_350_000 if w % 2 == 0 else 120_000, 2)),
           (ws, "Cloud providers", -round(1_050_000 if w % 4 == 2 else 60_000, 2)), (ws, "Vendors (AP)", -round(410_000 + 9_000 * w, 2)),
           (ws, "Indirect tax remittances", -round(180_000 if w % 4 == 3 else 0, 2)), (ws, "Interest and maturities", round(95_000 if w % 4 == 0 else 15_000, 2))]
out("cash_forecast_13w", cf, [("WEEK_START", D2), ("CATEGORY", V), ("AMOUNT_USD", N)])

# ------------------------------------------------------------------ fixed assets (memo subledger; this demo's GL has no depreciation account)
CLS = [("Laptops & peripherals", 36, 2400, 6000), ("Network equipment", 60, 15000, 60000), ("Furniture & fixtures", 84, 3000, 25000), ("Leasehold improvements", 84, 40000, 250000),
       ("Capitalized internal-use software", 36, 50000, 300000)]
fa = []
for i in range(160):
    c, life, lo, hi = CLS[i % 5] if i % 7 else CLS[0]
    d = ["SALES", "MARKETING", "RND", "GA", "SUPPORT", "PROSERV"][i % 6]; reg = ["AMER", "EMEA", "APAC"][i % 3 if i % 4 else 0]
    isd = (pd.Timestamp("2023-02-01") + pd.DateOffset(months=(i * 7) % 48)).strftime("%Y-%m-%d")
    st = "DISPOSED" if (c.startswith("Laptops") and isd < "2023-09-01" and i % 3 == 0) else "IN_SERVICE"
    disp = (pd.Timestamp(isd) + pd.DateOffset(months=life)).strftime("%Y-%m-%d") if st == "DISPOSED" else None
    fa.append((f"FA-{i + 1:04d}", c, f"{c} #{i + 1}", CC_ENT[f"{d}-{reg}"], d, f"{d}-{reg}", isd, round(rng.uniform(lo, hi), 2), life, st, f"PO-CAP-{i + 1:04d}", disp))
out("fixed_assets", fa, [("ASSET_ID", V), ("ASSET_CLASS", V), ("DESCRIPTION", V), ("ENTITY_ID", V), ("DEPT_ID", V), ("COST_CENTER", V), ("IN_SERVICE_DATE", D2), ("COST_USD", N), ("USEFUL_LIFE_MONTHS", I), ("STATUS", V), ("PO_ID", V), ("DISPOSAL_DATE", D2)])
FAS = []
for r_ in fa:
    aid, isd, cost, life, disp = r_[0], pd.Timestamp(r_[6]), r_[7], r_[8], r_[11]
    for pm in PERIODS:
        pt = pd.Timestamp(pm)
        if pt < isd or (disp and pt >= pd.Timestamp(disp)): continue
        n = (pt.year - isd.year) * 12 + pt.month - isd.month + 1          # months in service including this one
        dep = round(cost / life, 2) if n <= life else 0.0
        acc = round(min(cost, cost / life * min(n, life)), 2)
        FAS.append((aid, pm, dep, acc, round(cost - acc, 2)))
out("fa_depreciation_schedule", FAS, [("ASSET_ID", V), ("PERIOD", D2), ("DEPRECIATION_USD", N), ("ACCUM_DEPR_USD", N), ("NBV_USD", N)])
# leavers: former employees (not in the active roster; their cost is inside the GL payroll totals). Rates follow data/headcount/hc_attrition_assumptions.csv
ATT = pd.read_csv(D + "/headcount/hc_attrition_assumptions.csv").set_index("DEPT_ID").ANNUAL_ATTRITION_PCT
_lr = np.random.default_rng(4242); mv = []; n_ = 0
TITLES = {"SALES": ["Account Executive", "Sales Development Rep"], "MARKETING": ["Marketing Manager", "Content Marketer"], "RND": ["Software Engineer", "Data Engineer"],
          "GA": ["Accountant", "Recruiter"], "SUPPORT": ["Support Engineer", "Site Reliability Engineer"], "PROSERV": ["Solutions Consultant", "Implementation Engineer"]}
REASONS = [("Resignation - new role", True, .5), ("Resignation - relocation", True, .1), ("Resignation - compensation", True, .15), ("Performance", False, .1), ("Restructuring", False, .1), ("Retirement", True, .05)]
for fy_start in ("2025-02-01", "2026-02-01"):
    for dpt, g in ROS.groupby("DEPT_ID"):
        for _ in range(max(1, int(round(ATT[dpt] * len(g) * (.85 if fy_start < "2026" else 1.0))))):
            n_ += 1
            term = pd.Timestamp(fy_start) + pd.DateOffset(months=int(_lr.integers(0, 12)), days=int(_lr.integers(0, 27)))
            hire = term - pd.DateOffset(months=int(_lr.integers(8, 60)))
            rs = REASONS[int(_lr.choice(len(REASONS), p=[x[2] for x in REASONS]))]
            reg = ["AMER", "EMEA", "APAC"][int(_lr.integers(0, 3))] if dpt != "CORP" else "AMER"
            mv.append((f"LV-{n_:04d}", f"EMP-X{n_:03d}", dpt, f"{dpt}-{reg}", reg, TITLES[dpt][n_ % 2], hire.strftime("%Y-%m-%d"), term.strftime("%Y-%m-%d"), rs[0], rs[1]))
out("employee_leavers", mv, [("LEAVER_ID", V), ("EMPLOYEE_ID", V), ("DEPT_ID", V), ("COST_CENTER", V), ("REGION", V), ("JOB_TITLE", V), ("HIRE_DATE", D2), ("TERM_DATE", D2), ("REASON", V), ("VOLUNTARY", B)])

# ------------------------------------------------------------------ assumptions library
OWN = {"growth": "maya.lindqvist", "churn": "maya.lindqvist", "new_logos": "grace.ellison", "price": "maya.lindqvist", "hosting": "hana.kim", "ai": "hana.kim"}
asm = []
for i, r in DRV.iterrows():
    cat = r.DRIVER_NAME.split("_")[0]
    asm.append((f"ASM-{i + 1:03d}", {"growth": "Revenue", "churn": "Revenue", "new": "Customers", "price": "Pricing", "hosting": "Cost of revenue", "ai": "AI"}.get(cat, "Model"), r.DRIVER_NAME,
                float(r.DRIVER_VALUE), "rate" if abs(r.DRIVER_VALUE) < 5 else "count/amount", OWN.get(cat, "theo.okafor"), "data/drivers.csv (driver model)", "FORECAST_BASE", "2026-12-01", "2026-12-01"))
n = len(asm)
for j, (cat, name, val, unit, own) in enumerate([("People", "benefits_load_pct", .22, "rate", "priya.raman"), ("People", "employer_payroll_tax_pct", .0765, "rate", "priya.raman"),
                                                  ("People", "merit_increase_pct", .04, "rate", "maya.lindqvist"), ("People", "sales_ramp_months", 6, "months", "grace.ellison"),
                                                  ("Cloud", "compute_rate_usd_per_instance_hour", .92, "USD", "hana.kim"), ("Cloud", "object_storage_usd_per_tb_month", 21.5, "USD", "hana.kim"),
                                                  ("Cloud", "egress_usd_per_tb", 62.0, "USD", "hana.kim"), ("Cloud", "gpu_usd_per_hour", 3.4, "USD", "hana.kim"),
                                                  ("Tax", "us_federal_rate", .21, "rate", "ravi.menon"), ("Treasury", "investment_yield", .043, "rate", "leah.brandt"),
                                                  ("FX", "eur_usd_plan_rate", 1.09, "USD", "leah.brandt"), ("FX", "gbp_usd_plan_rate", 1.27, "USD", "leah.brandt")]):
    asm.append((f"ASM-{n + j + 1:03d}", cat, name, float(val), unit, own, "Finance policy (synthetic)", "FCST_Q4_FY2027_WIP", "2027-02-01", "2027-01-20"))
out("assumptions", asm, [("ASSUMPTION_ID", V), ("CATEGORY", V), ("NAME", V), ("VALUE", F6), ("UNIT", V), ("OWNER", V), ("SOURCE", V), ("VERSION_ID", V), ("EFFECTIVE_FROM", D2), ("LAST_REVIEWED", D2)])

# ------------------------------------------------------------------ plan line items (tie to plan cells)
tiers = CONS.merge(CUST[["CUSTOMER_ID", "SIZE_TIER"]], on="CUSTOMER_ID")
tier_w = tiers[tiers.MONTH >= "2026-02-01"].groupby("SIZE_TIER").PRODUCT_REV_USD.sum()
credits_rate = 3.0
def items_for(a, d, amt, p):
    """returns list of (type, key, name, driver, qty, unit) and weights"""
    if a in REVCOL:
        return [("CUSTOMER_COHORT", t, f"{t} customers", "credits x price per credit", "credits") for t in tier_w.index], list(tier_w.values)
    if a in CAT:
        res = []; w = []
        for c, cw, unit, rate in CAT[a]:
            for v, vw in VMIX.items(): res.append(("CLOUD", f"{v}|{c}", f"{v} - {c}", "usage x unit rate", unit)); w.append(cw * vw)
        return res, w
    if a in ("6000", "5100", "6050", "6600") and d != "CORP":
        e = emp[emp.DEPT_ID == d]; rq = REQS[REQS.DEPT_ID == d]
        res = [("POSITION", r.EMPLOYEE_ID, f"{r.JOB_TITLE} ({r.EMPLOYEE_ID})", "heads x monthly loaded cost", "FTE") for _, r in e.iterrows()]
        w = list(e.MONTHLY_SBC if a == "6050" else e.MONTHLY_LOADED)
        for _, r in rq.iterrows():
            if str(r.PLANNED_START_MONTH) <= p:
                res.append(("POSITION", r.REQ_ID, f"TBH {r.JOB_TITLE} ({r.REQ_ID})", "heads x monthly loaded cost", "FTE")); w.append(float(r.BASE_SALARY_USD) / 12 * 1.3)
        if a == "6600": res, w = res[:max(1, len(res) // 2)], w[:max(1, len(w) // 2)]
        return res, w
    vs = vend_by_acct.get(a) or [(f"V-{a}-{i}", nm) for i, nm in enumerate(GENERIC.get(a, ["General vendor"]))]
    t = "PROGRAM" if a == "6200" else "VENDOR"
    return [(t, vid, vn, "fixed amount", "USD") for vid, vn in vs], [1.0 + .3 * k for k in range(len(vs))]
pli, k = [], 0
seed = {"BUDGET_FY2027": BUD.assign(VERSION="BUDGET_FY2027"), "FCST_Q3_FY2027": PV[PV.VERSION == "FCST_Q3_FY2027"]}
seed["FCST_Q4_FY2027_WIP"] = seed["FCST_Q3_FY2027"].assign(VERSION="FCST_Q4_FY2027_WIP")
for ver, df in seed.items():
    for _, c in df.iterrows():
        its, w = items_for(c.ACCOUNT_ID, c.DEPT_ID, c.AMOUNT_USD, c.PERIOD)
        for (t, key, nm, drv, unit), amt in zip(its, split(c.AMOUNT_USD, w)):
            k += 1
            if unit == "USD": qty, rate = 1.0, amt
            elif unit == "FTE": qty = 1.0; rate = amt
            elif unit == "credits": qty = round(amt / credits_rate, 2); rate = round(amt / qty, 6) if qty else 0
            else:
                base = [r for cc, _, u, r in CAT.get(c.ACCOUNT_ID, []) if cc == key.split("|")[1]][0] if "|" in key else 1.0
                qty = round(amt / base, 2) if base else 0; rate = round(amt / qty, 6) if qty else 0
            pli.append((f"PLI{k:07d}", ver, c.PERIOD, c.ACCOUNT_ID, c.DEPT_ID, t, key, nm, drv, qty, rate, amt, "maya.lindqvist" if ver != "FCST_Q4_FY2027_WIP" else "theo.okafor", "2027-02-02 08:00:00"))
PL = out("plan_line_items", pli, [("LINE_ITEM_ID", V), ("VERSION_ID", V), ("PERIOD", D2), ("ACCOUNT_ID", V), ("DEPT_ID", V), ("ITEM_TYPE", V), ("ITEM_KEY", V), ("ITEM_NAME", V), ("DRIVER", V),
                                  ("QTY", "NUMBER(18,4)"), ("RATE", F6), ("AMOUNT_USD", N), ("UPDATED_BY", V), ("UPDATED_AT", TS)])
for ver, df in seed.items():
    d1 = PL[PL.VERSION_ID == ver].groupby(["PERIOD", "ACCOUNT_ID", "DEPT_ID"]).AMOUNT_USD.sum().round(2) - df.set_index(["PERIOD", "ACCOUNT_ID", "DEPT_ID"]).AMOUNT_USD
    assert d1.abs().max() < .005, (ver, d1.abs().max())

# ------------------------------------------------------------------ comments and audit log (seed)
CM = [("CMT-0001", "ACTUAL", "2026-10-01", "6200", "MARKETING", None, "Q3 events overspend: two conferences moved from Q4. @diego.marin please confirm Q4 offset.", "diego.marin", "OPEN", "maya.lindqvist", "2026-11-10 10:12:00"),
      ("CMT-0002", "ACTUAL", "2026-10-01", "5000", "CORP", None, "Compute cost per credit up 4% vs Q2; memory/cache instances growing faster than compute. @hana.kim can we move cache to committed use?", "hana.kim,theo.okafor", "OPEN", "maya.lindqvist", "2026-11-12 15:40:00"),
      ("CMT-0003", "FCST_Q4_FY2027_WIP", "2027-01-01", "6000", "SALES", None, "Two AE reqs slipping to March. @grace.ellison update start months in the line items.", "grace.ellison", "OPEN", "theo.okafor", "2027-02-02 09:05:00"),
      ("CMT-0004", "ACTUAL", "2026-08-01", "7200", "SALES", None, "Restructuring charge is non-GAAP excluded; bridge reviewed. @priya.raman FYI", "priya.raman", "RESOLVED", "theo.okafor", "2026-09-08 11:00:00"),
      ("CMT-0005", "ACTUAL", "2027-01-01", "6500", "GA", None, "Legal accrual reversal posted with January close; @lucas.moreau approved.", "lucas.moreau", "RESOLVED", "nina.sato", "2027-02-03 17:22:00"),
      ("CMT-0006", "BUDGET_FY2027", "2026-02-01", "4000", "CORP", None, "Base budget assumes 26% mid-tier growth (ASM-002). @maya.lindqvist owner.", "maya.lindqvist", "OPEN", "victor.chen", "2026-01-25 08:30:00"),
      ("CMT-0007", "FCST_Q4_FY2027_WIP", "2027-01-01", "5030", "CORP", None, "GPU hours forecast raised for AI inference ramp. @hana.kim @theo.okafor review.", "hana.kim,theo.okafor", "OPEN", "maya.lindqvist", "2027-02-02 10:15:00"),
      ("CMT-0008", "ACTUAL", "2026-12-01", "6100", "RND", None, "Tooling true-up; prepaid amortization looks right. @omar.haddad", "omar.haddad", "RESOLVED", "priya.raman", "2027-01-06 13:00:00")]
out("comments", CM, [("COMMENT_ID", V), ("VERSION_ID", V), ("PERIOD", D2), ("ACCOUNT_ID", V), ("DEPT_ID", V), ("LINE_ITEM_ID", V), ("NOTE_TEXT", V), ("MENTIONS", V), ("STATUS", V), ("AUTHOR", V), ("CREATED_AT", TS)])
AU = [("AUD-000001", "2026-01-28 18:00:00", "victor.chen", "VERSION_LOCK", "VERSION", "BUDGET_FY2027", "Locked Base budget after board approval", "OK"),
      ("AUD-000002", "2026-08-25 12:00:00", "priya.raman", "VERSION_LOCK", "VERSION", "FCST_Q2_FY2027", "Locked Q2-close forecast", "OK"),
      ("AUD-000003", "2026-11-24 12:00:00", "priya.raman", "VERSION_LOCK", "VERSION", "FCST_Q3_FY2027", "Locked Q3-close forecast", "OK"),
      ("AUD-000004", "2027-02-02 08:00:00", "theo.okafor", "VERSION_CREATE", "VERSION", "FCST_Q4_FY2027_WIP", "Copied from FCST_Q3_FY2027", "OK"),
      ("AUD-000005", "2027-01-10 09:00:00", "maya.lindqvist", "SAVE_PLAN_LINES", "VERSION", "BUDGET_FY2027", "Edit attempted on locked version", "REJECTED"),
      ("AUD-000006", "2026-11-03 10:00:00", "elena.petrova", "GRANT_ROLE", "USER", "omar.haddad", "Granted APPROVER (creates SoD conflict SOD-01)", "OK")]
out("audit_log", AU, [("EVENT_ID", V), ("EVENT_TS", TS), ("USER_ID", V), ("ACTION", V), ("OBJECT_TYPE", V), ("OBJECT_KEY", V), ("DETAIL", V), ("OUTCOME", V)])

json.dump({k: v for k, v in SCHEMA.items()}, open(O + "/_schema.json", "w"), indent=0)
print({k: len(pd.read_csv(f"{O}/{k}.csv")) for k in SCHEMA})
