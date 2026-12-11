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
        if r["MONTH"] >= "2026-02-01":   # FY2027 = Feb 2026 .. Jan 2027
            rev26[r["CUSTOMER_ID"]] = rev26.get(r["CUSTOMER_ID"], 0.0) + float(r["PRODUCT_REV_USD"])
    out = []
    for r in cons:
        if r["MONTH"] != fm.OPENING_MONTH:
            continue
        c, b = cust[r["CUSTOMER_ID"]], bal.get(r["CUSTOMER_ID"])
        comp = float(r["COMPUTE_REV_USD"])
        out.append({
            "customer_id": c["CUSTOMER_ID"], "tier": c["SIZE_TIER"], "edition": c["EDITION"], "cloud": c["CLOUD"],
            "region": c["REGION"], "g2000": c["G2000_FICTIONAL"] == "True", "on_demand": c["BILLING_MODEL"] == "ON_DEMAND",
            "dec_compute_rev": comp, "dec_compute_credits": float(r["COMPUTE_CREDITS"]),
            "dec_storage_rev": float(r["STORAGE_REV_USD"]), "dec_storage_tb": float(r["STORAGE_TB"]),
            "dec_transfer_rev": float(r["TRANSFER_REV_USD"]), "ai_share": float(r["AI_REV_USD"]) / comp if comp else 0.0,
            "dec_product_rev": float(r["PRODUCT_REV_USD"]), "rev_prior_fy": rev26.get(c["CUSTOMER_ID"], 0.0),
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


def fy(period):          # fiscal year ends Jan 31: Feb 2026 .. Jan 2027 = FY2027
    y, m = int(period[:4]), int(period[5:7])
    return y + (1 if m >= 2 else 0)


def fq(period):
    return ((int(period[5:7]) - 2) % 12) // 3 + 1


def pnl_line(acct, dept):
    """Mirror of CORE.V_GL_PNL in sql/03: map a GL row to a GAAP P&L line."""
    if acct.startswith("4"):
        return "Product revenue" if acct != "4100" else "Professional services revenue"
    if acct == "7000": return "Interest income"
    if acct == "7500": return "Income taxes"
    if dept == "SUPPORT" or (dept == "CORP" and acct.startswith("5")): return "Cost of product revenue"
    if dept == "PROSERV": return "Cost of professional services"
    return {"SALES": "Sales and marketing", "MARKETING": "Sales and marketing", "RND": "Research and development", "GA": "General and administrative"}[dept]


ADJ = {"6050": "SBC", "5300": "AMORT", "6800": "AMORT", "7100": "ACQ", "7200": "RESTR", "7300": "IMPAIR"}


def pnl_actuals(extra=()):
    """GAAP / non-GAAP P&L by fiscal year from the GL (actuals)."""
    gl = rows("gl_actuals.csv") + rows("incoming/gl_actuals_2027_01.csv")
    out = {}
    for r in gl:
        f = fy(r["PERIOD"]); o = out.setdefault(f, {})
        line, amt = pnl_line(r["ACCOUNT_ID"], r["DEPT_ID"]), float(r["AMOUNT_USD"])
        o[("G", line)] = o.get(("G", line), 0) + amt
        adj = ADJ.get(r["ACCOUNT_ID"])
        if adj:
            o[("A", adj)] = o.get(("A", adj), 0) + amt
            o[("AL", adj, line)] = o.get(("AL", adj, line), 0) + amt
    res = {}
    for f, o in out.items():
        g = lambda l: o.get(("G", l), 0.0)
        prod, ps = g("Product revenue"), g("Professional services revenue")
        rev = prod + ps
        cogs_p, cogs_s = g("Cost of product revenue"), g("Cost of professional services")
        opx = sum(g(l) for l in ("Sales and marketing", "Research and development", "General and administrative"))
        gaap_oi = rev - cogs_p - cogs_s - opx
        adj_tot = sum(v for k, v in o.items() if k[0] == "A")
        ap = sum(o.get(("AL", a, "Cost of product revenue"), 0) for a in ("SBC", "AMORT"))
        res[f] = {"revenue": rev, "product_rev": prod, "gaap_pgm": (prod - cogs_p) / prod, "ng_pgm": (prod - cogs_p + ap) / prod,
                  "gaap_oi": gaap_oi, "gaap_om": gaap_oi / rev, "ng_oi": gaap_oi + adj_tot, "ng_om": (gaap_oi + adj_tot) / rev,
                  "sbc_pct": o.get(("A", "SBC"), 0) / rev,
                  **{"adj_" + a: o.get(("A", a), 0) for a in ("SBC", "AMORT", "ACQ", "RESTR", "IMPAIR")}}
    return res


def q3_bridge(fyear=2027, quarter=3):
    """GAAP -> non-GAAP operating income bridge for one fiscal quarter from the GL."""
    gl = rows("gl_actuals.csv") + rows("incoming/gl_actuals_2027_01.csv")
    gaap_oi, adj = 0.0, {}
    for r in gl:
        if fy(r["PERIOD"]) != fyear or fq(r["PERIOD"]) != quarter:
            continue
        line, amt = pnl_line(r["ACCOUNT_ID"], r["DEPT_ID"]), float(r["AMOUNT_USD"])
        if line in ("Interest income", "Income taxes"):
            continue
        gaap_oi += amt if line.endswith("revenue") and line.startswith(("Product", "Professional")) else -amt
        a = ADJ.get(r["ACCOUNT_ID"])
        if a:
            adj[a] = adj.get(a, 0) + amt
    return gaap_oi, adj, gaap_oi + sum(adj.values())


if __name__ == "__main__":
    op = opening()
    c = op["customers"]
    print("Opening (Jan 2027): active customers %d (capacity %d), Jan product rev %.2f, deferred rev %.2f, RPO %.2f, HC %d" % (
        len(c), sum(not x["on_demand"] for x in c), sum(x["dec_product_rev"] for x in c),
        sum(x["deferred_rev"] for x in c), sum(x["rpo"] for x in c), sum(op["hc_" + d.lower()] for d in fm.DEPTS)))
    for f, a in sorted(pnl_actuals().items()):
        print("FY%d actual rev %.2f prodGM gaap %.4f ng %.4f | op margin gaap %.4f ng %.4f | SBC %% %.4f | adj %s" % (
            f, a["revenue"], a["gaap_pgm"], a["ng_pgm"], a["gaap_om"], a["ng_om"], a["sbc_pct"],
            {k[4:]: round(v, 2) for k, v in a.items() if k.startswith("adj_")}))
    g, adj, ng = q3_bridge()
    print("Q3 FY2027 operating income bridge: GAAP %.2f + %s = non-GAAP %.2f" % (g, {k: round(v, 2) for k, v in adj.items()}, ng))
    for name, over in SCENARIOS:
        d = drivers(); d.update(over)
        print("\n==", name)
        for y in fm.annual_summary(fm.run(d, op)):
            print("FY%d prodRev %13.2f AI %11.2f totRev %13.2f pGM %.4f gaapPGM %.4f nonGAAPmgn %.4f gaapMgn %.4f SBC%% %.4f FCF %13.2f RPO %13.2f cRPO %13.2f NRR %.4f 1M %.1f G2K %.1f cash %13.2f HC %.1f" % (
                y["FISCAL_YEAR"], y["PRODUCT_REV"], y["AI_REV"], y["TOTAL_REV"], y["PRODUCT_GROSS_MARGIN"], y["GAAP_PRODUCT_GROSS_MARGIN"], y["NONGAAP_OP_MARGIN"], y["GAAP_OP_MARGIN"], y["SBC_PCT_REV"],
                y["FREE_CASH_FLOW"], y["RPO"], y["CRPO"], y["NRR"], y["CUSTOMERS_1M"], y["G2000_CUSTOMERS"], y["ENDING_CASH"], y["HEADCOUNT"]))
