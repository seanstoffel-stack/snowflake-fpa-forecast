"""Compute the expected 'Verify' numbers from the generated CSVs with the same model code
that runs in Snowflake. Usage: python3 scripts/verify_local.py"""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "snowpark"))
import fpa_model as fm  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "..", "data")


def rows(name):
    with open(os.path.join(DATA, name)) as f:
        return list(csv.DictReader(f))


def opening_balances():
    op = {}
    for s in fm.SEGMENTS:
        r = [x for x in rows("subscriptions_monthly.csv") if x["MONTH"] == "2026-12-01" and x["SEGMENT"] == s]
        op["arr_" + s.lower()] = sum(float(x["MRR_USD"]) for x in r) * 12
        op["logos_" + s.lower()] = len(r)
    for dpt in fm.DEPTS:
        op["hc_" + dpt.lower()] = sum(1 for e in rows("employees.csv") if e["DEPT_ID"] == dpt)
    for b in rows("opening_balances.csv"):
        op[b["ITEM"]] = float(b["AMOUNT_USD"])
    return op


def drivers():
    return {r["DRIVER_NAME"]: float(r["DRIVER_VALUE"]) for r in rows("drivers.csv")}


if __name__ == "__main__":
    op = opening_balances()
    print("Opening ARR %.2f  logos %d  headcount %d" % (
        sum(op["arr_" + s.lower()] for s in fm.SEGMENTS), sum(op["logos_" + s.lower()] for s in fm.SEGMENTS),
        sum(op["hc_" + d.lower()] for d in fm.DEPTS)))
    for name, over in (("BASE (tariff 35%, lane A)", {}),
                       ("TARIFF 50%", {"tariff_rate": 0.50}),
                       ("LANE B", {"sourcing_lane": 1}),
                       ("PRICE +5%, +5 heads, churn 10%", {"price_change": 0.05, "headcount_change": 5, "churn_rate": 0.10})):
        d = drivers(); d.update(over)
        print("\n==", name)
        for y in fm.annual_summary(fm.run(d, op)):
            print("FY%d rev %14.2f  GM %.4f  EBITDA %14.2f  tariff %12.2f  endARR %14.2f  endCash %14.2f  HC %.1f" % (
                y["FISCAL_YEAR"], y["TOTAL_REV"], y["GROSS_MARGIN"], y["EBITDA"], y["TARIFF_COST"], y["END_ARR"], y["ENDING_CASH"], y["HEADCOUNT"]))
    be = fm.breakeven_tariff(drivers())
    print("\nBreakeven tariff ex-setup %.4f  full %.4f   extra lead cash lane B %.2f" % (
        be["breakeven_ex_setup"], be["breakeven_full"], fm.extra_lead_cash(drivers())))
    # actuals checks
    gl = rows("gl_actuals.csv") + rows("incoming/gl_actuals_2026_12.csv")
    for fy in ("2025", "2026"):
        rev = sum(float(r["AMOUNT_USD"]) for r in gl if r["PERIOD"].startswith(fy) and r["ACCOUNT_ID"].startswith("4"))
        print("FY%s actual revenue %.2f" % (fy, rev))
    print("GL rows main %d + Dec %d" % (len(rows("gl_actuals.csv")), len(rows("incoming/gl_actuals_2026_12.csv"))))
    bud = sum(float(r["AMOUNT_USD"]) for r in rows("budget_fy2026.csv") if r["ACCOUNT_ID"] == "5110")
    act = sum(float(r["AMOUNT_USD"]) for r in gl if r["PERIOD"].startswith("2026") and r["ACCOUNT_ID"] == "5110")
    print("FY2026 tariff actual %.2f vs budget %.2f (var %.2f)" % (act, bud, act - bud))
