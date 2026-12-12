"""Builds data/plan_versions_fy2027.csv: FY2027 budget cases and forecast snapshots at GL-account grain.

Versions (all FY2027 = Feb 2026 - Jan 2027; the Base budget BUDGET_FY2027 itself is not touched):
  BUDGET_FY2027_LOW   Base budget x LOW driver per account (consumption ~9% under Base, costs flexed partially)
  BUDGET_FY2027_HIGH  Base budget x HIGH driver per account (consumption ~9% over Base, costs flexed partially)
  FCST_Q2_FY2027      Snapshot at the Q2 close: actuals Feb-Jul 2026 + forecast Aug 2026-Jan 2027
  FCST_Q3_FY2027      Snapshot at the Q3 close: actuals Feb-Oct 2026 + forecast Nov 2026-Jan 2027
Deterministic: reruns give identical output. Run: python3 scripts/generate_plan_versions.py
"""
import csv, os
from collections import defaultdict

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
PRODUCT_REV = {"4000", "4010", "4020", "4030"}
HOSTING = {"5000", "5010", "5020", "5030"}
OTHER_OPEX = {"6100", "6300", "6500", "6700"}

# Budget-case drivers: multiplier on the Base budget amount, by account (documented in the README)
CASE = {  # account group: (LOW, HIGH)
    "product_revenue": (0.91, 1.09),   # consumption / credits 9% under / over Base
    "services_revenue": (0.95, 1.05),  # 4100 professional services
    "hosting": (0.93, 1.07),           # 5000-5030 hyperscaler cost flexes with usage, less than 1:1 (committed capacity)
    "support_people": (0.98, 1.02),    # 5100 support and SRE staffing
    "proserv_delivery": (0.97, 1.03),  # 5200
    "people": (0.97, 1.03),            # 6000 salaries and benefits: hiring slowed / accelerated
    "commissions": (0.91, 1.09),       # 6600 commissions move with revenue
    "marketing_programs": (0.90, 1.10),# 6200
    "other_opex": (0.97, 1.03),        # 6100, 6300, 6500, 6700
    "sbc": (0.97, 1.03),               # 6050 grants follow hiring
    "fixed": (1.00, 1.00),             # 6400 rent, 5300/6800 amortization, 7100 acquisition, 7000 interest, 7500 taxes
}

def group(acct):
    if acct in PRODUCT_REV: return "product_revenue"
    if acct == "4100": return "services_revenue"
    if acct in HOSTING: return "hosting"
    return {"5100": "support_people", "5200": "proserv_delivery", "6000": "people", "6600": "commissions",
            "6200": "marketing_programs", "6050": "sbc"}.get(acct, "other_opex" if acct in OTHER_OPEX else "fixed")

# Q2-close forecast for Aug 2026 - Jan 2027: optimistic. It assumed most of the H1 consumption gap would close and
# that SBC and amortization would run on budget (no Q3 SBC refresh grants yet).
Q2_FCST = {"product_revenue": 0.99, "commissions": 0.99}   # everything else = Base budget
# Q3-close forecast for Nov 2026 - Jan 2027: Base budget x year-to-date actual/budget ratio per account and dept,
# plus 1% holiday-quarter consumption uplift on product revenue, hosting and commissions (turned out slightly optimistic).
Q3_UPLIFT = {"product_revenue": 1.01, "hosting": 1.01, "commissions": 1.01}

def read(path):
    with open(path) as f:
        return [(r["PERIOD"], r["ACCOUNT_ID"], r["DEPT_ID"], float(r["AMOUNT_USD"])) for r in csv.DictReader(f)]

def main():
    budget = read(os.path.join(D, "budget_fy2027.csv"))
    actual = [r for r in read(os.path.join(D, "gl_actuals.csv")) + read(os.path.join(D, "incoming", "gl_actuals_2027_01.csv"))
              if "2026-02-01" <= r[0] <= "2027-01-01"]
    out = []
    for p, a, d, amt in budget:
        lo, hi = CASE[group(a)]
        out.append(("BUDGET_FY2027_LOW", p, a, d, round(amt * lo, 2)))
        out.append(("BUDGET_FY2027_HIGH", p, a, d, round(amt * hi, 2)))
    # FCST_Q2_FY2027: actuals through Jul 2026, then Base budget with the optimistic Q2_FCST factors
    out += [("FCST_Q2_FY2027", p, a, d, amt) for p, a, d, amt in actual if p <= "2026-07-01"]
    out += [("FCST_Q2_FY2027", p, a, d, round(amt * Q2_FCST.get(group(a), 1.0), 2)) for p, a, d, amt in budget if p >= "2026-08-01"]
    # FCST_Q3_FY2027: actuals through Oct 2026, then Base budget x the year-to-date (Feb-Oct) actual / budget ratio of each account and dept
    q3a, q3b = defaultdict(float), defaultdict(float)
    for p, a, d, amt in actual:
        if p <= "2026-10-01": q3a[(a, d)] += amt
    for p, a, d, amt in budget:
        if p <= "2026-10-01": q3b[(a, d)] += amt
    out += [("FCST_Q3_FY2027", p, a, d, amt) for p, a, d, amt in actual if p <= "2026-10-01"]
    for p, a, d, amt in budget:
        if p >= "2026-11-01":
            ratio = q3a[(a, d)] / q3b[(a, d)] if q3b[(a, d)] else 1.0
            out.append(("FCST_Q3_FY2027", p, a, d, round(amt * ratio * Q3_UPLIFT.get(group(a), 1.0), 2)))
    out.sort()
    with open(os.path.join(D, "plan_versions_fy2027.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["VERSION", "PERIOD", "ACCOUNT_ID", "DEPT_ID", "AMOUNT_USD"])
        w.writerows((v, p, a, d, "%.2f" % x) for v, p, a, d, x in out)
    print(len(out), "rows")

if __name__ == "__main__":
    main()
