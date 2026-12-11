"""Driver-based operating plan for a fictional ~100-person simulation SaaS
company that also sells some hardware (synthetic data only).

Pure Python (no third-party imports) so the same code runs:
  * locally in tests (snowpark/test_fpa_model.py, scripts/verify_local.py), and
  * inside Snowflake, embedded in the Snowpark procedure in sql/06_snowpark_forecast.sql.

Forecasting approach (carried over from the author's earlier planning model):
  * Software: opening ARR by segment, new logos x ACV with quarterly booking weights,
    expansion / contraction / churn rates, commit revenue plus overage at a multiple,
    implementation services spread over the implementation window, compute COGS from
    core-hours.
  * Hardware: list price -> net selling price by channel; FOB backed into the target gross
    margin at the tariff rate the supply contract was priced at; landed cost =
    (FOB + freight) x (1 + tariff) + destination fees; an alternate sourcing lane with an FOB
    premium, its own duty, one-time setup cost and longer lead time; algebraic breakeven
    tariff between the lanes; extra working capital from the longer lead time.
  * Opex: driver-sized headcount by department x loaded cost with merit, plus
    revenue- and head-driven non-people costs; EBITDA, D&A and a simple cash bridge.
"""
from __future__ import annotations

import math

MONTHS = 36  # Jan FY2027 .. Dec FY2029
FIRST_YEAR = 2027
SEGMENTS = ("SMB", "MID", "ENT")
PRODUCTS = ("EDGE_APPLIANCE", "SENSOR_KIT")
DEPTS = ("SALES", "MARKETING", "RND", "CUSTOMER_SUCCESS", "OPERATIONS", "GA")

DEFAULT_DRIVERS = {
    # --- software subscriptions ---
    "acv_smb": 27000.0, "acv_mid": 79000.0, "acv_ent": 203000.0,
    "new_logos_smb": 36.0, "new_logos_mid": 14.0, "new_logos_ent": 5.0,
    "new_logo_growth": 0.10,              # yearly growth in new logos after FY2027
    "q1_weight": 0.20, "q2_weight": 0.25, "q3_weight": 0.25, "q4_weight": 0.30,
    "expansion_rate": 0.14, "contraction_rate": 0.04, "churn_rate": 0.08,  # annual, on opening ARR
    "price_change": 0.0,                  # scenario: % change to new ACV and hardware price
    "price_churn_elasticity": 0.5,        # churn rises 0.5% per 1% price increase
    "utilization": 1.05, "overage_multiple": 1.25,
    "commit_rate_per_core_hour": 0.40, "cloud_cogs_per_core_hour": 0.10,
    "impl_fee_pct": 0.20, "impl_months": 3.0, "impl_cogs_pct": 0.55,
    # --- hardware ---
    "list_edge_appliance": 24000.0, "list_sensor_kit": 2400.0,
    "target_gm_edge_appliance": 0.38, "target_gm_sensor_kit": 0.45,
    "units_edge_appliance": 160.0, "units_sensor_kit": 1400.0,
    "hw_growth_y2": 0.12, "hw_growth_y3": 0.08,
    "direct_share": 0.60, "direct_discount": 0.10,
    "reseller_margin": 0.25, "reseller_mdf": 0.03,
    "freight_edge_appliance": 180.0, "freight_sensor_kit": 12.0,
    "dest_fees_edge_appliance": 45.0, "dest_fees_sensor_kit": 3.0,
    "contract_tariff_rate": 0.25,         # tariff when supplier FOB was negotiated
    "tariff_rate": 0.35,                  # scenario: current tariff on lane A
    "sourcing_lane": 0.0,                 # 0 = lane A (current CM), 1 = lane B (alternate CM)
    "lane_b_fob_premium": 0.07, "lane_b_duty": 0.0,
    "lane_b_setup_usd": 250000.0, "lane_b_setup_years": 2.0,
    "prod_days": 45.0, "boat_days": 30.0, "lane_b_extra_lead_days": 45.0,
    "deposit_pct": 0.30, "warranty_pct": 0.02,
    # --- people and opex ---
    "hc_growth_y1": 0.12, "hc_growth_y2": 0.10, "hc_growth_y3": 0.08,
    "headcount_change": 0.0,              # scenario: extra heads vs plan from Jan FY2027
    "loaded_cost_sales": 190000.0, "loaded_cost_marketing": 165000.0,
    "loaded_cost_rnd": 210000.0, "loaded_cost_customer_success": 140000.0,
    "loaded_cost_operations": 125000.0, "loaded_cost_ga": 160000.0,
    "merit": 0.035,
    "marketing_programs_pct": 0.06, "software_per_head": 4800.0, "rent_per_head": 9000.0,
    "te_per_head_sales": 18000.0, "te_per_head_other": 3000.0,
    "professional_fees": 600000.0, "commission_pct_new_arr": 0.08,
    # --- capital and cash ---
    "capex_pct": 0.015, "opening_ppe": 1200000.0, "dep_life_months": 48.0,
    "collect_lag_months": 2.0,
}

