"""Driver-based operating plan for "Snowflake Jr. (Demo)", a fictional ~100-person data platform company
that runs a CONSUMPTION business model like the one Snowflake describes in its public filings.
All numbers are synthetic.

Pure Python (no third-party imports) so the same code runs locally (tests, verify script) and
inside Snowflake, embedded in the Snowpark procedures in sql/06_snowpark_forecast.sql.

Mechanics
  * Customers sign prepaid capacity contracts (1-3 years, billed annually in advance) or use
    on-demand (billed monthly in arrears). Product revenue is recognized as credits are consumed:
    compute, storage, data transfer and AI services.
  * Each existing customer is projected individually: consumption growth by size tier, churn as an
    expected-value survival curve, optimization (usage cuts), price per credit and edition mix.
  * New logos arrive by tier and quarter and follow a ramp curve to steady-state consumption.
  * Capacity billing: annual commit invoiced at each contract anniversary; consumption draws down
    deferred revenue; consumption above the prepaid balance is billed in arrears (overage).
    Renewals sign a new total contract value (TCV), which feeds RPO.
  * COGS: hyperscaler hosting per credit / TB by cloud, AI inference cost, support and services
    people. Opex: S&M, R&D, G&A sized by headcount. SBC is shown separately (non-GAAP excludes it).
  * Cash: collections of billings (one-month lag) minus cash costs and capex = free cash flow.
"""
from __future__ import annotations

MONTHS = 36          # Feb 2027 .. Jan 2030 = FY2028 .. FY2030 (fiscal year ends Jan 31, as at Snowflake)
LOOKAHEAD = 12       # extra months projected for cRPO and next-12-month commits
FIRST_YEAR = 2028     # first forecast fiscal year (FY2028 = Feb 2027 - Jan 2028)
OPENING_MONTH = "2027-01-01"   # last actual month (end of FY2027)
TIERS = ("SMALL", "MID", "LARGE")
DEPTS = ("SALES", "MARKETING", "RND", "GA", "SUPPORT", "PROSERV")   # SUPPORT and PROSERV sit in COGS
OPEX_DEPTS = ("SALES", "MARKETING", "RND", "GA")

# Illustrative list price per credit by edition (structure modeled on Snowflake's public Service
# Consumption Table; Snowflake Jr. (Demo) is fictional) and region uplift.
LIST_PRICE = {"STANDARD": 2.00, "ENTERPRISE": 3.00, "BUSINESS_CRITICAL": 4.00}
REGION_UPLIFT = {"US": 1.00, "EU": 1.30, "APAC": 1.25}
STORAGE_PRICE_TB = 23.00
HOSTING_COST_PER_CREDIT = {"AWS": 0.45, "AZURE": 0.50, "GCP": 0.47}
STORAGE_COST_TB = {"AWS": 8.2, "AZURE": 8.7, "GCP": 8.4}
Q_WEIGHTS = (0.20, 0.25, 0.25, 0.30)

