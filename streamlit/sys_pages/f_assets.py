"""Finance > Fixed assets & assumptions: asset register, straight-line depreciation, capex, and the assumptions library with owners."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Finance", "Fixed assets & assumptions", show_compare=False)
fa = T.run_query("SELECT * FROM FPA_LAB.FIN.FIXED_ASSETS ORDER BY asset_id")
t1, t2 = st.tabs(["Fixed assets", "Assumptions library"])
with t1:
    if fa.empty: T.empty_state()
    else:
        fa = fa[fa["DEPT_ID"].isin(U.dept_ids(f))]
        end = pd.Timestamp(f["end"])
        isd = pd.to_datetime(fa["IN_SERVICE_DATE"])
        months = ((end.year - isd.dt.year) * 12 + end.month - isd.dt.month + 1).clip(lower=0)
        fa["MONTHLY_DEPR_USD"] = fa["COST_USD"] / fa["USEFUL_LIFE_MONTHS"]
        fa["ACCUM_DEPR_USD"] = (fa["MONTHLY_DEPR_USD"] * months.clip(upper=fa["USEFUL_LIFE_MONTHS"])).round(2)
        fa["NBV_USD"] = fa["COST_USD"] - fa["ACCUM_DEPR_USD"]
        live = fa[fa["STATUS"] == "IN_SERVICE"]
        capex = fa[(isd >= pd.Timestamp(f["start"])) & (isd <= end)]["COST_USD"].sum()
        T.kpi_tiles([{"label": "Assets in service", "value": T.fmt_count(len(live))}, {"label": "Gross cost", "value": T.fmt_num(live["COST_USD"].sum(), "$K")},
                     {"label": "Net book value", "value": T.fmt_num(live["NBV_USD"].sum(), "$K")}, {"label": "Capex in range", "value": T.fmt_num(capex, "$K")}])
        fa["COL"] = "Cost"
        U.explorer(fa, ["ASSET_CLASS", "DEPT_ID", "COST_CENTER"], "COL", "COST_USD", "fa", unit="$K")
        cx = fa.assign(Q=isd.dt.to_period("Q").astype(str)).groupby(["Q", "ASSET_CLASS"])["COST_USD"].sum().reset_index()
        T.card_title("Capex by quarter placed in service")
        T.show_chart(alt.Chart(cx).mark_bar().encode(x=alt.X("Q:N", title=None), y=alt.Y("COST_USD:Q", title="USD", axis=alt.Axis(format="$,.0f")), color=alt.Color("ASSET_CLASS:N", title=None)), 240)
        st.dataframe(fa.drop(columns=["COL"]), hide_index=True, use_container_width=True, height=300, column_config=U.fmt_df(fa, ["COST_USD", "MONTHLY_DEPR_USD", "ACCUM_DEPR_USD", "NBV_USD"]))
        T.note("Depreciation is a memo subledger: the synthetic GL has no depreciation account, so it is not posted to the P&L.")
with t2:
    a = T.run_query("SELECT a.*, u.display_name AS owner_name FROM FPA_LAB.FIN.ASSUMPTIONS a LEFT JOIN FPA_LAB.ADM.APP_USERS u ON u.user_id = a.owner ORDER BY category, name")
    cat = st.multiselect("Category", sorted(a["CATEGORY"].unique()) if not a.empty else [], key="as_cat")
    st.dataframe(a[a["CATEGORY"].isin(cat)] if cat else a, hide_index=True, use_container_width=True, height=480)