SEASONALITY = (0.065, 0.065, 0.075, 0.075, 0.080, 0.085, 0.080, 0.080, 0.090, 0.095, 0.105, 0.105)


def _lane_costs(d: dict) -> dict:
    """Per-unit net price, FOB and landed cost by product for both sourcing lanes."""
    out = {}
    price_mult = 1 + d["price_change"]
    for p in PRODUCTS:
        k = p.lower()
        lst = d["list_" + k] * price_mult
        nsp_direct = lst * (1 - d["direct_discount"])
        nsp_reseller = lst * (1 - d["reseller_margin"]) * (1 - d["reseller_mdf"])
        nsp_blend = d["direct_share"] * nsp_direct + (1 - d["direct_share"]) * nsp_reseller
        # FOB is backed into the target margin on the reseller (reference) price at the
        # contract tariff, before any scenario price change, like a negotiated supply price.
        ref = d["list_" + k] * (1 - d["reseller_margin"]) * (1 - d["reseller_mdf"])
        fob_a = (ref * (1 - d["target_gm_" + k]) - d["dest_fees_" + k]) / (1 + d["contract_tariff_rate"]) - d["freight_" + k]
        fob_b = fob_a * (1 + d["lane_b_fob_premium"])
        fr, dest = d["freight_" + k], d["dest_fees_" + k]
        landed_a = (fob_a + fr) * (1 + d["tariff_rate"]) + dest
        landed_b = (fob_b + fr) * (1 + d["lane_b_duty"]) + dest
        out[p] = dict(nsp=nsp_blend, fob_a=fob_a, fob_b=fob_b, landed_a=landed_a,
                      landed_b=landed_b, tariff_a=(fob_a + fr) * d["tariff_rate"],
                      duty_b=(fob_b + fr) * d["lane_b_duty"])
    return out


def breakeven_tariff(d: dict) -> dict:
    """Tariff on lane A at which lane B is equally expensive (unit-weighted), excluding and
    including lane B's one-time setup cost amortized over year-1 units."""
    lc = _lane_costs(d)
    units = {p: d["units_" + p.lower()] for p in PRODUCTS}
    total = sum(units.values())
    if total == 0:
        return {"breakeven_ex_setup": 0.0, "breakeven_full": 0.0}
    a = sum(units[p] * (lc[p]["fob_a"] + d["freight_" + p.lower()]) for p in PRODUCTS) / total
    b = sum(units[p] * lc[p]["fob_b"] for p in PRODUCTS) / total
    fr = sum(units[p] * d["freight_" + p.lower()] for p in PRODUCTS) / total
    duty = sum(units[p] * lc[p]["duty_b"] for p in PRODUCTS) / total
    setup_per_unit = (d["lane_b_setup_usd"] / max(d["lane_b_setup_years"], 1)) / total
    return {"breakeven_ex_setup": (b + fr + duty) / a - 1,
            "breakeven_full": (b + fr + duty + setup_per_unit) / a - 1}


