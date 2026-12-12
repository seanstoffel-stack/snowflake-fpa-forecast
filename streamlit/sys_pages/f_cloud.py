"""Finance > Cloud spend: AWS / Azure / GCP by top-10 billing category, unit cost, gross-margin impact and commitment burn-down."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Finance", "Cloud spend", show_compare=False)
cs = T.run_query("SELECT * FROM FPA_LAB.FIN.CLOUD_SPEND WHERE period BETWEEN ? AND ?", [f["start"], f["end"]])
if cs.empty: T.empty_state(); st.stop()
cs["COL"] = U.period_col(cs, f)
rev = T.run_query("SELECT period, SUM(amount_usd) rev FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id IN ('4000','4010','4020','4030') AND period BETWEEN ? AND ? GROUP BY 1", [f["start"], f["end"]])
cogs_cloud = cs[cs["ACCOUNT_ID"].astype(str).str.startswith("50")]["AMOUNT_USD"].sum()
r_tot = rev["REV"].sum() if not rev.empty else 0
cmt = T.run_query("SELECT * FROM FPA_LAB.FIN.CLOUD_COMMITMENTS")
T.kpi_tiles([{"label": "Cloud spend (range)", "value": T.fmt_num(cs["AMOUNT_USD"].sum(), "$K")},
             {"label": "In cost of revenue", "value": T.fmt_num(cogs_cloud, "$K"), "delta": "%s of product revenue" % T.fmt_pct(cogs_cloud / r_tot if r_tot else 0)},
             {"label": "GM points from cloud", "value": "%.1f pts" % (100 * cogs_cloud / r_tot if r_tot else 0)},
             {"label": "AWS share", "value": T.fmt_pct(cs.loc[cs["VENDOR"] == "AWS", "AMOUNT_USD"].sum() / cs["AMOUNT_USD"].sum())}])
c1, c2 = st.columns([3, 2])
with c1:
    T.card_title("Spend by vendor and category")
    g = cs.groupby(["COL", "VENDOR"])["AMOUNT_USD"].sum().reset_index()
    T.show_chart(alt.Chart(g).mark_bar().encode(x=alt.X("COL:N", title=None), y=alt.Y("AMOUNT_USD:Q", title="USD", axis=alt.Axis(format="$,.0f")), color=alt.Color("VENDOR:N", title=None)), 260)
with c2:
    T.card_title("Unit cost: compute $ per unit of usage")
    u = cs[cs["CATEGORY"] == "Compute instances"].groupby("COL").agg(a=("AMOUNT_USD", "sum"), q=("USAGE_QTY", "sum")).reset_index()
    u["RATE"] = u["a"] / u["q"]
    T.show_chart(alt.Chart(u).mark_line(point=True).encode(x=alt.X("COL:N", title=None), y=alt.Y("RATE:Q", title="$ per instance-hour")), 260)
T.card_title("Explorer: vendor > category > account (click a row to see the usage lines)")
cs["ACCOUNT"] = cs["ACCOUNT_ID"].astype(str) + " " + cs["DEPT_ID"]
node, col = U.explorer(cs.dropna(subset=["COL"]), ["VENDOR", "CATEGORY", "ACCOUNT"], "COL", "AMOUNT_USD", "cl")
if node:
    m = pd.Series(True, index=cs.index)
    for k, val in node.items():
        if not k.startswith("_"): m &= cs[k] == val
    if col != "Total": m &= cs["COL"] == col
    det = cs[m]
    U.tie_badge(det["AMOUNT_USD"].sum(), node["_cell"])
    st.dataframe(det.drop(columns=["COL"]), hide_index=True, use_container_width=True, height=260)
T.card_title("Commitment burn-down (synthetic; mirrors the multi-year cloud commitments disclosed in the 10-K)")
if not cmt.empty:
    rows = []
    allc = T.run_query("SELECT c.vendor, SUM(c.amount_usd) spent FROM FPA_LAB.FIN.CLOUD_SPEND c JOIN FPA_LAB.FIN.CLOUD_COMMITMENTS m ON m.vendor = c.vendor AND c.period BETWEEN m.start_date AND m.end_date GROUP BY 1")
    cm = cmt.merge(allc, on="VENDOR", how="left").fillna({"SPENT": 0})
    cm["REMAINING_USD"] = (cm["TOTAL_COMMIT_USD"] - cm["SPENT"]).clip(lower=0)
    cm["BURN_PCT"] = cm["SPENT"] / cm["TOTAL_COMMIT_USD"]
    st.dataframe(cm, hide_index=True, use_container_width=True, column_config=U.fmt_df(cm, ["TOTAL_COMMIT_USD", "SPENT", "REMAINING_USD"]) | {"BURN_PCT": st.column_config.ProgressColumn("Burned", format="percent", min_value=0, max_value=1)})