DEFAULT_DRIVERS = {
    # consumption growth of existing customers (annual) and logo churn (annual), by tier
    "growth_small": 0.30, "growth_mid": 0.26, "growth_large": 0.20,
    "churn_small": 0.10, "churn_mid": 0.05, "churn_large": 0.02,
    # new logos per year (FY2027) and growth in new logos per year
    "new_logos_small": 40.0, "new_logos_mid": 10.0, "new_logos_large": 2.0,
    "new_logo_growth": 0.10,
    # steady-state monthly product revenue of a new logo after ramp, and ramp curve
    "steady_rev_small": 2200.0, "steady_rev_mid": 14000.0, "steady_rev_large": 50000.0,
    "ramp_start": 0.20, "ramp_months": 12.0,
    "new_mix_compute": 0.86, "new_mix_storage": 0.11, "new_mix_transfer": 0.03,
    # pricing
    "capacity_discount": 0.15,               # blended platform-credit discount on capacity
    "price_change": 0.0,                     # SCENARIO: % change in price per credit (phased in over renewals, 12 months)
    "bc_mix_shift": 0.0,                     # SCENARIO: share of Enterprise consumption moving to Business Critical
    # consumption optimization / slowdown
    "optimization_pct": 0.0,                 # SCENARIO: % cut in compute credits by customers
    "optimization_ramp_months": 3.0,
    # AI product (AI services revenue as a share of compute revenue)
    "ai_share_target": 0.08,                 # share of compute revenue reached in 24 months at ramp 1.0
    "ai_ramp": 1.0,                          # SCENARIO: AI product ramp multiplier
    "ai_cogs_pct": 0.55,
    # hyperscaler cost
    "hosting_cost_change": 0.0,              # SCENARIO: % change in hosting cost per credit / TB / inference
    "transfer_cogs_pct": 0.70,
    # large customer churn / downsell
    "top_customer_downsell": 0.0,            # SCENARIO: 1.0 = top customer churns, 0.5 = halves consumption
    "top_customer_downsell_month": 7.0,      # month of FY2027 it happens (1-12)
    # contracts and billing
    "commit_coverage": 0.95,                 # renewal commit as share of expected next-12-month consumption
    "renewal_term_years": 3.0,
    "services_pct": 0.04,                    # professional services revenue as % of product revenue
    "services_cogs_markup": 0.10,            # non-people services cost as % of services revenue
    # people and opex (headcount growth per year, loaded cost per head)
    "hc_growth_y1": 0.25, "hc_growth_y2": 0.20, "hc_growth_y3": 0.16,
    "headcount_change": 0.0,
    "loaded_cost_sales": 250000.0, "loaded_cost_marketing": 210000.0, "loaded_cost_rnd": 270000.0,
    "loaded_cost_ga": 170000.0, "loaded_cost_support": 150000.0, "loaded_cost_proserv": 165000.0,
    "merit": 0.035,
    # SBC-related charges (stock comp + employer payroll tax on equity), % of revenue by function,
    # calibrated to the Q3 FY27 release shape: R&D ~15%, S&M ~6%, G&A ~3%, cost of revenue ~2.6% (total ~27%)
    "sbc_pct_cogs_product": 0.018, "sbc_pct_ps": 0.27, "sbc_pct_sm": 0.063, "sbc_pct_rnd": 0.152, "sbc_pct_ga": 0.030,
    "payroll_tax_pct_sbc": 0.035,            # cash employer payroll tax inside SBC-related charges
    "amort_cogs_monthly": 60000.0, "amort_sm_monthly": 28000.0, "amort_rnd_monthly": 5000.0,   # acquired intangibles
    "acq_expense_monthly": 0.0, "restructuring_monthly": 0.0, "impairment_monthly": 0.0,
    "interest_rate": 0.04, "tax_pct_revenue": 0.01,
    "marketing_programs_pct": 0.07, "commission_pct_billings": 0.05, "rnd_cloud_pct": 0.02,
    "software_per_head": 6000.0, "rent_per_head": 9000.0, "te_per_head": 5000.0,
    "professional_fees": 900000.0,
    "capex_pct": 0.01, "opening_ppe": 1500000.0, "dep_life_months": 36.0,
    "collect_lag_months": 1.0,
}


def ramp(k: int, d: dict) -> float:
    """Share of steady-state consumption k months after go-live (k = 0 is the first month)."""
    return min(1.0, d["ramp_start"] + (1 - d["ramp_start"]) * k / d["ramp_months"])


def _phase(m: int, months: float) -> float:
    return min(1.0, (m + 1) / months) if months > 0 else 1.0