def run(drivers: dict, opening: dict) -> list[dict]:
    """Return 36 monthly rows. `opening` holds actuals at Dec FY2026:
    arr_<seg>, logos_<seg>, hc_<dept>, cash, ar, inventory."""
    d = dict(DEFAULT_DRIVERS)
    d.update({k: float(v) for k, v in drivers.items() if v is not None})
    lane_b = d["sourcing_lane"] >= 0.5
    lc = _lane_costs(d)
    qw = (d["q1_weight"], d["q2_weight"], d["q3_weight"], d["q4_weight"])
    churn = d["churn_rate"] * (1 + d["price_churn_elasticity"] * d["price_change"])
    churn = min(max(churn, 0.0), 1.0)
    lead_days = d["prod_days"] + d["boat_days"] + (d["lane_b_extra_lead_days"] if lane_b else 0)
    lead_months = int(round(lead_days / 30.0))
    setup_month = (d["lane_b_setup_usd"] / max(d["lane_b_setup_years"], 1) / 12) if lane_b else 0.0

    arr = {s: float(opening["arr_" + s.lower()]) for s in SEGMENTS}
    hc0 = {dp: float(opening["hc_" + dp.lower()]) for dp in DEPTS}
    total_hc0 = sum(hc0.values()) or 1.0
    extra = {dp: d["headcount_change"] * hc0[dp] / total_hc0 for dp in DEPTS}
    hc_growth = (d["hc_growth_y1"], d["hc_growth_y2"], d["hc_growth_y3"])
    hw_growth = (1.0, 1 + d["hw_growth_y2"], (1 + d["hw_growth_y2"]) * (1 + d["hw_growth_y3"]))

    new_arr_hist = []  # for implementation revenue spreading
    lag = int(d["collect_lag_months"])
    rev_hist = [float(opening["ar"]) / lag] * lag if lag > 0 else []
    cash, inv_prev, ar_prev = float(opening["cash"]), float(opening["inventory"]), float(opening["ar"])
    ppe_capex = []
    hw_cogs_by_month = []
    # pre-compute hardware so inventory can look ahead
    for m in range(MONTHS + 12):
        y = min(m // 12, 2)
        units = {p: d["units_" + p.lower()] * hw_growth[y] * SEASONALITY[m % 12] for p in PRODUCTS}
        landed = {p: (lc[p]["landed_b"] if lane_b else lc[p]["landed_a"]) for p in PRODUCTS}
        hw_cogs_by_month.append((units, sum(units[p] * landed[p] for p in PRODUCTS)))

    rows = []
    for m in range(MONTHS):
        y = m // 12
        q = (m % 12) // 3
        fy = FIRST_YEAR + y
        logo_growth = (1 + d["new_logo_growth"]) ** y
        begin_arr = sum(arr.values())
        new_arr = 0.0
        exp = con = chn = 0.0
        for s in SEGMENTS:
            k = s.lower()
            new = d["new_logos_" + k] * logo_growth * qw[q] / 3 * d["acv_" + k] * (1 + d["price_change"])
            e, c, x = arr[s] * d["expansion_rate"] / 12, arr[s] * d["contraction_rate"] / 12, arr[s] * churn / 12
            arr[s] = arr[s] + new + e - c - x
            new_arr += new; exp += e; con += c; chn += x
        end_arr = sum(arr.values())
        basis = (begin_arr + end_arr) / 2
        sub_rev = basis / 12
        ovg_rev = max(d["utilization"] - 1, 0) * basis * d["overage_multiple"] / 12
        compute_cogs = basis / d["commit_rate_per_core_hour"] / 12 * d["utilization"] * d["cloud_cogs_per_core_hour"]
        new_arr_hist.append(new_arr)
        im = int(d["impl_months"])
        svc_rev = sum(new_arr_hist[j] * d["impl_fee_pct"] / im for j in range(max(0, m - im + 1), m + 1)) if im > 0 else 0.0
        svc_cogs = svc_rev * d["impl_cogs_pct"]

        units, hw_cogs = hw_cogs_by_month[m]
        hw_rev = sum(units[p] * lc[p]["nsp"] for p in PRODUCTS)
        tariff = 0.0 if lane_b else sum(units[p] * lc[p]["tariff_a"] for p in PRODUCTS)
        warranty = hw_rev * d["warranty_pct"]
        hw_cogs_total = hw_cogs + warranty + setup_month * (1 if (lane_b and y < d["lane_b_setup_years"]) else 0)

        total_rev = sub_rev + ovg_rev + svc_rev + hw_rev
        total_cogs = compute_cogs + svc_cogs + hw_cogs_total
        gp = total_rev - total_cogs

        # headcount: linear ramp to year-end target within each year
        people = 0.0
        hc_total = 0.0
        for dp in DEPTS:
            start = hc0[dp]
            for yy in range(y):
                start *= 1 + hc_growth[yy]
            target = start * (1 + hc_growth[y])
            hc = start + (target - start) * ((m % 12) + 1) / 12 + extra[dp]
            hc_total += hc
            people += hc * d["loaded_cost_" + dp.lower()] * (1 + d["merit"]) ** (y + 1) / 12
        sales_hc_share = hc0["SALES"] / total_hc0
        te = hc_total * sales_hc_share * d["te_per_head_sales"] / 12 + hc_total * (1 - sales_hc_share) * d["te_per_head_other"] / 12
        other_opex = (total_rev * d["marketing_programs_pct"]
                      + hc_total * (d["software_per_head"] + d["rent_per_head"]) / 12
                      + te + d["professional_fees"] / 12
                      + new_arr * d["commission_pct_new_arr"])
        opex = people + other_opex
        ebitda = gp - opex

        capex = total_rev * d["capex_pct"]
        ppe_capex.append(capex)
        da = d["opening_ppe"] / d["dep_life_months"] + sum(ppe_capex) / d["dep_life_months"]
        ebit = ebitda - da

        rev_hist.append(total_rev)
        # AR = the last `lag` months of revenue (opening AR spread evenly over the lag window)
        ar = sum(rev_hist[-lag:]) if lag > 0 else 0.0
        # inventory on hand / in transit covers the next `lead_months` of hardware COGS
        inv = sum(hw_cogs_by_month[j][1] for j in range(m + 1, m + 1 + lead_months))
        d_ar, d_inv = ar - ar_prev, inv - inv_prev
        fcf = ebitda - capex - d_ar - d_inv
        cash += fcf
        ar_prev, inv_prev = ar, inv

        rows.append({
            "PERIOD": "%d-%02d-01" % (fy, m % 12 + 1), "FISCAL_YEAR": fy,
            "BEGIN_ARR": begin_arr, "NEW_ARR": new_arr, "EXPANSION_ARR": exp,
            "CONTRACTION_ARR": con, "CHURN_ARR": chn, "END_ARR": end_arr,
            "SUBSCRIPTION_REV": sub_rev, "OVERAGE_REV": ovg_rev, "SERVICES_REV": svc_rev,
            "HARDWARE_REV": hw_rev, "TOTAL_REV": total_rev,
            "COMPUTE_COGS": compute_cogs, "SERVICES_COGS": svc_cogs, "HARDWARE_COGS": hw_cogs_total,
            "TARIFF_COST": tariff, "TOTAL_COGS": total_cogs, "GROSS_PROFIT": gp,
            "PEOPLE_COST": people, "OTHER_OPEX": other_opex, "TOTAL_OPEX": opex,
            "EBITDA": ebitda, "DA": da, "EBIT": ebit, "HEADCOUNT": hc_total,
            "HW_UNITS": sum(units.values()), "CAPEX": capex, "DELTA_AR": d_ar,
            "DELTA_INVENTORY": d_inv, "FREE_CASH_FLOW": fcf, "ENDING_CASH": cash,
        })
    return rows


def annual_summary(rows: list[dict]) -> list[dict]:
    out = []
    for fy in sorted({r["FISCAL_YEAR"] for r in rows}):
        yr = [r for r in rows if r["FISCAL_YEAR"] == fy]
        s = {k: sum(r[k] for r in yr) for k in ("TOTAL_REV", "HARDWARE_REV", "SUBSCRIPTION_REV", "OVERAGE_REV",
                                                "SERVICES_REV", "GROSS_PROFIT", "TOTAL_OPEX", "EBITDA",
                                                "TARIFF_COST", "FREE_CASH_FLOW")}
        s.update(FISCAL_YEAR=fy, END_ARR=yr[-1]["END_ARR"], ENDING_CASH=yr[-1]["ENDING_CASH"],
                 HEADCOUNT=yr[-1]["HEADCOUNT"],
                 GROSS_MARGIN=s["GROSS_PROFIT"] / s["TOTAL_REV"] if s["TOTAL_REV"] else 0.0)
        out.append(s)
    return out


def extra_lead_cash(drivers: dict) -> float:
    """Extra working capital tied up if all FY2027 hardware moves to lane B (source-model formula)."""
    d = dict(DEFAULT_DRIVERS); d.update(drivers)
    lc = _lane_costs(d)
    cogs_a = sum(d["units_" + p.lower()] * lc[p]["landed_a"] for p in PRODUCTS)
    cogs_b = sum(d["units_" + p.lower()] * lc[p]["landed_b"] for p in PRODUCTS)
    lead_a = d["prod_days"] + d["boat_days"]
    lead_b = lead_a + d["lane_b_extra_lead_days"]
    extra = cogs_b / 365 * lead_b - cogs_a / 365 * lead_a
    return extra * (1 + d["deposit_pct"])
