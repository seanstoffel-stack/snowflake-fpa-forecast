"""Generate the synthetic data set for this demo (deterministic, seed 2027).

ALL DATA IS SYNTHETIC. The company ("Fabrikam Simulation") and every customer, supplier
and reseller are fictional, using Microsoft-style sample names. No real people, salaries,
customers or contracts are represented.

Usage:  python3 scripts/generate_data.py      (writes ./data, ~4 MB total)
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "snowpark"))
sys.path.insert(0, os.path.dirname(__file__))
import fpa_model as fm  # noqa: E402
import docs_text  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "data")
rng = random.Random(2027)
MONTHS = [dt.date(2023 + i // 12, i % 12 + 1, 1) for i in range(48)]  # Jan 2023 .. Dec 2026
SEG = {"SMB": (24000, 80, 3.0), "MID": (70000, 38, 1.3), "ENT": (180000, 15, 0.45)}
REGIONS = (("AMER", 0.65), ("EMEA", 0.25), ("APAC", 0.10))
SEASON = fm.SEASONALITY


def pick_region():
    x, acc = rng.random(), 0.0
    for r, w in REGIONS:
        acc += w
        if x <= acc:
            return r
    return "AMER"


def write(name, header, rows):
    path = os.path.join(ROOT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def poisson(lam):
    l, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= l:
            return k
        k += 1


def tariff_rate(m: dt.date) -> float:
    if m < dt.date(2025, 4, 1):
        return 0.075
    if m < dt.date(2026, 7, 1):
        return 0.25
    return 0.35


# ------------------------------------------------------------------ customers
customers, cid = [], 0


def new_customer(seg, start):
    global cid
    cid += 1
    base, _, _ = SEG[seg]
    yrs = (start.year - 2023)
    acv = round(base * (1.03 ** yrs) * rng.uniform(0.75, 1.25), -2)
    customers.append({"id": "CUST-%04d" % cid, "seg": seg, "region": pick_region(), "start": start,
                      "acv": acv, "end": None})


for seg, (_, n0, _) in SEG.items():
    for _ in range(n0):
        new_customer(seg, dt.date(2022, rng.randint(1, 12), 1))

sub_rows = []
for i, m in enumerate(MONTHS):
    for seg, (_, _, lam) in SEG.items():
        for _ in range(poisson(lam * (1 + 0.01 * i))):
            new_customer(seg, m)
    for c in customers:
        if c["start"] > m or c["end"] is not None:
            continue
        if c["start"] < m and rng.random() < 0.08 / 12:
            c["end"] = m
            continue
        if c["start"] < m and c["start"].month == m.month:  # anniversary: expansion / contraction
            c["acv"] = round(c["acv"] * (1 + max(-0.3, rng.gauss(0.10, 0.10))), -2)
        sub_rows.append((m.isoformat(), c["id"], c["seg"], c["region"], round(c["acv"] / 12, 2)))
write("subscriptions_monthly.csv", ["MONTH", "CUSTOMER_ID", "SEGMENT", "REGION", "MRR_USD"], sub_rows)
mrr_by_month = {}
for r in sub_rows:
    mrr_by_month[r[0]] = mrr_by_month.get(r[0], 0) + r[4]

# ------------------------------------------------------------------ usage (weekly)
usage_rows = []
week = dt.date(2023, 1, 2)
active_by_month = {}
for r in sub_rows:
    active_by_month.setdefault(r[0], []).append(r)
while week <= dt.date(2026, 12, 28):
    mkey = week.replace(day=1).isoformat()
    for _, cust, seg, _, mrr in active_by_month.get(mkey, []):
        hrs = mrr * 12 / 0.40 / 52 * max(0.5, rng.gauss(1.05, 0.08))
        usage_rows.append((week.isoformat(), cust, round(hrs, 1)))
    week += dt.timedelta(days=7)
write("usage_weekly.csv", ["WEEK_START", "CUSTOMER_ID", "COMPUTE_HOURS"], usage_rows)
usage_by_month = {}
for w, _, h in usage_rows:
    k = w[:7] + "-01"
    usage_by_month[k] = usage_by_month.get(k, 0) + h

# ------------------------------------------------------------------ employees (100 active at Dec 2026)
DEPT_HC = {"SALES": 16, "MARKETING": 8, "RND": 40, "CUSTOMER_SUCCESS": 14, "OPERATIONS": 10, "GA": 12}
TITLES = {"SALES": ["Account Executive", "Sales Engineer", "Sales Development Rep", "Sales Manager"],
          "MARKETING": ["Product Marketing Manager", "Demand Gen Manager", "Content Lead"],
          "RND": ["Software Engineer", "Senior Software Engineer", "Simulation Scientist", "Engineering Manager", "QA Engineer"],
          "CUSTOMER_SUCCESS": ["Customer Success Manager", "Support Engineer", "Implementation Consultant"],
          "OPERATIONS": ["Supply Chain Planner", "Hardware Test Technician", "Logistics Coordinator"],
          "GA": ["Accountant", "FP&A Analyst", "People Partner", "IT Administrator", "Controller"]}
BASE = {"SALES": 130000, "MARKETING": 125000, "RND": 165000, "CUSTOMER_SUCCESS": 105000, "OPERATIONS": 95000, "GA": 120000}
emp_rows, eid = [], 0
for dept, n in DEPT_HC.items():
    for _ in range(n):
        eid += 1
        if rng.random() < 0.70:
            hire = dt.date(rng.randint(2018, 2022), rng.randint(1, 12), 1)
        else:
            hire = MONTHS[rng.randint(0, 47)]
        hire = hire.replace(day=rng.randint(1, 28))
        sal = round(BASE[dept] * rng.uniform(0.8, 1.3), -3)
        bonus = 0.5 if dept == "SALES" else rng.choice([0.0, 0.10, 0.15])
        emp_rows.append(("EMP-%03d" % eid, rng.choice(TITLES[dept]), dept, pick_region(), hire.isoformat(), sal, bonus))
write("employees.csv", ["EMPLOYEE_ID", "JOB_TITLE", "DEPT_ID", "REGION", "HIRE_DATE", "BASE_SALARY_USD", "BONUS_TARGET_PCT"], emp_rows)

# ------------------------------------------------------------------ hardware + GL
D = fm.DEFAULT_DRIVERS
lc_base = None
gl_rows, gl_dec = [], []
hw_rows = []
for i, m in enumerate(MONTHS):
    key = m.isoformat()
    yr = m.year - 2023
    rows = []
    sub = mrr_by_month.get(key, 0.0)
    committed_hrs = sub / 0.40
    ovg_hrs = max(0.0, usage_by_month.get(key, 0.0) - committed_hrs)
    ovg = ovg_hrs * 0.40 * 1.25
    new_mrr = sum(r[4] for r in active_by_month.get(key, []) if any(c["id"] == r[1] and c["start"] == m for c in customers[-400:]))
    svc = new_mrr * 12 * 0.20 * rng.uniform(0.85, 1.15)
    rows += [(key, "4000", "CORP", sub), (key, "4010", "CORP", ovg), (key, "4200", "CORP", svc)]
    rows += [(key, "5000", "CORP", usage_by_month.get(key, 0.0) * 0.10 * rng.uniform(0.97, 1.05)),
             (key, "5200", "CORP", svc * 0.55 * rng.uniform(0.9, 1.1))]
    hw_rev = hw_cost = tariff = 0.0
    d = dict(D); d["tariff_rate"] = tariff_rate(m)
    lc = fm._lane_costs(d)
    for p, units_2026 in (("EDGE_APPLIANCE", 145), ("SENSOR_KIT", 1300)):
        units = round(units_2026 * (0.80 + 0.0667 * yr) * SEASON[m.month - 1] * rng.uniform(0.85, 1.15))
        hw_rows.append((key, p, units))
        hw_rev += units * lc[p]["nsp"]
        hw_cost += units * (lc[p]["fob_a"] + d["freight_" + p.lower()] + d["dest_fees_" + p.lower()])
        tariff += units * lc[p]["tariff_a"]
    rows += [(key, "4100", "CORP", hw_rev), (key, "5100", "CORP", hw_cost), (key, "5110", "CORP", tariff),
             (key, "5120", "CORP", hw_rev * 0.02)]
    total_rev = sub + ovg + svc + hw_rev
    month_end = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    for dept in DEPT_HC:
        active = [e for e in emp_rows if e[2] == dept and e[4] <= month_end.isoformat()]
        pay = sum(e[5] * (1 + e[6]) for e in active) * 1.22 / 12 / (1.035 ** (2026 - m.year))
        rows.append((key, "6000", dept, pay * rng.uniform(0.98, 1.02)))
        rows.append((key, "6100", dept, len(active) * 400 * rng.uniform(0.9, 1.1)))
        rows.append((key, "6300", dept, len(active) * (1500 if dept == "SALES" else 250) * rng.uniform(0.6, 1.4)))
        rows.append((key, "6400", dept, len(active) * 750))
    rows += [(key, "6200", "MARKETING", total_rev * 0.06 * rng.uniform(0.8, 1.2)),
             (key, "6500", "GA", 50000 * rng.uniform(0.7, 1.5)),
             (key, "6600", "SALES", new_mrr * 12 * 0.08)]
    rows = [(a, b, c, round(v, 2)) for a, b, c, v in rows]
    (gl_dec if key == "2026-12-01" else gl_rows).extend(rows)
GL_HDR = ["PERIOD", "ACCOUNT_ID", "DEPT_ID", "AMOUNT_USD"]
write("gl_actuals.csv", GL_HDR, gl_rows)
write("incoming/gl_actuals_2026_12.csv", GL_HDR, gl_dec)
write("hardware_units_monthly.csv", ["MONTH", "PRODUCT_ID", "UNITS"], hw_rows)

# ------------------------------------------------------------------ FY2026 budget (set in Dec 2025)
bud = []
for p_, a, dpt, v in gl_rows:
    if not p_.startswith("2026"):
        continue
    f = 1.0
    if a == "5110" and p_ >= "2026-07-01":
        f = 0.25 / 0.35            # budget assumed the 25% tariff would hold
    elif a == "4000":
        f = 1.035                  # budget assumed stronger SMB bookings
    elif a == "6000" and dpt == "RND":
        f = 1.07                   # R&D hiring slower than budget
    elif a == "6200":
        f = 0.92                   # marketing programs overspent vs budget
    elif a == "4100":
        f = 0.97
    bud.append((p_, a, dpt, round(v * f, 2)))
for p_, a, dpt, v in gl_dec:
    bud.append((p_, a, dpt, round(v * (0.25 / 0.35 if a == "5110" else 1.035 if a == "4000" else 1.0), 2)))
write("budget_fy2026.csv", GL_HDR, bud)

# ------------------------------------------------------------------ daily spend (anomaly detection)
spend = []
day = dt.date(2023, 1, 1)
SPIKES = {("2026-08-14", "CLOUD_COMPUTE"): 3.2, ("2026-10-02", "SAAS_TOOLS"): 4.0, ("2026-11-20", "CONTRACTORS"): 3.5}
while day <= dt.date(2026, 12, 31):
    g = 1.25 ** ((day - dt.date(2023, 1, 1)).days / 365)
    wk = 0.6 if day.weekday() >= 5 else 1.0
    for cat, base in (("CLOUD_COMPUTE", 4200), ("SAAS_TOOLS", 900), ("CONTRACTORS", 1500)):
        v = base * g * (wk if cat != "SAAS_TOOLS" else 1.0) * rng.uniform(0.9, 1.1)
        v *= SPIKES.get((day.isoformat(), cat), 1.0)
        spend.append((day.isoformat(), cat, round(v, 2)))
    day += dt.timedelta(days=1)
write("daily_spend.csv", ["SPEND_DATE", "CATEGORY", "AMOUNT_USD"], spend)

# ------------------------------------------------------------------ drivers + opening balances
write("drivers.csv", ["DRIVER_NAME", "DRIVER_VALUE"], [(k, v) for k, v in D.items()])
dec = "2026-12-01"
dec_rows = [r for r in sub_rows if r[0] == dec]
dec_rev = sum(v for p_, a, _, v in gl_dec if a.startswith("4"))
nov_rev = sum(v for p_, a, _, v in gl_rows if p_ == "2026-11-01" and a.startswith("4"))
opening = {"cash": 21500000.0, "ar": round(dec_rev + nov_rev, 2), "inventory": 0.0}
lc = fm._lane_costs(D)
units27 = {p: D["units_" + p.lower()] for p in fm.PRODUCTS}
opening["inventory"] = round(sum(units27[p] * lc[p]["landed_a"] * (SEASON[0] + SEASON[1] + SEASON[2]) for p in fm.PRODUCTS) * 0.85, 2)
bal = [("cash", opening["cash"]), ("ar", opening["ar"]), ("inventory", opening["inventory"])]
write("opening_balances.csv", ["ITEM", "AMOUNT_USD"], bal)
print("rows: subs=%d usage=%d gl=%d gl_dec=%d emp=%d spend=%d budget=%d" % (
    len(sub_rows), len(usage_rows), len(gl_rows), len(gl_dec), len(emp_rows), len(spend), len(bud)))
docs_text.write_all()
