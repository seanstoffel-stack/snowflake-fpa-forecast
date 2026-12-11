"""FP&A Copilot - Streamlit in Snowflake app for the FPA_LAB demo (synthetic data).

Snowflake Jr. (Demo) is a consumption-priced cloud data platform: customers prepay capacity
or pay on demand, and product revenue is recognized as credits, storage and transfer are consumed.

Tabs:
  1. Scenario controls   - optimization, price per credit, edition mix, hosting cost, AI ramp, top-customer downsell
  2. P&L / cash forecast - 36-month forecast from PLAN.FORECAST_SCENARIO (revenue, margins, RPO, FCF)
  3. P&L: GAAP vs non-GAAP - filter by basis, period grain, version, P&L line, % of revenue
  4. Bridge              - GAAP to non-GAAP waterfall by adjustment type (Snowflake's release categories)
  5. ML forecast vs plan - SNOWFLAKE.ML.FORECAST band vs the driver plan, hosting-spend anomalies
  6. Ask the agent       - Cortex Agent (Analyst + Search + scenario procedure)

Security:
  * Runs inside Snowflake with the app owner's role (FPA_APP: read-only). No credentials in code.
  * Every query uses bind parameters; user input is never formatted into SQL.
  * Model output is rendered as plain text: no unsafe_allow_html, and "$" is escaped for st.markdown.
  * The app never writes data.
"""
import json

import altair as alt
from typing import Optional, Sequence

import pandas as pd
import streamlit as st
from snowflake.snowpark.context import get_active_session

AGENT = "FPA_LAB.AI.FPA_AGENT"
PLAN = {"optimization_pct": 0.0, "price_change": 0.0, "bc_mix_shift": 0.0, "hosting_cost_change": 0.0,
        "ai_ramp": 1.0, "top_customer_downsell": 0.0}

st.set_page_config(page_title="FP&A Copilot", layout="wide")


def _open_session():
    """Warehouse runtime: the active Snowpark session. Container runtime: the app's Snowflake connection."""
    try:
        return get_active_session()
    except Exception:
        return st.connection("snowflake").session()


session = _open_session()


def md_safe(text: str) -> str:
    """Escape characters Streamlit markdown would interpret (dollar signs become LaTeX)."""
    return str(text).replace("\\", "\\\\").replace("$", "\\$")


@st.cache_data(ttl=300)
def query(sql: str, params: Optional[Sequence] = None) -> pd.DataFrame:
    return session.sql(sql, params=list(params) if params else None).to_pandas()


@st.cache_data(ttl=300)
def scenario(opt: float, price: float, bc_mix: float, hosting: float, ai_ramp: float, downsell: float) -> pd.DataFrame:
    return session.sql(
        "CALL FPA_LAB.PLAN.FORECAST_SCENARIO(?, ?, ?, ?, ?, ?)",
        params=[float(opt), float(price), float(bc_mix), float(hosting), float(ai_ramp), float(downsell)],
    ).to_pandas()


