"""Compute the expected 'Verify' numbers from the generated CSVs with the same model code that
runs in Snowflake. The opening-balance logic mirrors view PLAN.V_OPENING_CUSTOMERS in sql/03.
Usage: python3 scripts/verify_local.py"""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "snowpark"))
import fpa_model as fm  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "..", "data")

SCENARIOS = (
    ("BASE", {}),
    ("OPTIMIZATION 15%", {"optimization_pct": 0.15}),
    ("PRICE +5% / BC MIX +20%", {"price_change": 0.05, "bc_mix_shift": 0.20}),
    ("HOSTING COST +10%", {"hosting_cost_change": 0.10}),
    ("AI RAMP 2x (CORTEX)", {"ai_ramp": 2.0}),
    ("TOP CUSTOMER DOWNSELL 50%", {"top_customer_downsell": 0.50}),
)


def rows(name):
    with open(os.path.join(DATA, name)) as f:
        return list(csv.DictReader(f))


def opening():
    cust = {r["CUSTOMER_ID"]: r for r in rows("customers.csv")}
    bal = {r["CUSTOMER_ID"]: r for r in rows("capacity_balances.csv")}
    cons = rows("consumption_monthly.csv")
    rev26 = {}
    for r in cons:
        if r["MONTH"].startswith("2026"):
            rev26[r["CUSTOMER_ID"]] = rev26.get(r["CUSTOMER_ID"], 0.0) + float(r["PRODUCT_REV_USD"])
    out = []
    for r in cons:
        if r["MONTH"] != "2026-12-01":
            continue
        c, b = cust[r["CUSTOMER_ID"]], bal.get(r["CUSTOMER_ID"])
        comp = float(r["COMPUTE_REV_USD"])
        out.append({
            "customer_id": c["CUSTOMER_ID"], "tier": c["SIZE_TIER"], "edition": c["EDITION"], "cloud": c["CLOUD"],
            "region": c["REGION"], "g2000": c["G2000_FICTIONAL"] == "True", "on_demand": c["BILLING_MODEL"] == "ON_DEMAND",
            "dec_compute_rev": comp, "dec_compute_credits": float(r["COMPUTE_CREDITS"]),
            "dec_storage_rev": float(r["STORAGE_REV_USD"]), "dec_storage_tb": float(r["STORAGE_TB"]),
            "dec_transfer_rev": float(r["TRANSFER_REV_USD"]), "ai_share": float(r["AI_REV_USD"]) / comp if comp else 0.0,
            "dec_product_rev": float(r["PRODUCT_REV_USD"]), "rev_2026": rev26.get(c["CUSTOMER_ID"], 0.0),
            "deferred_rev": float(b["PREPAID_BALANCE_USD"]) if b else 0.0, "rpo": float(b["REMAINING_COMMIT_USD"]) if b else 0.0,
            "annual_commit": float(b["ANNUAL_COMMIT_USD"]) if b else 0.0,
            "months_to_anniversary": int(b["MONTHS_TO_NEXT_INVOICE"]) if b else 0,
            "months_to_renewal": int(b["MONTHS_TO_RENEWAL"]) if b else 0,
        })
    op = {"customers": out}
    for dpt in fm.DEPTS:
        op["hc_" + dpt.lower()] = sum(1 for e in rows("employees.csv") if e["DEPT_ID"] == dpt)
    for b in rows("opening_balances.csv"):
        op[b["ITEM"]] = float(b["AMOUNT_USD"])
    return op


def drivers():
    return {r["DRIVER_NAME"]: float(r["DRIVER_VALUE"]) for r in rows("drivers.csv")}


def actuals():
    gl = rows("gl_actuals.csv") + rows("incoming/gl_actuals_2026_12.csv")
    out = {}
    for fy in ("2025", "2026"):
        g = [r for r in gl if r["PERIOD"].startswith(fy)]
        prod = sum(float(r["AMOUNT_USD"]) for r in g if r["ACCOUNT_ID"] in ("4000", "4010", "4020", "4030"))
        rev = sum(float(r["AMOUNT_USD"]) for r in g if r["ACCOUNT_ID"].startswith("4"))
        pc = sum(float(r["AMOUNT_USD"]) for r in g if r["ACCOUNT_ID"] in ("5000", "5010", "5020", "5030", "5100"))
        out[fy] = {"product_rev": prod, "total_rev": rev, "product_gm": (prod - pc) / prod}
    return out


if __name__ == "__main__":
    op = opening()
    c = op["customers"]
    print("Opening Dec-2026: active customers %d (capacity %d), Dec product rev %.2f, deferred rev %.2f, RPO %.2f, HC %d" % (
        len(c), sum(not x["on_demand"] for x in c), sum(x["dec_product_rev"] for x in c),
        sum(x["deferred_rev"] for x in c), sum(x["rpo"] for x in c), sum(op["hc_" + d.lower()] for d in fm.DEPTS)))
    for fy, a in actuals().items():
        print("FY%s actual product rev %.2f total rev %.2f product GM %.4f" % (fy, a["product_rev"], a["total_rev"], a["product_gm"]))
    for name, over in SCENARIOS:
        d = drivers(); d.update(over)
        print("\n==", name)
        for y in fm.annual_summary(fm.run(d, op)):
            print("FY%d prodRev %13.2f AI %11.2f totRev %13.2f pGM %.4f nonGAAPmgn %.4f FCF %13.2f RPO %13.2f cRPO %13.2f NRR %.4f 1M %.1f G2K %.1f cash %13.2f HC %.1f" % (
                y["FISCAL_YEAR"], y["PRODUCT_REV"], y["AI_REV"], y["TOTAL_REV"], y["PRODUCT_GROSS_MARGIN"], y["NONGAAP_OP_MARGIN"],
                y["FREE_CASH_FLOW"], y["RPO"], y["CRPO"], y["NRR"], y["CUSTOMERS_1M"], y["G2000_CUSTOMERS"], y["ENDING_CASH"], y["HEADCOUNT"]))
