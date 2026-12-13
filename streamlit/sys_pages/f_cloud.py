"""Finance > Cloud spend: AWS / Azure / GCP by top-10 billing category, unit-cost trend, gross-margin impact and commitment burn-down."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Finance", "Cloud spend", show_compare=False)
hist = T.run_query("SELECT period, vendor, category, account_id, dept_id, usage_qty, usage_unit, unit_rate_usd, pricing, amount_usd FROM FPA_LAB.FIN.CLOUD_SPEND WHERE period <= ?", [f["end"]])
if hist.empty: T.empty_state(); st.stop()
hist["PERIOD"] = pd.to_datetime(hist["PERIOD"])
cs = hist[(hist["PERIOD"] >= pd.Timestamp(f["start"])) & (hist["PERIOD"] <= pd.Timestamp(f["end"]))].copy()
ids = U.dept_ids(f)
cs = cs[cs["DEPT_ID"].isin(ids)]
cs["COL"] = U.period_col(cs, f)
rev = T.run_query("SELECT SUM(amount_usd) AS rev FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id IN ('4000','4010','4020','4030') AND period BETWEEN ? AND ?", [f["start"], f["end"]])
r_tot = float(rev["REV"].iloc[0]) if not rev.empty and pd.notna(rev["REV"].iloc[0]) else 0.0
cogs_cloud = cs[cs["ACCOUNT_ID"].astype(str).str.startswith("50")]["AMOUNT_USD"].sum()
tot = cs["AMOUNT_USD"].sum()
T.kpi_tiles([{"label": "Cloud spend (range)", "value": T.fmt_num(tot, "$K")},
             {"label": "In cost of revenue", "value": T.fmt_num(cogs_cloud, "$K"), "delta": "%s of product revenue" % T.fmt_pct(cogs_cloud / r_tot if r_tot else 0)},
             {"label": "Gross-margin impact", "value": "%.1f pts" % (100 * cogs_cloud / r_tot if r_tot else 0), "delta": "cloud cost / product revenue"},
             {"label": "AWS share", "value": T.fmt_pct(cs.loc[cs["VENDOR"] == "AWS", "AMOUNT_USD"].sum() / tot if tot else 0)}])
vendors = sorted(cs["VENDOR"].dropna().unique())
vc = st.columns([1, 2])
vend = vc[0].selectbox("Vendor", ["All vendors (consolidated)"] + vendors, key="cl_vendor")
view = vc[1].radio("View by", ["Total", "Vendor", "Cost category"], horizontal=True, key="cl_view",
                   help="Total is one consolidated bar per period. Vendor and Cost category break the same spend down.")
if vend != "All vendors (consolidated)":
    cs = cs[cs["VENDOR"] == vend]
split = view == "Vendor"
bycol = {"Total": None, "Vendor": "VENDOR", "Cost category": "CATEGORY"}[view]
c1, c2 = st.columns([3, 2])
with c1:
    T.card_title("Cloud spend%s%s" % ("" if vend == "All vendors (consolidated)" else ", " + vend, "" if not bycol else " by " + view.lower()))
    keys = ["COL"] + ([bycol] if bycol else [])
    g = cs.dropna(subset=["COL"]).groupby(keys)["AMOUNT_USD"].sum().reset_index()
    g["VALUE"] = g["AMOUNT_USD"] / 1e3
    enc = dict(x=alt.X("COL:N", title=None, sort=None), y=alt.Y("VALUE:Q", title="$K", axis=alt.Axis(format="$,.0f")),
               tooltip=keys + [alt.Tooltip("VALUE:Q", format=",.0f", title="$K")])
    if bycol: enc["color"] = alt.Color("%s:N" % bycol, title=None, scale=alt.Scale(range=T.PALETTE + ["#B5C0C9", "#3E6E8E", "#E7C36A", "#9CC5A1"]),
                                       legend=alt.Legend(orient="right") if bycol == "CATEGORY" else alt.Legend(orient="top"))
    T.show_chart(alt.Chart(g).mark_bar(**({} if bycol else {"color": T.PALETTE[0]})).encode(**enc), 300 if view == "Cost category" else 260)
with c2:
    T.card_title("Unit cost: compute, $K per 1,000 instance-hours (monthly, trailing history)")
    uh = hist if vend == "All vendors (consolidated)" else hist[hist["VENDOR"] == vend]
    ukeys = ["PERIOD", "VENDOR"] if split else ["PERIOD"]
    u = uh[uh["CATEGORY"] == "Compute instances"].groupby(ukeys).agg(a=("AMOUNT_USD", "sum"), q=("USAGE_QTY", "sum")).reset_index()
    if not split: u["VENDOR"] = "All vendors" if vend == "All vendors (consolidated)" else vend
    u["RATE"] = u["a"] / u["q"]
    lo, hi = float(u["RATE"].min()), float(u["RATE"].max())
    T.show_chart(alt.Chart(u).mark_line(strokeWidth=2).encode(x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")),
                                                              y=alt.Y("RATE:Q", title="$K per 1,000 instance-hours", scale=alt.Scale(domain=[round(lo * .95, 2), round(hi * 1.03, 2)], zero=False), axis=alt.Axis(format="$.2f")),
                                                              color=alt.Color("VENDOR:N", title=None), tooltip=["VENDOR", alt.Tooltip("PERIOD:T", format="%Y-%m-%d"), alt.Tooltip("RATE:Q", format="$.3f")]), 260)
cs["ACCOUNT"] = cs["ACCOUNT_ID"].astype(str) + " " + cs["DEPT_ID"]
if view == "Vendor" and vend == "All vendors (consolidated)":
    lv_, ttl = ["VENDOR", "CATEGORY", "ACCOUNT"], "Spend by vendor"
else:
    lv_ = ["CATEGORY", "VENDOR", "ACCOUNT"] if vend == "All vendors (consolidated)" else ["CATEGORY", "ACCOUNT"]
    ttl = "Spend by cost category"
T.card_title("%s%s (select a row to see the usage lines)" % (ttl, "" if vend == "All vendors (consolidated)" else ", " + vend))
node, col = U.explorer(cs.dropna(subset=["COL"]), lv_, "COL", "AMOUNT_USD", "cl_" + lv_[0].lower(), depth_default=0)
if node:
    m = pd.Series(True, index=cs.index)
    for k, val in node.items():
        if not k.startswith("_"): m &= cs[k] == val
    if col != "Total": m &= cs["COL"] == col
    det = cs[m]
    U.tie_badge(det["AMOUNT_USD"].sum(), node["_cell"])
    U.table(det.drop(columns=["COL", "ACCOUNT"]), hide_index=True, use_container_width=True, height=260)
T.card_title("Commitment burn-down (synthetic; modeled on the multi-year cloud commitments in the 10-K)")
cm = T.run_query("SELECT commitment_id, vendor, start_date, end_date, total_commit_usd, consumed_usd, remaining_usd, pct_burned FROM FPA_LAB.FIN.V_COMMITMENT_BURN ORDER BY start_date")
if not cm.empty:
    asof = pd.to_datetime(hist["PERIOD"]).max()
    for c in ("START_DATE", "END_DATE"): cm[c] = pd.to_datetime(cm[c])
    cm["TERM_ELAPSED"] = ((asof - cm["START_DATE"]).dt.days / (cm["END_DATE"] - cm["START_DATE"]).dt.days).clip(0, 1)
    tbl = pd.DataFrame({"Commitment": cm["COMMITMENT_ID"], "Vendor": cm["VENDOR"], "Start": cm["START_DATE"].dt.strftime("%Y-%m-%d"), "End": cm["END_DATE"].dt.strftime("%Y-%m-%d"),
                        "Total": cm["TOTAL_COMMIT_USD"].map(T.fmt_num), "Consumed to date": cm["CONSUMED_USD"].map(T.fmt_num), "Remaining": cm["REMAINING_USD"].map(T.fmt_num),
                        "% burned": cm["PCT_BURNED"], "% of term elapsed": cm["TERM_ELAPSED"]})
    st.dataframe(tbl, hide_index=True, use_container_width=True, column_config={
        "% burned": st.column_config.ProgressColumn("% burned", format="percent", min_value=0, max_value=1),
        "% of term elapsed": st.column_config.ProgressColumn("% of term elapsed", format="percent", min_value=0, max_value=1)})
    full = T.run_query("SELECT period, vendor, SUM(amount_usd) amt FROM FPA_LAB.FIN.CLOUD_SPEND GROUP BY 1, 2 ORDER BY 1")
    full["PERIOD"] = pd.to_datetime(full["PERIOD"]); rows = []
    for _, r in cm.iterrows():
        sp = full[(full["VENDOR"] == r["VENDOR"]) & (full["PERIOD"] >= r["START_DATE"]) & (full["PERIOD"] <= r["END_DATE"])].sort_values("PERIOD")
        rem = r["TOTAL_COMMIT_USD"] - sp["AMT"].cumsum()
        for p, v in zip(sp["PERIOD"], rem): rows.append((p, r["VENDOR"], "Remaining commitment", v / 1e3))
        span = (r["END_DATE"] - r["START_DATE"]).days
        for p in pd.date_range(r["START_DATE"], min(r["END_DATE"], asof + pd.DateOffset(years=1)), freq="MS"):
            rows.append((p, r["VENDOR"], "Straight-line pace", r["TOTAL_COMMIT_USD"] * (1 - (p - r["START_DATE"]).days / span) / 1e3))
    b = pd.DataFrame(rows, columns=["PERIOD", "VENDOR", "SERIES", "VALUE"])
    T.show_chart(alt.Chart(b).mark_line(strokeWidth=2).encode(x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")), y=alt.Y("VALUE:Q", title="$K remaining", axis=alt.Axis(format="$,.0f")),
                                                              color=alt.Color("VENDOR:N", title=None), strokeDash=alt.StrokeDash("SERIES:N", title=None, scale=alt.Scale(domain=["Remaining commitment", "Straight-line pace"], range=[[1, 0], [4, 3]])),
                                                              tooltip=["VENDOR", "SERIES", alt.Tooltip("PERIOD:T", format="%Y-%m-%d"), alt.Tooltip("VALUE:Q", format=",.0f")]), 280)
    T.note("Remaining below the straight-line pace means spend is running ahead of the commitment schedule; above it, a shortfall payment is possible at the end of the term.")