def annual(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("FISCAL_YEAR").agg(
        product_revenue=("PRODUCT_REV", "sum"), ai_revenue=("AI_REV", "sum"), revenue=("TOTAL_REV", "sum"),
        product_cogs=("PRODUCT_COGS", "sum"), nongaap_op_income=("NONGAAP_OP_INCOME", "sum"),
        free_cash_flow=("FREE_CASH_FLOW", "sum"), rpo=("RPO", "last"), crpo=("CRPO", "last"),
        gaap_op_income=("GAAP_OP_INCOME", "sum"), gaap_product_cogs=("GAAP_PRODUCT_COGS", "sum"), nrr=("NRR", "max"), customers_1m=("CUSTOMERS_1M", "max"), ending_cash=("ENDING_CASH", "last"),
        headcount=("HEADCOUNT", "last"))
    g["product_gm_pct"] = (100 * (g["product_revenue"] - g["product_cogs"]) / g["product_revenue"]).round(1)
    g["nongaap_op_margin_pct"] = (100 * g["nongaap_op_income"] / g["revenue"]).round(1)
    g["gaap_product_gm_pct"] = (100 * (g["product_revenue"] - g["gaap_product_cogs"]) / g["product_revenue"]).round(1)
    g["gaap_op_margin_pct"] = (100 * g["gaap_op_income"] / g["revenue"]).round(1)
    g["nrr_pct"] = (100 * g["nrr"]).round(1)
    return g.drop(columns=["nrr", "gaap_product_cogs"]).round(1)


st.title("FP&A Copilot - Snowflake Jr. (Demo)")
st.caption("Synthetic data for a demo, modeled on a public consumption business model. "
           "Driver-based plan + Snowflake ML + Cortex AI, all inside Snowflake.")

tab_ctl, tab_pnl, tab_gaap, tab_bridge, tab_ml, tab_chat = st.tabs(
    ["Scenario controls", "P&L / cash forecast", "P&L: GAAP vs non-GAAP", "Bridge", "ML forecast vs plan", "Ask the agent"])

with tab_ctl:
    c1, c2 = st.columns(2)
    opt = c1.slider("Consumption optimization / slowdown (cut to compute)", -0.20, 0.40, PLAN["optimization_pct"], 0.01, format="%.2f")
    price = c1.slider("Price per credit change at renewal", -0.20, 0.20, PLAN["price_change"], 0.01, format="%.2f")
    bc_mix = c1.slider("Enterprise consumption moving to Business Critical", 0.0, 1.0, PLAN["bc_mix_shift"], 0.05, format="%.2f")
    hosting = c2.slider("Hyperscaler hosting cost change", -0.30, 0.30, PLAN["hosting_cost_change"], 0.01, format="%.2f")
    ai_ramp = c2.slider("AI services usage ramp (1 = plan)", 0.0, 3.0, PLAN["ai_ramp"], 0.25, format="%.2f")
    downsell = c2.slider("Largest customer downsell from month 7 (1 = churn)", 0.0, 1.0, PLAN["top_customer_downsell"], 0.05, format="%.2f")
    inputs = (opt, price, bc_mix, hosting, ai_ramp, downsell)
    base = annual(scenario(*PLAN.values()))
    scen = annual(scenario(*inputs))
    fy = 2028
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("FY2028 product revenue", f"{scen.loc[fy, 'product_revenue']:,.0f}", f"{scen.loc[fy, 'product_revenue'] - base.loc[fy, 'product_revenue']:,.0f}")
    m2.metric("FY2028 NRR %", f"{scen.loc[fy, 'nrr_pct']:.1f}", f"{scen.loc[fy, 'nrr_pct'] - base.loc[fy, 'nrr_pct']:.1f}")
    m3.metric("FY2028 product GM %", f"{scen.loc[fy, 'product_gm_pct']:.1f}", f"{scen.loc[fy, 'product_gm_pct'] - base.loc[fy, 'product_gm_pct']:.1f}")
    m4.metric("FY2028 non-GAAP op margin %", f"{scen.loc[fy, 'nongaap_op_margin_pct']:.1f}", f"{scen.loc[fy, 'nongaap_op_margin_pct'] - base.loc[fy, 'nongaap_op_margin_pct']:.1f}")
    m5, m6, m7, m8 = st.columns(4)
    m5.metric("FY2028 RPO", f"{scen.loc[fy, 'rpo']:,.0f}", f"{scen.loc[fy, 'rpo'] - base.loc[fy, 'rpo']:,.0f}")
    m6.metric("FY2028 cRPO", f"{scen.loc[fy, 'crpo']:,.0f}", f"{scen.loc[fy, 'crpo'] - base.loc[fy, 'crpo']:,.0f}")
    m7.metric("FY2028 FCF", f"{scen.loc[fy, 'free_cash_flow']:,.0f}", f"{scen.loc[fy, 'free_cash_flow'] - base.loc[fy, 'free_cash_flow']:,.0f}")
    m8.metric("Customers > 1M (FY2028)", f"{scen.loc[fy, 'customers_1m']:.1f}", f"{scen.loc[fy, 'customers_1m'] - base.loc[fy, 'customers_1m']:.1f}")
    st.subheader("Scenario vs plan by year")
    st.dataframe((scen - base).add_suffix("_vs_plan").join(scen), use_container_width=True)

with tab_pnl:
    df = scenario(*inputs)
    st.subheader("Annual P&L, KPIs and cash")
    st.dataframe(annual(df), use_container_width=True)
    st.subheader("Monthly product revenue, non-GAAP operating income and billings")
    st.line_chart(df.set_index("PERIOD")[["PRODUCT_REV", "NONGAAP_OP_INCOME", "BILLINGS"]])
    st.subheader("Deferred revenue, RPO and cash")
    st.line_chart(df.set_index("PERIOD")[["DEFERRED_REV", "RPO", "CRPO", "ENDING_CASH"]])
    with st.expander("Monthly detail"):
        st.dataframe(df, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------- GAAP / non-GAAP helpers
VERSIONS = {"Actual": "ACTUAL", "Budget (FY2027)": "BUDGET_FY2027", "Forecast (base)": "FORECAST_BASE",
            "Scenario (sliders on the first tab)": "SCENARIO"}
GRAINS = ["Month", "Quarter", "Fiscal year", "TTM"]
LINES = ["Product revenue", "Professional services revenue", "Cost of product revenue", "Cost of professional services",
         "Sales and marketing", "Research and development", "General and administrative", "Interest income", "Income taxes"]
LINE_GROUP = dict(zip(LINES, ["REVENUE", "REVENUE", "COST_OF_REVENUE", "COST_OF_REVENUE", "OPEX", "OPEX", "OPEX", "OTHER", "OTHER"]))
PNL_COLS = {"PRODUCT_REV": "Product revenue", "SERVICES_REV": "Professional services revenue",
            "GAAP_PRODUCT_COGS": "Cost of product revenue", "GAAP_SERVICES_COGS": "Cost of professional services",
            "GAAP_SM_OPEX": "Sales and marketing", "GAAP_RND_OPEX": "Research and development",
            "GAAP_GA_OPEX": "General and administrative", "INTEREST_INCOME": "Interest income", "INCOME_TAX": "Income taxes"}
ADJ_COLS = {"SBC_COGS_PRODUCT": ("SBC_RELATED", "Cost of product revenue"), "SBC_COGS_SERVICES": ("SBC_RELATED", "Cost of professional services"),
            "SBC_SM": ("SBC_RELATED", "Sales and marketing"), "SBC_RND": ("SBC_RELATED", "Research and development"),
            "SBC_GA": ("SBC_RELATED", "General and administrative"),
            "AMORT_COGS_PRODUCT": ("AMORT_INTANGIBLES", "Cost of product revenue"), "AMORT_SM": ("AMORT_INTANGIBLES", "Sales and marketing"),
            "AMORT_RND": ("AMORT_INTANGIBLES", "Research and development"), "ACQ_EXPENSE": ("ACQ_RELATED", "General and administrative"),
            "RESTRUCTURING": ("RESTRUCTURING", "General and administrative"), "IMPAIRMENT": ("OFFICE_IMPAIRMENT", "General and administrative")}
KEYS = ["VERSION", "PERIOD", "FISCAL_YEAR", "FISCAL_QUARTER"]


def frames_from_forecast(df: pd.DataFrame, version: str):
    """Long GAAP / non-GAAP P&L and adjustment frames from FORECAST_SCENARIO output (mirror of sql/09b)."""
    base = df[["PERIOD", "FISCAL_YEAR", "FISCAL_QUARTER"]].assign(VERSION=version)
    adj = pd.concat([base.assign(ADJ_TYPE=t, PNL_LINE=line, AMOUNT_USD=df[c].astype(float))
                     for c, (t, line) in ADJ_COLS.items()], ignore_index=True)
    adj_line = adj.groupby(KEYS + ["PNL_LINE"], as_index=False)["AMOUNT_USD"].sum().rename(columns={"AMOUNT_USD": "ADJ"})
    gaap = pd.concat([base.assign(PNL_LINE=line, AMOUNT_USD=df[c].astype(float)) for c, line in PNL_COLS.items()], ignore_index=True)
    gaap = gaap.merge(adj_line, on=KEYS + ["PNL_LINE"], how="left").fillna({"ADJ": 0.0})
    ng = gaap.assign(AMOUNT_USD=gaap["AMOUNT_USD"] - gaap["ADJ"])
    out = pd.concat([gaap.assign(BASIS="GAAP"), ng.assign(BASIS="NON_GAAP")], ignore_index=True).drop(columns=["ADJ"])
    return out, adj


@st.cache_data(ttl=300)
def stored_frames():
    """ACTUAL and BUDGET rows from the P&L fact and adjustment table built in sql/09b."""
    pnl = query("SELECT version, period, fiscal_year, fiscal_quarter, basis, pnl_line, amount_usd "
                "FROM FPA_LAB.PLAN.FCT_PNL WHERE version IN (?, ?)", ("ACTUAL", "BUDGET_FY2027"))
    adj = query("SELECT version, period, fiscal_year, fiscal_quarter, adj_type, pnl_line, amount_usd "
                "FROM FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT WHERE version IN (?, ?)", ("ACTUAL", "BUDGET_FY2027"))
    return pnl, adj


@st.cache_data(ttl=300)
def adjustment_types() -> pd.DataFrame:
    return query("SELECT adj_type, adj_label FROM FPA_LAB.PLAN.DIM_ADJUSTMENT_TYPE ORDER BY sort_order")


def frames(version: str, scen_df: pd.DataFrame):
    if version == "SCENARIO":
        return frames_from_forecast(scen_df, "SCENARIO")
    if version == "FORECAST_BASE":
        return frames_from_forecast(scenario(*PLAN.values()), "FORECAST_BASE")
    pnl, adj = stored_frames()
    return pnl[pnl["VERSION"] == version].copy(), adj[adj["VERSION"] == version].copy()


def aggregate(df: pd.DataFrame, value: str, keys: list, grain: str) -> pd.DataFrame:
    """Sum `value` by `keys` at the chosen period grain; adds a PERIOD_LABEL column."""
    d = df.copy()
    d["PERIOD"] = pd.to_datetime(d["PERIOD"])
    if grain == "TTM":   # rolling 12-month sum ending at each month (needs 12 months of history)
        months = pd.date_range(d["PERIOD"].min(), d["PERIOD"].max(), freq="MS")
        monthly = d.groupby(keys + ["PERIOD"], as_index=False)[value].sum()
        parts = []
        for k, g in (monthly.groupby(keys) if keys else [((), monthly)]):
            k = k if isinstance(k, tuple) else (k,)
            ser = g.set_index("PERIOD")[value].reindex(months, fill_value=0.0)
            part = ser.rolling(12, min_periods=12).sum().dropna().rename(value).rename_axis("PERIOD").reset_index()
            for name, val in zip(keys, k):
                part[name] = val
            parts.append(part)
        out = pd.concat(parts, ignore_index=True)
        out["PERIOD_LABEL"] = "TTM to " + out["PERIOD"].dt.strftime("%Y-%m")
        return out.drop(columns="PERIOD")
    if grain == "Month":
        d["PERIOD_LABEL"] = d["PERIOD"].dt.strftime("%Y-%m")
    elif grain == "Quarter":
        d["PERIOD_LABEL"] = "FY" + d["FISCAL_YEAR"].astype(int).astype(str) + " Q" + d["FISCAL_QUARTER"].astype(int).astype(str)
    else:
        d["PERIOD_LABEL"] = "FY" + d["FISCAL_YEAR"].astype(int).astype(str)
    return d.groupby(["PERIOD_LABEL"] + keys, as_index=False)[value].sum()


def period_choices(df: pd.DataFrame, value: str, grain: str) -> list:
    return sorted(aggregate(df, value, [], grain)["PERIOD_LABEL"].drop_duplicates().tolist())


def common_filters(prefix: str):
    c1, c2, c3 = st.columns(3)
    vlabel = c1.selectbox("Version", list(VERSIONS), key=prefix + "_ver")
    grain = c2.selectbox("Period grain", GRAINS, index=1, key=prefix + "_grain")
    pct = c3.checkbox("Show as % of revenue", key=prefix + "_pct")
    return VERSIONS[vlabel], grain, pct


def pnl_table(p: pd.DataFrame, label: str) -> pd.DataFrame:
    """Statement layout for one period: rows = lines and subtotals, columns = basis."""
    t = p[p["PERIOD_LABEL"] == label].pivot_table(index="PNL_LINE", columns="BASIS", values="AMOUNT_USD", aggfunc="sum").reindex(LINES).fillna(0.0)
    for b in ("GAAP", "NON_GAAP"):
        if b not in t.columns:
            t[b] = 0.0
    rev = t.loc[["Product revenue", "Professional services revenue"]].sum()
    cor = t.loc[["Cost of product revenue", "Cost of professional services"]].sum()
    opx = t.loc[["Sales and marketing", "Research and development", "General and administrative"]].sum()
    oi = rev - cor - opx
    ni = oi + t.loc["Interest income"] - t.loc["Income taxes"]
    rows = {"Product revenue": t.loc["Product revenue"], "Professional services revenue": t.loc["Professional services revenue"],
            "Total revenue": rev, "Cost of product revenue": t.loc["Cost of product revenue"],
            "Cost of professional services": t.loc["Cost of professional services"], "Gross profit": rev - cor,
            "Sales and marketing": t.loc["Sales and marketing"], "Research and development": t.loc["Research and development"],
            "General and administrative": t.loc["General and administrative"], "Operating income (loss)": oi,
            "Interest income": t.loc["Interest income"], "Income taxes": t.loc["Income taxes"], "Net income (loss)": ni}
    return pd.DataFrame(rows).T[["GAAP", "NON_GAAP"]]


SUBTOTALS = ["Total revenue", "Gross profit", "Operating income (loss)", "Net income (loss)"]

with tab_gaap:
    st.caption("Fiscal year ends Jan 31 (FY2027 = Feb 2026 - Jan 2027). Non-GAAP excludes the adjustment types shown on the Bridge tab.")
    version, grain, pct = common_filters("pl")
    p, _a = frames(version, scen_df=scenario(*inputs))
    choices = period_choices(p, "AMOUNT_USD", grain)
    default_i = max(len(choices) - 1, 0)
    if version == "ACTUAL" and grain == "Quarter" and "FY2027 Q3" in choices:
        default_i = choices.index("FY2027 Q3")
    f1, f2 = st.columns([1, 2])
    label = f1.selectbox("Period", choices, index=default_i, key="pl_period")
    basis = f2.radio("Basis", ["GAAP", "Non-GAAP", "Side by side (with gap)"], horizontal=True, key="pl_basis")
    shown = st.multiselect("P&L lines (subtotals always shown)", LINES, default=LINES, key="pl_lines")
    agg = aggregate(p, "AMOUNT_USD", ["BASIS", "PNL_LINE"], grain)
    t = pnl_table(agg, label)
    rev = t.loc["Total revenue"]
    keep = [r for r in t.index if r in SUBTOTALS or r in shown]
    t = t.loc[keep]
    t["GAP (non-GAAP - GAAP)"] = t["NON_GAAP"] - t["GAAP"]
    show = t.copy()
    if pct:
        for c in ("GAAP", "NON_GAAP"):
            show[c] = 100 * t[c] / rev[c] if rev[c] else 0.0
        show["GAP (non-GAAP - GAAP)"] = show["NON_GAAP"] - show["GAAP"]
    cols = {"GAAP": ["GAAP"], "Non-GAAP": ["NON_GAAP"]}.get(basis, ["GAAP", "NON_GAAP", "GAP (non-GAAP - GAAP)"])
    unit = "% of revenue (gap in points)" if pct else "USD"
    st.subheader(md_safe(f"{label} - {basis} ({unit})"))
    k1, k2, k3, k4 = st.columns(4)
    pgm = lambda c: 100 * (t.loc["Product revenue", c] - t.loc["Cost of product revenue", c]) / t.loc["Product revenue", c] if "Cost of product revenue" in t.index and t.loc["Product revenue", c] else float("nan")
    if "Product revenue" in t.index and "Cost of product revenue" in t.index:
        k1.metric("Product GM % (GAAP)", f"{pgm('GAAP'):.1f}")
        k2.metric("Product GM % (non-GAAP)", f"{pgm('NON_GAAP'):.1f}", f"{pgm('NON_GAAP') - pgm('GAAP'):.1f} pts")
    k3.metric("Operating margin % (GAAP)", f"{100 * t.loc['Operating income (loss)', 'GAAP'] / rev['GAAP']:.1f}")
    k4.metric("Operating margin % (non-GAAP)", f"{100 * t.loc['Operating income (loss)', 'NON_GAAP'] / rev['NON_GAAP']:.1f}",
              f"{100 * (t.loc['Operating income (loss)', 'NON_GAAP'] / rev['NON_GAAP'] - t.loc['Operating income (loss)', 'GAAP'] / rev['GAAP']):.1f} pts")
    st.dataframe(show[cols].round(1 if pct else 0), use_container_width=True)
    detail = show.loc[[r for r in show.index if r not in SUBTOTALS], cols].reset_index().rename(columns={"index": "Line"})
    long = detail.melt(id_vars="Line", var_name="Basis", value_name="Amount")
    st.altair_chart(alt.Chart(long).mark_bar().encode(
        x=alt.X("Line:N", sort=None, title=None), y=alt.Y("Amount:Q", title=unit), color="Basis:N",
        xOffset="Basis:N", tooltip=["Line", "Basis", alt.Tooltip("Amount:Q", format=",.1f")]).properties(height=320),
        use_container_width=True)
    st.subheader("Trend")
    trend = aggregate(p, "AMOUNT_USD", ["BASIS", "PNL_LINE"], grain)
    opi = []
    for lb in sorted(trend["PERIOD_LABEL"].unique()):
        tt = pnl_table(trend, lb)
        for b in ("GAAP", "NON_GAAP"):
            r_ = tt.loc["Total revenue", b]
            opi.append({"Period": lb, "Basis": b, "Operating margin %": 100 * tt.loc["Operating income (loss)", b] / r_ if r_ else None})
    tr = pd.DataFrame(opi)
    st.altair_chart(alt.Chart(tr).mark_line(point=True).encode(
        x=alt.X("Period:N", sort=None), y="Operating margin %:Q", color="Basis:N",
        tooltip=["Period", "Basis", alt.Tooltip("Operating margin %:Q", format=".1f")]).properties(height=280),
        use_container_width=True)

MEASURES = {"Operating income": "OPERATING_INCOME", "Product gross profit": "PRODUCT_GROSS_PROFIT",
            "Net income": "NET_INCOME", "Free cash flow (forecast / scenario only)": "FREE_CASH_FLOW"}

with tab_bridge:
    st.caption("Reconciliation in the format of Snowflake's earnings release: GAAP, each adjustment, then non-GAAP.")
    version, grain, pct = common_filters("br")
    p, a = frames(version, scen_df=scenario(*inputs))
    choices = period_choices(p, "AMOUNT_USD", grain)
    default_i = max(len(choices) - 1, 0)
    if version == "ACTUAL" and grain == "Quarter" and "FY2027 Q3" in choices:
        default_i = choices.index("FY2027 Q3")
    b1, b2, b3 = st.columns(3)
    label = b1.selectbox("Period", choices, index=default_i, key="br_period")
    mlabel = b2.selectbox("Measure", list(MEASURES), key="br_measure")
    direction = b3.radio("Basis / direction", ["GAAP to non-GAAP", "Non-GAAP to GAAP", "Side by side (table)"], key="br_dir")
    types = adjustment_types()
    st.markdown("**Adjustment types**")
    tcols = st.columns(len(types))
    chosen = [r.ADJ_TYPE for (_, r), col in zip(types.iterrows(), tcols)
              if col.checkbox(r.ADJ_LABEL.split(",")[0].split(" related")[0][:42], value=True, key="br_t_" + r.ADJ_TYPE)]
    fn = st.multiselect("P&L line or function the adjustments come from", LINES[:7], default=LINES[:7], key="br_lines")
    measure = MEASURES[mlabel]
    pa = aggregate(p, "AMOUNT_USD", ["BASIS", "PNL_LINE"], grain)
    tt = pnl_table(pa, label)
    revenue = tt.loc["Total revenue", "GAAP"]
    if measure == "FREE_CASH_FLOW":
        base_df = scenario(*inputs) if version == "SCENARIO" else scenario(*PLAN.values())
        if version in ("ACTUAL", "BUDGET_FY2027"):
            st.info("Free cash flow is modeled for forecast and scenario versions only.")
            st.stop()
        fc = base_df.assign(VERSION=version)[KEYS + ["FREE_CASH_FLOW", "PAYROLL_TAX_EQUITY"]]
        f1_ = aggregate(fc, "FREE_CASH_FLOW", [], grain).set_index("PERIOD_LABEL")["FREE_CASH_FLOW"]
        f2_ = aggregate(fc, "PAYROLL_TAX_EQUITY", [], grain).set_index("PERIOD_LABEL")["PAYROLL_TAX_EQUITY"]
        start = float(f1_.get(label, 0.0)); steps = [("Employer payroll tax on employee stock transactions", float(f2_.get(label, 0.0)))]
        start_label, end_label = "Free cash flow", "Adjusted free cash flow"
    else:
        aa = a[a["ADJ_TYPE"].isin(chosen) & a["PNL_LINE"].isin(fn)].copy()
        if measure == "PRODUCT_GROSS_PROFIT":
            aa = aa[aa["PNL_LINE"] == "Cost of product revenue"]
        agg_a = aggregate(aa, "AMOUNT_USD", ["ADJ_TYPE"], grain) if len(aa) else pd.DataFrame(columns=["PERIOD_LABEL", "ADJ_TYPE", "AMOUNT_USD"])
        agg_a = agg_a[agg_a["PERIOD_LABEL"] == label].set_index("ADJ_TYPE")["AMOUNT_USD"]
        gaap = tt["GAAP"]
        start = {"OPERATING_INCOME": gaap["Operating income (loss)"], "NET_INCOME": gaap["Net income (loss)"],
                 "PRODUCT_GROSS_PROFIT": gaap["Product revenue"] - gaap["Cost of product revenue"]}[measure]
        steps = [(r.ADJ_LABEL, float(agg_a.get(r.ADJ_TYPE, 0.0))) for _, r in types.iterrows() if r.ADJ_TYPE in chosen]
        nm = mlabel.lower()
        start_label, end_label = f"GAAP {nm}", (f"Non-GAAP {nm}" if len(chosen) == len(types) and len(fn) == 7 else f"GAAP {nm} + selected adjustments")
    total = start + sum(v for _, v in steps)
    scale = (100.0 / revenue) if (pct and revenue) else 1.0
    if direction == "Non-GAAP to GAAP":
        seq = [("Non-GAAP " + mlabel.lower() if measure != "FREE_CASH_FLOW" else end_label, total)] + [(l, -v) for l, v in steps] + [(start_label, start)]
    else:
        seq = [(start_label, start)] + steps + [(end_label, total)]
    wf, run_ = [], 0.0
    for i, (lab, v) in enumerate(seq):
        v = v * scale
        if i == 0 or i == len(seq) - 1:
            lo, hi = 0.0, v
            run_ = v if i == 0 else run_
            kind = "Total"
        else:
            lo, hi = run_, run_ + v
            run_ += v
            kind = "Increase" if v >= 0 else "Decrease"
        wf.append({"Step": lab, "Order": i, "Start": lo, "End": hi, "Amount": v, "Kind": kind})
    wfd = pd.DataFrame(wf)
    unit = "% of revenue" if pct else "USD"
    st.subheader(md_safe(f"{label}: {mlabel} bridge ({unit})"))
    if direction.startswith("Side"):
        st.dataframe(pd.DataFrame({"Step": [s for s, _ in seq], unit: [round(v * scale, 2 if pct else 0) for _, v in seq]}),
                     use_container_width=True, hide_index=True)
    else:
        color = alt.Color("Kind:N", scale=alt.Scale(domain=["Total", "Increase", "Decrease"], range=["#1f77b4", "#2ca02c", "#d62728"]))
        base_chart = alt.Chart(wfd).encode(x=alt.X("Step:N", sort=alt.EncodingSortField("Order"), title=None,
                                                    axis=alt.Axis(labelAngle=-30, labelLimit=180)))
        bars = base_chart.mark_bar().encode(y=alt.Y("Start:Q", title=unit), y2="End:Q", color=color,
                                            tooltip=["Step", alt.Tooltip("Amount:Q", format=",.2f"), "Kind"])
        labels = base_chart.mark_text(dy=-6).encode(y="End:Q", text=alt.Text("Amount:Q", format=",.1f" if pct else ",.0f"))
        st.altair_chart((bars + labels).properties(height=380), use_container_width=True)
        st.dataframe(pd.DataFrame({"Step": wfd["Step"], unit: wfd["Amount"].round(2 if pct else 0)}), use_container_width=True, hide_index=True)
    if measure != "FREE_CASH_FLOW":
        ng = tt["NON_GAAP"]
        chk = {"OPERATING_INCOME": ng["Operating income (loss)"], "NET_INCOME": ng["Net income (loss)"],
               "PRODUCT_GROSS_PROFIT": ng["Product revenue"] - ng["Cost of product revenue"]}[measure]
        st.caption(md_safe(f"Check: non-GAAP {mlabel.lower()} from the P&L fact = {chk:,.0f}; "
                           f"bridge with the selected adjustments ends at {total:,.0f}."))


with tab_ml:
    ml = query("SELECT period, plan_product_rev, ml_forecast, ml_lower_90, ml_upper_90, check_flag "
               "FROM FPA_LAB.ML.V_ML_VS_PLAN ORDER BY period")
    st.subheader("FY2028 product revenue: driver plan vs ML forecast (90% band)")
    if ml.empty:
        st.warning("Run sql/08_ml_forecast_anomaly.sql first.")
    else:
        st.line_chart(ml.set_index("PERIOD")[["PLAN_PRODUCT_REV", "ML_FORECAST", "ML_LOWER_90", "ML_UPPER_90"]])
        st.dataframe(ml, use_container_width=True, hide_index=True)
    st.subheader("Hyperscaler hosting-spend anomalies flagged in FY2027")
    an = query("SELECT cloud, spend_date, amount_usd, upper_bound, distance FROM FPA_LAB.ML.HOSTING_ANOMALIES "
               "WHERE is_anomaly AND amount_usd > upper_bound ORDER BY distance DESC LIMIT ?", (10,))
    st.dataframe(an, use_container_width=True, hide_index=True)


def ask_agent(question: str, history: list) -> tuple:
    messages = [{"role": m["role"], "content": [{"type": "text", "text": m["content"]}]} for m in history]
    messages.append({"role": "user", "content": [{"type": "text", "text": question}]})
    raw = session.sql("SELECT SNOWFLAKE.CORTEX.DATA_AGENT_RUN(?, ?) AS r",
                      params=[AGENT, json.dumps({"messages": messages})]).collect()[0]["R"]
    resp = json.loads(raw)
    texts, sql_used = [], []
    for part in resp.get("content", []):
        if part.get("type") == "text":
            texts.append(part.get("text", ""))
        if part.get("type") == "tool_result":
            for c in part.get("tool_result", {}).get("content", []):
                j = c.get("json") or {}
                if isinstance(j, dict) and j.get("sql"):
                    sql_used.append(j["sql"])
    return ("\n\n".join(t for t in texts if t) or "(no text returned)"), (sql_used[-1] if sql_used else None)


with tab_chat:
    st.caption("Answers come from governed data and documents. The agent cannot change anything.")
    if "chat" not in st.session_state:
        st.session_state.chat = []
    for m in st.session_state.chat:
        with st.chat_message(m["role"]):
            st.markdown(md_safe(m["content"]))
            if m.get("sql"):
                st.code(m["sql"], language="sql")
    q = st.chat_input("e.g. If customers optimize 15% of compute, what happens to FY2028 product revenue and NRR?")
    if q:
        q = q[:2000]
        with st.chat_message("user"):
            st.markdown(md_safe(q))
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    hist = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat[-6:]]
                    a, sql_used = ask_agent(q, hist)
                except Exception:  # do not echo internal error text to a guest
                    a, sql_used = "The agent could not answer that. Try rephrasing.", None
            st.markdown(md_safe(a))
            if sql_used:
                st.code(sql_used, language="sql")
        st.session_state.chat += [{"role": "user", "content": q}, {"role": "assistant", "content": a, "sql": sql_used}]
    if st.button("Clear chat"):
        st.session_state.chat = []
        st.rerun()
