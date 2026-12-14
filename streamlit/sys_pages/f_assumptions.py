"""Finance > Assumptions: the planning assumptions library (value, owner, source, effective date), grouped the way a planner reads them."""
import re

import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

# Planning groups. The table's CATEGORY is kept; the catch-all "Model" category is split by what each driver feeds.
GROUPS = ["Revenue & customers", "AI services", "Cost of revenue & cloud", "People & headcount", "Stock-based compensation",
          "Operating expenses", "Amortization & one-time items", "Capex & depreciation", "Cash, treasury, tax & FX"]
BY_CATEGORY = {"Customers": 0, "Revenue": 0, "Pricing": 0, "AI": 1, "Cloud": 2, "Cost of revenue": 2, "People": 3,
               "Tax": 8, "Treasury": 8, "FX": 8}
BY_NAME = [(r"^(capacity_discount|commit_coverage|renewal_term|ramp_|steady_rev|optimization|top_customer|bc_mix|services_pct)", 0),
           (r"^(transfer_cogs|services_cogs|rnd_cloud|amort_cogs)", 2),
           (r"^(hc_growth|headcount_change|loaded_cost|merit$|payroll_tax)", 3),
           (r"^sbc_", 4),
           (r"^(marketing_programs|professional_fees|rent_per_head|software_per_head|te_per_head|commission)", 5),
           (r"^(amort_|acq_|impairment|restructuring)", 6),
           (r"^(capex|dep_life|opening_ppe)", 7),
           (r"^(collect_lag|interest_rate|tax_pct)", 8)]
WORDS = {"pct": "%", "usd": "USD", "rnd": "R&D", "sm": "S&M", "ga": "G&A", "ps": "professional services", "proserv": "professional services",
         "hc": "headcount", "te": "T&E", "ppe": "PP&E", "cogs": "COGS", "ai": "AI", "bc": "Business Critical", "acq": "acquisition",
         "amort": "amortization", "dep": "depreciation", "eur": "EUR", "gbp": "GBP", "gpu": "GPU", "tb": "TB", "us": "US", "y1": "year 1",
         "y2": "year 2", "y3": "year 3", "rev": "revenue", "fx": "FX"}


def group_of(cat: str, name: str) -> str:
    if cat in BY_CATEGORY:
        return GROUPS[BY_CATEGORY[cat]]
    for pat, g in BY_NAME:
        if re.search(pat, name):
            return GROUPS[g]
    return GROUPS[0]


def nice_name(name: str) -> str:
    s = " ".join(WORDS.get(w, w) for w in str(name).split("_"))
    return s[:1].upper() + s[1:]


def nice_value(name: str, value, unit: str) -> str:
    if value is None or pd.isna(value):
        return ""
    v = float(value)
    if re.search(r"months|years|logos_|_month$", name):
        return T.fmt_count(v, 0)
    if unit == "rate":
        return T.fmt_pct(v, 1 if abs(v * 100 - round(v * 100)) > 1e-9 else 0)
    if unit == "USD":
        return "$%s" % ("{:,.2f}".format(v) if v < 100 else "{:,.0f}".format(v))
    if re.search(r"cost|fees|per_head|rev|ppe|monthly", name):
        return "$%s" % "{:,.0f}".format(v)
    return T.fmt_count(v, 0 if v == int(v) else 2)


U.filter_bar("Finance", "Assumptions", show_compare=False)
a = T.run_query("SELECT a.assumption_id, a.category, a.name, a.value, a.unit, a.owner, a.source, a.version_id, a.effective_from, a.last_reviewed, "
                "u.display_name AS owner_name FROM FPA_LAB.FIN.ASSUMPTIONS a LEFT JOIN FPA_LAB.ADM.APP_USERS u ON u.user_id = a.owner ORDER BY a.category, a.name")
if a.empty:
    T.empty_state()
else:
    a["GROUP"] = [group_of(c, n) for c, n in zip(a["CATEGORY"], a["NAME"])]
    a["Assumption"] = a["NAME"].map(nice_name)
    a["Value"] = [nice_value(n, v, u) for n, v, u in zip(a["NAME"], a["VALUE"], a["UNIT"])]
    a["Owner"] = a["OWNER_NAME"].fillna(a["OWNER"])
    c1, c2, c3 = st.columns([2, 2, 1])
    groups = [g for g in GROUPS if g in set(a["GROUP"])]
    pick = c1.multiselect("Groups", groups, key="as_grp", placeholder="All groups")
    q = c2.text_input("Search", key="as_q", placeholder="for example merit, churn, SBC")
    open_all = c3.toggle("Expand all", key="as_all", value=False)
    T.kpi_tiles([{"label": "Assumptions", "value": T.fmt_count(len(a))}, {"label": "Groups", "value": T.fmt_count(len(groups))},
                 {"label": "Driver-model inputs", "value": T.fmt_count(int((a["VERSION_ID"] == "FORECAST_BASE").sum())), "delta": "forecast base"},
                 {"label": "Last reviewed", "value": pd.to_datetime(a["LAST_REVIEWED"]).max().strftime("%b %d, %Y")}])
    shown = a[a["GROUP"].isin(pick)] if pick else a
    if q:
        m = shown["Assumption"].str.contains(q, case=False, regex=False) | shown["NAME"].str.contains(q, case=False, regex=False)
        shown = shown[m]
    cols = ["Assumption", "Value", "Owner", "SOURCE", "VERSION_ID", "EFFECTIVE_FROM", "LAST_REVIEWED"]
    cfg = {"SOURCE": "Source", "VERSION_ID": "Version", "EFFECTIVE_FROM": st.column_config.DateColumn("Effective from", format="MMM D, YYYY"),
           "LAST_REVIEWED": st.column_config.DateColumn("Last reviewed", format="MMM D, YYYY"),
           "Assumption": st.column_config.TextColumn("Assumption", width="large")}
    for g in groups:
        rows = shown[shown["GROUP"] == g]
        if rows.empty:
            continue
        with st.expander("%s  ·  %d" % (g, len(rows)), expanded=open_all or bool(q) or len(pick) == 1):
            U.table(rows[cols], hide_index=True, use_container_width=True, column_config=cfg, height=min(38 + 35 * len(rows), 520))
    if shown.empty:
        T.empty_state("No assumptions match.")
    T.note("Assumptions are grouped by what they drive in the plan. Rates show as percents and amounts in dollars. Driver-model inputs (forecast base) feed the "
           "forecast procedure; finance-policy inputs feed the working forecast and the workforce plan. This list is separate from the fixed-asset register.")
