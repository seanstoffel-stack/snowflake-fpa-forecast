"""Generate the synthetic data set (deterministic, seed 2027).

ALL DATA IS SYNTHETIC. "Snowflake Jr. (Demo)" and every customer, contract and employee are fictional
(Microsoft-style sample names). The business model is modeled on the consumption model Snowflake
describes in its public filings; no Snowflake data is used.

Usage: python3 scripts/generate_data.py      (writes ./data, ~1.5 MB)
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import random
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "snowpark"))
sys.path.insert(0, HERE)
import fpa_model as fm  # noqa: E402
import docs_text  # noqa: E402

ROOT = os.path.join(HERE, "..", "data")
rng = random.Random(2027)
MONTHS = [dt.date(2023 + (i + 1) // 12, (i + 1) % 12 + 1, 1) for i in range(48)]   # Feb 2023 .. Jan 2027 = FY2024 .. FY2027
LAST = MONTHS[-1].isoformat()   # 2027-01-01, the opening month for the forecast
FY27_START = "2026-02-01"      # fiscal year 2027 = Feb 2026 .. Jan 2027 (Snowflake's fiscal year ends Jan 31)
# tier: (opening count Jan 2023, new logos per month, steady monthly revenue, annual growth, annual churn)
TIER = {"SMALL": (70, 3.0, 2200, 0.30, 0.10), "MID": (28, 0.8, 14000, 0.26, 0.05), "LARGE": (6, 0.14, 50000, 0.20, 0.02)}
EDITION_MIX = (("STANDARD", 0.30), ("ENTERPRISE", 0.50), ("BUSINESS_CRITICAL", 0.20))
CLOUD_MIX = (("AWS", 0.70), ("AZURE", 0.20), ("GCP", 0.10))
REGION_MIX = (("US", 0.65), ("EU", 0.25), ("APAC", 0.10))
ON_DEMAND = 60          # small on-demand-only accounts (billed monthly in arrears)


def pick(mix):
    x, a = rng.random(), 0.0
    for k, w in mix:
        a += w
        if x <= a:
            return k
    return mix[-1][0]


def write(name, header, rows):
    path = os.path.join(ROOT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return dt.date(d.year + y, m + 1, 1)


def poisson(lam):
    import math
    l, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= l:
            return k
        k += 1


# ------------------------------------------------------------------ customers
customers = []


def new_customer(tier, start, age0=0, on_demand=False):
    i = len(customers) + 1
    _, _, steady, g, ch = TIER[tier]
    customers.append({
        "id": "CUST-%04d" % i, "tier": tier, "start": start, "age0": age0,
        "steady": steady * rng.uniform(0.6, 1.5) * (0.15 if on_demand else 1.0),
        "edition": "STANDARD" if on_demand else pick(EDITION_MIX), "cloud": pick(CLOUD_MIX), "region": pick(REGION_MIX),
        "g2000": (tier == "LARGE" and rng.random() < 0.5) or (tier == "MID" and rng.random() < 0.08),
        "on_demand": on_demand, "end": None, "contracts": [], "dr": 0.0, "rpo": 0.0,
        "growth": g * rng.uniform(0.6, 1.4), "churn": ch, "ai_adopt": rng.random() < 0.45,
    })


for t, (n0, *_r) in TIER.items():
    for _ in range(n0):
        new_customer(t, MONTHS[0], age0=rng.randint(6, 30))
OPT_ID = max((c for c in customers if c["tier"] == "LARGE"), key=lambda c: c["steady"])["id"]
for _ in range(ON_DEMAND):
    new_customer("SMALL", MONTHS[rng.randint(0, 40)], on_demand=True)

cons_rows, contract_rows = [], []
OPT_EVENT = ("2026-07-01", 0.25)   # one large customer optimizes compute by 25% (see doc CON-OPT-002)
cid_counter = [0]


def sign(c, m, annual, term, rollover_in):
    cid_counter[0] += 1
    k = {"contract_id": "CAP-%05d" % cid_counter[0], "start": m, "term": term, "annual": round(annual, -2),
         "rollover_in": round(rollover_in, 2), "discount": round(rng.choice([0.10, 0.15, 0.15, 0.20, 0.25]), 2),
         "rollover_allowed": rng.random() < 0.9}
    c["contracts"].append(k)
    c["rpo"] += k["annual"] * term + rollover_in
    return k


monthly = {}
for i, m in enumerate(MONTHS):
    for t, (_, lam, *_r) in TIER.items():
        for _ in range(poisson(lam * (1 + 0.012 * i))):
            new_customer(t, m)
    for c in customers:
        if c["start"] > m or c["end"]:
            continue
        age = c["age0"] + (m.year - c["start"].year) * 12 + m.month - c["start"].month
        if age > c["age0"] and rng.random() < c["churn"] / 12:
            c["end"] = m
            continue
        r = min(1.0, 0.2 + 0.8 * age / 12)
        lvl = c["steady"] * r * (1 + c["growth"]) ** (age / 12) * rng.uniform(0.92, 1.08)
        if m.month == 12:
            lvl *= 0.94      # holiday consumption dip (the 10-K notes Q4 is hit by reduced holiday consumption)
        if m.isoformat() >= OPT_EVENT[0] and c["id"] == OPT_ID:
            lvl *= 1 - OPT_EVENT[1]
        price = fm.LIST_PRICE[c["edition"]] * fm.REGION_UPLIFT[c["region"]]
        disc = 0.0 if c["on_demand"] else (c["contracts"][-1]["discount"] if c["contracts"] else 0.15)
        net = price * (1 - disc)
        compute = lvl * 0.84
        ai_share = (0.0 if m < dt.date(2025, 1, 1) or not c["ai_adopt"] else min(0.06, 0.004 * (i - 23)))
        ai = compute * ai_share
        storage = lvl * 0.12
        transfer = lvl * 0.04
        credits = compute / net
        tb = storage / fm.STORAGE_PRICE_TB
        prod = compute + ai + storage + transfer
        # capacity contracts: sign at go-live, bill annually in advance, renew at term end
        if not c["on_demand"]:
            k = c["contracts"][-1] if c["contracts"] else None
            months_in = None if k is None else (m.year - k["start"].year) * 12 + m.month - k["start"].month
            if k is None or months_in >= k["term"] * 12:
                left = c["dr"]
                roll = left if (k and k["rollover_allowed"]) else 0.0
                c["dr"] = roll
                c["rpo"] = roll
                expected = prod * 12 * (1.15 if k is None else 1.20)
                k = sign(c, m, 0.95 * expected, rng.choice([1, 2, 3, 3, 4]), roll)
                months_in = 0
            if months_in % 12 == 0:
                c["dr"] += k["annual"]
            rec = min(c["dr"], prod)
            c["dr"] -= rec
            c["rpo"] = max(0.0, c["rpo"] - prod)
        cons_rows.append((m.isoformat(), c["id"], round(credits, 1), round(tb, 2), round(compute, 2), round(ai, 2),
                          round(storage, 2), round(transfer, 2), round(prod, 2)))
        monthly.setdefault(m.isoformat(), []).append((c, compute, ai, storage, transfer, credits, tb, prod))

write("consumption_monthly.csv", ["MONTH", "CUSTOMER_ID", "COMPUTE_CREDITS", "STORAGE_TB", "COMPUTE_REV_USD",
                                  "AI_REV_USD", "STORAGE_REV_USD", "TRANSFER_REV_USD", "PRODUCT_REV_USD"], cons_rows)
write("customers.csv", ["CUSTOMER_ID", "SIZE_TIER", "EDITION", "CLOUD", "REGION", "G2000_FICTIONAL", "BILLING_MODEL",
                        "FIRST_MONTH", "CHURN_MONTH"],
      [(c["id"], c["tier"], c["edition"], c["cloud"], c["region"], c["g2000"], "ON_DEMAND" if c["on_demand"] else "CAPACITY",
        c["start"].isoformat(), c["end"].isoformat() if c["end"] else "") for c in customers])
for c in customers:
    for k in c["contracts"]:
        end = add_months(k["start"], k["term"] * 12)
        contract_rows.append((k["contract_id"], c["id"], k["start"].isoformat(), end.isoformat(), k["term"],
                              k["annual"], k["annual"] * k["term"], k["rollover_in"], c["edition"],
                              k["discount"], "ANNUAL_IN_ADVANCE", k["rollover_allowed"]))
write("capacity_contracts.csv", ["CONTRACT_ID", "CUSTOMER_ID", "START_MONTH", "END_MONTH", "TERM_YEARS",
                                 "ANNUAL_COMMIT_USD", "TOTAL_COMMIT_USD", "ROLLOVER_IN_USD", "EDITION",
                                 "CREDIT_DISCOUNT_PCT", "BILLING_TERMS", "ROLLOVER_ALLOWED"], contract_rows)
write("price_list.csv", ["EDITION", "REGION", "LIST_PRICE_PER_CREDIT_USD"],
      [(e, r, round(p * u, 2)) for e, p in fm.LIST_PRICE.items() for r, u in fm.REGION_UPLIFT.items()])

# ------------------------------------------------------------------ employees (100 at Jan 2027)
DEPT_HC = {"SALES": 22, "MARKETING": 8, "RND": 38, "GA": 16, "SUPPORT": 10, "PROSERV": 6}
TITLES = {"SALES": ["Account Executive", "Solutions Engineer", "Sales Development Rep", "Sales Manager"],
          "MARKETING": ["Product Marketing Manager", "Demand Gen Manager", "Developer Relations"],
          "RND": ["Software Engineer", "Senior Software Engineer", "Database Engineer", "Engineering Manager", "ML Engineer"],
          "GA": ["Accountant", "FP&A Analyst", "People Partner", "IT Administrator", "Controller", "Counsel"],
          "SUPPORT": ["Support Engineer", "Site Reliability Engineer"],
          "PROSERV": ["Solutions Architect", "Implementation Consultant"]}
BASE = {"SALES": 140000, "MARKETING": 130000, "RND": 180000, "GA": 125000, "SUPPORT": 115000, "PROSERV": 130000}
emp = []
for dept, n in DEPT_HC.items():
    for _ in range(n):
        hire = dt.date(rng.randint(2018, 2022), rng.randint(1, 12), 1) if rng.random() < 0.65 else MONTHS[rng.randint(0, 47)]
        emp.append(("EMP-%03d" % (len(emp) + 1), rng.choice(TITLES[dept]), dept, {"US": "AMER", "EU": "EMEA", "APAC": "APAC"}[pick(REGION_MIX)],
                    hire.replace(day=rng.randint(1, 28)).isoformat(), round(BASE[dept] * rng.uniform(0.8, 1.3), -3),
                    0.5 if dept == "SALES" else rng.choice([0.0, 0.10, 0.15])))
write("employees.csv", ["EMPLOYEE_ID", "JOB_TITLE", "DEPT_ID", "REGION", "HIRE_DATE", "BASE_SALARY_USD", "BONUS_TARGET_PCT"], emp)

# ------------------------------------------------------------------ GL
def cloud_cost_mult(cloud, m):
    return 1.08 if (cloud == "AZURE" and m >= "2026-04-01") else 1.0   # see doc CON-OPT-003


ACQ_MONTH, RESTR_MONTH = "2025-02-01", "2025-08-01"   # acquisition mid-history; restructuring six months later
gl, gl_dec, daily = [], [], []
for m in MONTHS:
    key = m.isoformat()
    rows = monthly.get(key, [])
    comp = sum(r[1] for r in rows); ai = sum(r[2] for r in rows); sto = sum(r[3] for r in rows); tra = sum(r[4] for r in rows)
    host = sum(r[5] * fm.HOSTING_COST_PER_CREDIT[r[0]["cloud"]] * cloud_cost_mult(r[0]["cloud"], key) for r in rows)
    scost = sum(r[6] * fm.STORAGE_COST_TB[r[0]["cloud"]] * cloud_cost_mult(r[0]["cloud"], key) for r in rows)
    prod = comp + ai + sto + tra
    svc = prod * 0.04 * rng.uniform(0.8, 1.2)
    out = [(key, "4000", "CORP", comp), (key, "4010", "CORP", sto), (key, "4020", "CORP", tra), (key, "4030", "CORP", ai),
           (key, "4100", "CORP", svc), (key, "5000", "CORP", host), (key, "5010", "CORP", scost),
           (key, "5020", "CORP", tra * 0.70), (key, "5030", "CORP", ai * 0.55 * rng.uniform(0.95, 1.05))]
    month_end = add_months(m, 1) - dt.timedelta(days=1)
    prodsvc = prod + svc
    sbc_pct = {"SUPPORT": 0.018 * prod, "PROSERV": 0.27 * svc, "SALES": 0.038 * prodsvc, "MARKETING": 0.025 * prodsvc,
               "RND": 0.152 * prodsvc, "GA": 0.030 * prodsvc}   # SBC-related charges by function (Q3 FY27 release shape)
    for dept in DEPT_HC:
        active = [e for e in emp if e[2] == dept and e[4] <= month_end.isoformat()]
        pay = sum(e[5] * (1 + e[6]) for e in active) * 1.22 / 12 / (1.035 ** (2026 - m.year))
        acct = {"SUPPORT": "5100", "PROSERV": "5200"}.get(dept, "6000")
        out += [(key, acct, dept, pay * rng.uniform(0.98, 1.02)),
                (key, "6050", dept, sbc_pct[dept] * rng.uniform(0.97, 1.03)),
                (key, "6100", dept, len(active) * 500 * rng.uniform(0.9, 1.1)),
                (key, "6300", dept, len(active) * 420 * rng.uniform(0.6, 1.4)),
                (key, "6400", dept, len(active) * 750)]
    out += [(key, "6200", "MARKETING", (prod + svc) * 0.05 * rng.uniform(0.8, 1.2)),
            (key, "6500", "GA", 75000 * rng.uniform(0.7, 1.5)),
            (key, "6600", "SALES", prod * 0.045 * rng.uniform(0.7, 1.3)),
            (key, "6700", "RND", (prod + svc) * 0.02 * rng.uniform(0.9, 1.1)),
            (key, "7000", "CORP", 30000000 * 0.04 / 12 * rng.uniform(0.95, 1.05)),
            (key, "7500", "CORP", (prod + svc) * 0.01)]
    if key >= ACQ_MONTH:   # fictional acquisition of an AI startup: intangibles amortize over 5 years
        out += [(key, "5300", "CORP", 60000.0), (key, "6800", "SALES", 28000.0), (key, "6800", "RND", 5000.0)]
    if key == ACQ_MONTH:
        out += [(key, "7100", "GA", 620000.0)]                         # one-time deal costs
    elif key > ACQ_MONTH:
        out += [(key, "7100", "GA", round(rng.uniform(-6000, 14000), 2))]   # small integration items
    if key == RESTR_MONTH:   # one small restructuring plus an office-exit impairment
        out += [(key, "7200", "SALES", 180000.0), (key, "7200", "RND", 220000.0), (key, "7200", "GA", 60000.0),
                (key, "7300", "GA", 150000.0)]
    out = [(a, b, c_, round(v, 2)) for a, b, c_, v in out]
    (gl_dec if key == LAST else gl).extend(out)
    # daily hosting spend by cloud for anomaly detection
    for day_i in range((add_months(m, 1) - m).days):
        day = m + dt.timedelta(days=day_i)
        for cl in ("AWS", "AZURE", "GCP"):
            share = sum(r[5] * fm.HOSTING_COST_PER_CREDIT[cl] for r in rows if r[0]["cloud"] == cl) / (add_months(m, 1) - m).days
            v = share * (0.75 if day.weekday() >= 5 else 1.1) * rng.uniform(0.9, 1.1)
            v *= {("2026-08-14", "AWS"): 3.0, ("2026-10-02", "AZURE"): 3.5, ("2026-11-20", "GCP"): 4.0}.get((day.isoformat(), cl), 1.0)
            daily.append((day.isoformat(), cl, round(v, 2)))
HDR = ["PERIOD", "ACCOUNT_ID", "DEPT_ID", "AMOUNT_USD"]
write("gl_actuals.csv", HDR, gl)
write("incoming/gl_actuals_2027_01.csv", HDR, gl_dec)
write("daily_hosting_spend.csv", ["SPEND_DATE", "CLOUD", "AMOUNT_USD"], daily)

# FY2027 budget (set Jan 2026): assumed no optimization event, no Azure price increase, faster R&D hiring
bud = []
for p_, a, dp, v in gl + gl_dec:
    if p_ < FY27_START:
        continue
    f = {"4000": 1.03, "4030": 1.10, "5000": 0.95, "5010": 0.95, "6200": 0.85}.get(a, 1.0)
    if a == "6000" and dp == "RND":
        f = 1.07
    bud.append((p_, a, dp, round(v * f, 2)))
write("budget_fy2027.csv", HDR, bud)

# billing-system snapshot of prepaid balances at Jan 31 2027 (feeds deferred revenue and RPO)
bal = []
for c in customers:
    if c["on_demand"] or c["end"] or not c["contracts"]:
        continue
    k = c["contracts"][-1]
    months_in = (2027 - k["start"].year) * 12 + 1 - k["start"].month   # months elapsed through Jan 2027
    bal.append((c["id"], k["contract_id"], "2027-01-31", round(c["dr"], 2), round(c["rpo"], 2), k["annual"],
                12 - (months_in + 1) % 12 if (months_in + 1) % 12 else 0, k["term"] * 12 - (months_in + 1)))
write("capacity_balances.csv", ["CUSTOMER_ID", "CONTRACT_ID", "AS_OF_DATE", "PREPAID_BALANCE_USD",
                                "REMAINING_COMMIT_USD", "ANNUAL_COMMIT_USD", "MONTHS_TO_NEXT_INVOICE",
                                "MONTHS_TO_RENEWAL"], bal)
write("drivers.csv", ["DRIVER_NAME", "DRIVER_VALUE"], [(k, v) for k, v in fm.DEFAULT_DRIVERS.items()])
dec_bill = sum(v for p_, a, _, v in gl_dec if a.startswith("4"))
write("opening_balances.csv", ["ITEM", "AMOUNT_USD"], [("cash", 30000000.0), ("ar", round(dec_bill, 2))])
docs_text.write_all()
print("rows: customers=%d consumption=%d contracts=%d gl=%d gl_dec=%d daily=%d budget=%d emp=%d" % (
    len(customers), len(cons_rows), len(contract_rows), len(gl), len(gl_dec), len(daily), len(bud), len(emp)))