def _project(d: dict, opening: dict, n: int):
    """Project product revenue for n months. Returns (customers, vintages) with monthly lists."""
    custs = opening["customers"]
    top_id = max(custs, key=lambda c: c["dec_product_rev"])["customer_id"] if custs else None
    out = []
    for c in custs:
        t = c["tier"].lower()
        g, ch = d["growth_" + t], d["churn_" + t]
        rows = []
        for m in range(n):
            surv = (1 - ch) ** ((m + 1) / 12)
            grow = (1 + g) ** ((m + 1) / 12)
            opt = 1 - d["optimization_pct"] * _phase(m, d["optimization_ramp_months"])
            pm = 1 + d["price_change"] * _phase(m, 12)
            if c["edition"] == "ENTERPRISE":
                pm *= 1 + d["bc_mix_shift"] * (LIST_PRICE["BUSINESS_CRITICAL"] / LIST_PRICE["ENTERPRISE"] - 1) * _phase(m, 12)
            down = 1.0
            if c["customer_id"] == top_id and m + 1 >= d["top_customer_downsell_month"]:
                down = 1 - d["top_customer_downsell"]
            k = surv * down
            credits = c["dec_compute_credits"] * grow * opt * k
            compute = c["dec_compute_rev"] * grow * opt * pm * k
            ai_share = c["ai_share"] + max(0.0, d["ai_share_target"] - c["ai_share"]) * d["ai_ramp"] * _phase(m, 24)
            storage_tb = c["dec_storage_tb"] * grow * k
            rows.append({
                "credits": credits, "compute": compute, "ai": compute * ai_share,
                "storage": c["dec_storage_rev"] * grow * k, "storage_tb": storage_tb,
                "transfer": c["dec_transfer_rev"] * grow * opt * k, "surv": k,
            })
        out.append((c, rows))
    vint = []  # one pseudo-customer per (tier, start month) carrying a fractional logo count
    base_price = sum(LIST_PRICE.values()) / 3 * (1 - d["capacity_discount"])
    for t in TIERS:
        lt = t.lower()
        for s in range(n):
            y = s // 12
            cnt = d["new_logos_" + lt] * (1 + d["new_logo_growth"]) ** y * Q_WEIGHTS[(s % 12) // 3] / 3
            rows = []
            for m in range(n):
                if m < s:
                    rows.append(None)
                    continue
                age = m - s
                surv = (1 - d["churn_" + lt]) ** (age / 12)
                grow = (1 + d["growth_" + lt]) ** (age / 12)
                opt = 1 - d["optimization_pct"] * _phase(m, d["optimization_ramp_months"])
                pm = 1 + d["price_change"] * _phase(m, 12)
                rev = d["steady_rev_" + lt] * ramp(age, d) * grow * surv
                compute = rev * d["new_mix_compute"] * opt * pm
                ai_share = 0.03 + max(0.0, d["ai_share_target"] - 0.03) * d["ai_ramp"] * _phase(m, 24)
                rows.append({
                    "credits": rev * d["new_mix_compute"] * opt / base_price, "compute": compute,
                    "ai": compute * ai_share, "storage": rev * d["new_mix_storage"],
                    "storage_tb": rev * d["new_mix_storage"] / STORAGE_PRICE_TB,
                    "transfer": rev * d["new_mix_transfer"] * opt, "surv": surv,
                })
            vint.append(({"tier": t, "start": s, "count": cnt}, rows))
    return out, vint


def _prod(r: dict) -> float:
    return r["compute"] + r["ai"] + r["storage"] + r["transfer"]


def run(drivers: dict, opening: dict) -> list[dict]:
    """36 monthly rows. `opening` = {"customers": [...], "hc_<dept>": n, "cash": x, "ar": x}.
    Each customer: customer_id, tier, edition, cloud, region, g2000, on_demand, dec_compute_rev,
    dec_compute_credits, dec_storage_rev, dec_storage_tb, dec_transfer_rev, ai_share,
    dec_product_rev, rev_prior_fy, deferred_rev, rpo, annual_commit, months_to_anniversary,
    months_to_renewal."""
    d = dict(DEFAULT_DRIVERS)
    d.update({k: float(v) for k, v in drivers.items() if v is not None})
    n = MONTHS + LOOKAHEAD
    custs, vints = _project(d, opening, n)
    cost_mult = 1 + d["hosting_cost_change"]

    # ---- billing, deferred revenue, RPO per existing customer -------------------------------
    billings = [0.0] * n; cap_rec = [0.0] * n; arrears = [0.0] * n; bookings = [0.0] * n
    dr_tot = [0.0] * n; rpo_tot = [0.0] * n; crpo_tot = [0.0] * n
    for c, rows in custs:
        prod = [_prod(r) for r in rows]
        if c["on_demand"]:
            for m in range(n):
                arrears[m] += prod[m]
            continue
        dr, rpo, annual = c["deferred_rev"], c["rpo"], c["annual_commit"]
        anniv, renew = int(c["months_to_anniversary"]), int(c["months_to_renewal"])
        term_m = int(d["renewal_term_years"] * 12)
        for m in range(n):
            if m == renew:
                annual = d["commit_coverage"] * sum(prod[m:m + 12]) * (12 / max(1, len(prod[m:m + 12])))
                tcv = annual * d["renewal_term_years"]
                rpo += tcv; bookings[m] += tcv
                renew += term_m
                anniv = m
            if m == anniv:
                billings[m] += annual; dr += annual
                anniv += 12
            rec = min(dr, prod[m])
            dr -= rec; rpo = max(0.0, rpo - prod[m])
            cap_rec[m] += rec; arrears[m] += prod[m] - rec
            dr_tot[m] += dr; rpo_tot[m] += rpo
            crpo_tot[m] += min(rpo, sum(prod[m + 1:m + 13]))
    for v, rows in vints:  # new logos sign a 1-year capacity contract at go-live, then renew annually
        cnt, s = v["count"], v["start"]
        dr = rpo = 0.0
        for m in range(s, n):
            age = m - s
            prod = _prod(rows[m]) * cnt
            if age % 12 == 0:
                nxt = sum(_prod(rows[j]) * cnt for j in range(m, min(n, m + 12)))
                commit = d["commit_coverage"] * nxt
                billings[m] += commit; bookings[m] += commit; dr += commit; rpo += commit
            rec = min(dr, prod)
            dr -= rec; rpo = max(0.0, rpo - prod)
            cap_rec[m] += rec; arrears[m] += prod - rec
            dr_tot[m] += dr; rpo_tot[m] += rpo
            crpo_tot[m] += min(rpo, sum(_prod(rows[j]) * cnt for j in range(m + 1, min(n, m + 13))))

    # ---- headcount ----------------------------------------------------------------------------
    hc0 = {dp: float(opening["hc_" + dp.lower()]) for dp in DEPTS}
    tot0 = sum(hc0.values()) or 1.0
    extra = {dp: d["headcount_change"] * hc0[dp] / tot0 for dp in DEPTS}
    hcg = (d["hc_growth_y1"], d["hc_growth_y2"], d["hc_growth_y3"])

    rows_out = []
    cash = float(opening["cash"]); ar_prev = float(opening["ar"]); dr_prev = sum(c["deferred_rev"] for c in opening["customers"])
    lag = int(d["collect_lag_months"]); capex_hist = []
    bill_hist = [float(opening["ar"]) / max(lag, 1)] * lag
    for m in range(MONTHS):
        y = m // 12
        compute = ai = storage = transfer = credits = storage_tb = 0.0
        hosting = storage_cogs = 0.0
        for c, rows in custs:
            r = rows[m]
            compute += r["compute"]; ai += r["ai"]; storage += r["storage"]; transfer += r["transfer"]
            hosting += r["credits"] * HOSTING_COST_PER_CREDIT[c["cloud"]] * cost_mult
            storage_cogs += r["storage_tb"] * STORAGE_COST_TB[c["cloud"]] * cost_mult
            credits += r["credits"]; storage_tb += r["storage_tb"]
        for v, rows in vints:
            r = rows[m]
            if r is None:
                continue
            k = v["count"]
            compute += r["compute"] * k; ai += r["ai"] * k; storage += r["storage"] * k; transfer += r["transfer"] * k
            hosting += r["credits"] * k * HOSTING_COST_PER_CREDIT["AWS"] * cost_mult
            storage_cogs += r["storage_tb"] * k * STORAGE_COST_TB["AWS"] * cost_mult
            credits += r["credits"] * k; storage_tb += r["storage_tb"] * k
        product = compute + ai + storage + transfer
        services = product * d["services_pct"]
        ai_cogs = ai * d["ai_cogs_pct"] * cost_mult
        transfer_cogs = transfer * d["transfer_cogs_pct"]

        hc, cash_comp, total_hc = {}, {}, 0.0
        for dp in DEPTS:
            start = hc0[dp]
            for yy in range(y):
                start *= 1 + hcg[yy]
            target = start * (1 + hcg[y])
            hc[dp] = start + (target - start) * ((m % 12) + 1) / 12 + extra[dp]
            cash_comp[dp] = hc[dp] * d["loaded_cost_" + dp.lower()] * (1 + d["merit"]) ** (y + 1) / 12
            total_hc += hc[dp]
        per_head = (d["software_per_head"] + d["rent_per_head"] + d["te_per_head"]) / 12
        support = cash_comp["SUPPORT"] + hc["SUPPORT"] * per_head
        proserv = cash_comp["PROSERV"] + hc["PROSERV"] * per_head + services * d["services_cogs_markup"]
        product_cogs = hosting + storage_cogs + transfer_cogs + ai_cogs + support
        revenue = product + services
        gross_profit = revenue - product_cogs - proserv
        capex = revenue * d["capex_pct"]; capex_hist.append(capex)
        da = d["opening_ppe"] / d["dep_life_months"] + sum(capex_hist) / d["dep_life_months"]
        sm = cash_comp["SALES"] + cash_comp["MARKETING"] + (hc["SALES"] + hc["MARKETING"]) * per_head \
            + revenue * d["marketing_programs_pct"] + billings[m] * d["commission_pct_billings"]
        rnd = cash_comp["RND"] + hc["RND"] * per_head + revenue * d["rnd_cloud_pct"]
        ga = cash_comp["GA"] + hc["GA"] * per_head + d["professional_fees"] / 12 + da   # D&A sits in G&A
        opex = sm + rnd + ga
        nongaap_oi = gross_profit - opex
        # non-GAAP adjustments (Snowflake's categories): SBC-related charges, amortization of acquired
        # intangibles, acquisition-related items, restructuring, office-exit impairment
        sbc_cp, sbc_ps = product * d["sbc_pct_cogs_product"], services * d["sbc_pct_ps"]
        sbc_sm, sbc_rnd, sbc_ga = (revenue * d["sbc_pct_sm"], revenue * d["sbc_pct_rnd"], revenue * d["sbc_pct_ga"])
        sbc = sbc_cp + sbc_ps + sbc_sm + sbc_rnd + sbc_ga
        am_cp, am_sm, am_rnd = d["amort_cogs_monthly"], d["amort_sm_monthly"], d["amort_rnd_monthly"]
        acq, restr, imp = d["acq_expense_monthly"], d["restructuring_monthly"], d["impairment_monthly"]
        gaap_oi = nongaap_oi - sbc - am_cp - am_sm - am_rnd - acq - restr - imp
        payroll_tax = sbc * d["payroll_tax_pct_sbc"]
        interest = cash * d["interest_rate"] / 12
        tax = revenue * d["tax_pct_revenue"]

        bill_total = billings[m] + arrears[m] + services
        bill_hist.append(bill_total)
        collections = bill_hist[-1 - lag] if lag > 0 else bill_total
        ar = sum(bill_hist[-lag:]) if lag > 0 else 0.0
        cash_costs = product_cogs + proserv + opex - da
        fcf = collections - cash_costs - payroll_tax + interest - tax - capex
        cash += fcf
        rows_out.append({
            "PERIOD": "%d-%02d-01" % ((2027 * 12 + 1 + m) // 12, (2027 * 12 + 1 + m) % 12 + 1),
            "FISCAL_YEAR": FIRST_YEAR + y, "FISCAL_QUARTER": (m % 12) // 3 + 1,
            "COMPUTE_REV": compute, "STORAGE_REV": storage, "TRANSFER_REV": transfer, "AI_REV": ai,
            "PRODUCT_REV": product, "SERVICES_REV": services, "TOTAL_REV": revenue,
            "CREDITS": credits, "STORAGE_TB": storage_tb,
            "HOSTING_COGS": hosting + storage_cogs + transfer_cogs, "AI_COGS": ai_cogs,
            "SUPPORT_COGS": support, "PRODUCT_COGS": product_cogs, "SERVICES_COGS": proserv,
            "GROSS_PROFIT": gross_profit, "SM_OPEX": sm, "RND_OPEX": rnd, "GA_OPEX": ga, "TOTAL_OPEX": opex,
            "DA": da, "NONGAAP_OP_INCOME": nongaap_oi,
            "SBC_COGS_PRODUCT": sbc_cp, "SBC_COGS_SERVICES": sbc_ps, "SBC_SM": sbc_sm, "SBC_RND": sbc_rnd, "SBC_GA": sbc_ga,
            "SBC": sbc, "AMORT_COGS_PRODUCT": am_cp, "AMORT_SM": am_sm, "AMORT_RND": am_rnd,
            "ACQ_EXPENSE": acq, "RESTRUCTURING": restr, "IMPAIRMENT": imp,
            "GAAP_PRODUCT_COGS": product_cogs + sbc_cp + am_cp, "GAAP_SERVICES_COGS": proserv + sbc_ps,
            "GAAP_SM_OPEX": sm + sbc_sm + am_sm, "GAAP_RND_OPEX": rnd + sbc_rnd + am_rnd,
            "GAAP_GA_OPEX": ga + sbc_ga + acq + restr + imp, "GAAP_OP_INCOME": gaap_oi,
            "INTEREST_INCOME": interest, "INCOME_TAX": tax,
            "GAAP_NET_INCOME": gaap_oi + interest - tax, "NONGAAP_NET_INCOME": nongaap_oi + interest - tax,
            "PAYROLL_TAX_EQUITY": payroll_tax, "ADJUSTED_FCF": fcf + payroll_tax,
            "HEADCOUNT": total_hc, "BILLINGS": bill_total, "CAPACITY_BILLINGS": billings[m],
            "BOOKINGS": bookings[m], "DEFERRED_REV": dr_tot[m], "RPO": rpo_tot[m], "CRPO": crpo_tot[m],
            "COLLECTIONS": collections, "CAPEX": capex, "FREE_CASH_FLOW": fcf, "ENDING_CASH": cash,
            "DELTA_DEFERRED_REV": dr_tot[m] - dr_prev,
        })
        dr_prev = dr_tot[m]
    # KPIs computed per fiscal year end (expected values; fractional logos for new vintages)
    kpi = kpis(d, opening, custs, vints)
    for r in rows_out:
        k = kpi.get(r["FISCAL_YEAR"], {})
        is_ye = r["PERIOD"].endswith("-01-01")
        r["NRR"] = k.get("NRR") if is_ye else None
        r["CUSTOMERS_1M"] = k.get("CUSTOMERS_1M") if is_ye else None
        r["G2000_CUSTOMERS"] = k.get("G2000") if is_ye else None
        r["CAPACITY_CUSTOMERS"] = k.get("CAPACITY_CUSTOMERS") if is_ye else None
    return rows_out


def kpis(d, opening, custs, vints) -> dict:
    """NRR (10-K style: cohort product revenue in year 2 / year 1), customers with trailing-12-month
    product revenue > $1M, fictional Forbes Global 2000 customers, capacity customers. Year-end, expected values."""
    out = {}
    for y in range(3):
        fy = FIRST_YEAR + y
        m0, m1 = 12 * y, 12 * y + 12
        num = den = c1m = g2k = capn = 0.0
        for c, rows in custs:
            cur = sum(_prod(r) for r in rows[m0:m1])
            prev = c["rev_prior_fy"] if y == 0 else sum(_prod(r) for r in rows[m0 - 12:m0])
            if not c["on_demand"]:
                num += cur; den += prev
                surv = rows[m1 - 1]["surv"]
                capn += surv
                if cur > 1_000_000:
                    c1m += surv if surv >= 0.5 else 0.0
                if c["g2000"]:
                    g2k += surv
        for v, rows in vints:
            if v["start"] >= m1:
                continue
            k = v["count"]
            cur = sum(_prod(rows[j]) for j in range(max(m0, v["start"]), m1)) * k
            if v["start"] < m0:
                num += cur
                den += sum(_prod(rows[j]) for j in range(max(m0 - 12, v["start"]), m0)) * k
            surv = rows[m1 - 1]["surv"] * k
            capn += surv
            if cur / k > 1_000_000:
                c1m += surv
            if v["tier"] == "LARGE":
                g2k += surv * 0.4
        out[fy] = {"NRR": num / den if den else None, "CUSTOMERS_1M": c1m, "G2000": g2k, "CAPACITY_CUSTOMERS": capn}
    return out


def annual_summary(rows: list[dict]) -> list[dict]:
    out = []
    for fy in sorted({r["FISCAL_YEAR"] for r in rows}):
        yr = [r for r in rows if r["FISCAL_YEAR"] == fy]
        s = {k: sum(r[k] for r in yr) for k in ("PRODUCT_REV", "AI_REV", "SERVICES_REV", "TOTAL_REV", "PRODUCT_COGS",
                                                "GROSS_PROFIT", "TOTAL_OPEX", "NONGAAP_OP_INCOME", "SBC",
                                                "GAAP_OP_INCOME", "BILLINGS", "FREE_CASH_FLOW", "ADJUSTED_FCF",
                                                "GAAP_PRODUCT_COGS", "AMORT_COGS_PRODUCT", "SBC_COGS_PRODUCT",
                                                "GAAP_NET_INCOME", "NONGAAP_NET_INCOME")}
        last = yr[-1]
        s.update(FISCAL_YEAR=fy, RPO=last["RPO"], CRPO=last["CRPO"], DEFERRED_REV=last["DEFERRED_REV"],
                 ENDING_CASH=last["ENDING_CASH"], HEADCOUNT=last["HEADCOUNT"], NRR=last["NRR"],
                 CUSTOMERS_1M=last["CUSTOMERS_1M"], G2000_CUSTOMERS=last["G2000_CUSTOMERS"],
                 PRODUCT_GROSS_MARGIN=(s["PRODUCT_REV"] - s["PRODUCT_COGS"]) / s["PRODUCT_REV"] if s["PRODUCT_REV"] else 0.0,
                 NONGAAP_OP_MARGIN=s["NONGAAP_OP_INCOME"] / s["TOTAL_REV"] if s["TOTAL_REV"] else 0.0,
                 GAAP_PRODUCT_GROSS_MARGIN=(s["PRODUCT_REV"] - s["GAAP_PRODUCT_COGS"]) / s["PRODUCT_REV"] if s["PRODUCT_REV"] else 0.0,
                 GAAP_OP_MARGIN=s["GAAP_OP_INCOME"] / s["TOTAL_REV"] if s["TOTAL_REV"] else 0.0,
                 SBC_PCT_REV=s["SBC"] / s["TOTAL_REV"] if s["TOTAL_REV"] else 0.0,
                 FCF_MARGIN=s["FREE_CASH_FLOW"] / s["TOTAL_REV"] if s["TOTAL_REV"] else 0.0)
        out.append(s)
    return out


OUTPUT_COLUMNS = ["PERIOD", "FISCAL_YEAR", "FISCAL_QUARTER", "COMPUTE_REV", "STORAGE_REV", "TRANSFER_REV", "AI_REV",
                  "PRODUCT_REV", "SERVICES_REV", "TOTAL_REV", "CREDITS", "STORAGE_TB", "HOSTING_COGS", "AI_COGS",
                  "SUPPORT_COGS", "PRODUCT_COGS", "SERVICES_COGS", "GROSS_PROFIT", "SM_OPEX", "RND_OPEX", "GA_OPEX",
                  "TOTAL_OPEX", "DA", "NONGAAP_OP_INCOME", "SBC_COGS_PRODUCT", "SBC_COGS_SERVICES", "SBC_SM", "SBC_RND",
                  "SBC_GA", "SBC", "AMORT_COGS_PRODUCT", "AMORT_SM", "AMORT_RND", "ACQ_EXPENSE", "RESTRUCTURING",
                  "IMPAIRMENT", "GAAP_PRODUCT_COGS", "GAAP_SERVICES_COGS", "GAAP_SM_OPEX", "GAAP_RND_OPEX",
                  "GAAP_GA_OPEX", "GAAP_OP_INCOME", "INTEREST_INCOME", "INCOME_TAX", "GAAP_NET_INCOME",
                  "NONGAAP_NET_INCOME", "PAYROLL_TAX_EQUITY", "ADJUSTED_FCF", "HEADCOUNT", "BILLINGS",
                  "CAPACITY_BILLINGS", "BOOKINGS", "DEFERRED_REV", "RPO", "CRPO", "COLLECTIONS", "CAPEX",
                  "FREE_CASH_FLOW", "ENDING_CASH", "DELTA_DEFERRED_REV", "NRR", "CUSTOMERS_1M", "G2000_CUSTOMERS",
                  "CAPACITY_CUSTOMERS"]
