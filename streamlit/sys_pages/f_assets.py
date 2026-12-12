"""Finance > Fixed assets & assumptions: register, depreciation schedule, NBV rollforward, reconciliation to the GL, and the assumptions library."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Finance", "Fixed assets & assumptions", show_compare=False)
t1, t2, t3 = st.tabs(["Fixed assets", "Reconciliation to the GL", "Assumptions library"])
fa = T.run_query("SELECT asset_id, asset_class, description, entity_id, dept_id, cost_center, in_service_date, cost_usd, useful_life_months, status, po_id, disposal_date FROM FPA_LAB.FIN.FIXED_ASSETS ORDER BY asset_id")
sch = T.run_query("SELECT asset_id, period, depreciation_usd, accum_depr_usd, nbv_usd FROM FPA_LAB.FIN.FA_DEPRECIATION_SCHEDULE WHERE period <= ?", [f["end"]])
with t1:
    if fa.empty or sch.empty: T.empty_state()
    else:
        fa = fa[fa["DEPT_ID"].isin(U.dept_ids(f))]
        for k, col in (("cc", "COST_CENTER"), ("entity", "ENTITY_ID")):
            if f[k] != U.ALL: fa = fa[fa[col] == f[k]]
        sch["PERIOD"] = pd.to_datetime(sch["PERIOD"]); fa["IN_SERVICE_DATE"] = pd.to_datetime(fa["IN_SERVICE_DATE"])
        s = sch[sch["ASSET_ID"].isin(fa["ASSET_ID"])]
        s0, s1 = pd.Timestamp(f["start"]), pd.Timestamp(f["end"])
        last = s[s["PERIOD"] == s1].set_index("ASSET_ID")
        fa["ACCUM_DEPR_USD"] = fa["ASSET_ID"].map(last["ACCUM_DEPR_USD"]).fillna(0.0)
        fa["NBV_USD"] = fa["ASSET_ID"].map(last["NBV_USD"]).fillna(0.0)
        dep = s[(s["PERIOD"] >= s0) & (s["PERIOD"] <= s1)]["DEPRECIATION_USD"].sum()
        capex = fa[(fa["IN_SERVICE_DATE"] >= s0) & (fa["IN_SERVICE_DATE"] <= s1)]["COST_USD"].sum()
        live = fa[fa["ASSET_ID"].isin(last.index)]
        T.kpi_tiles([{"label": "Assets in the register at range end", "value": T.fmt_count(len(live))}, {"label": "Gross cost", "value": T.fmt_num(live["COST_USD"].sum(), "$K")},
                     {"label": "Net book value", "value": T.fmt_num(live["NBV_USD"].sum(), "$K")}, {"label": "Depreciation in range", "value": T.fmt_num(dep, "$K")},
                     {"label": "Capex in range", "value": T.fmt_num(capex, "$K")}])
        fa["COL"] = "Cost"
        U.explorer(fa, ["ASSET_CLASS", "DEPT_ID", "COST_CENTER"], "COL", "COST_USD", "fa", unit="$K")
        cx = fa[(fa["IN_SERVICE_DATE"] >= s0) & (fa["IN_SERVICE_DATE"] <= s1)].assign(Q=lambda d: d["IN_SERVICE_DATE"].dt.to_period("Q").astype(str)).groupby(["Q", "ASSET_CLASS"])["COST_USD"].sum().reset_index()
        T.card_title("Capex by quarter placed in service ($K)")
        cx["VALUE"] = cx["COST_USD"] / 1e3
        if not cx.empty: T.show_chart(alt.Chart(cx).mark_bar().encode(x=alt.X("Q:N", title=None), y=alt.Y("VALUE:Q", title="$K", axis=alt.Axis(format="$,.0f")), color=alt.Color("ASSET_CLASS:N", title=None)), 240)
        U.table(fa.drop(columns=["COL"]), hide_index=True, use_container_width=True, height=300, column_config=U.fmt_df(fa, ["COST_USD", "ACCUM_DEPR_USD", "NBV_USD"]))
with t2:
    rc = T.run_query("SELECT period, register_depreciation_usd, register_nbv_usd, gl_posted_usd, unposted_usd FROM FPA_LAB.FIN.V_FA_RECON ORDER BY period")
    if rc.empty: T.empty_state()
    else:
        rc["PERIOD"] = pd.to_datetime(rc["PERIOD"]); rc["FY"] = rc["PERIOD"].map(T.fiscal_year)
        a = rc.groupby("FY").agg(Register_depreciation=("REGISTER_DEPRECIATION_USD", "sum"), Posted_to_GL_6900=("GL_POSTED_USD", "sum"), Unposted=("UNPOSTED_USD", "sum"), Closing_NBV=("REGISTER_NBV_USD", "last")).reset_index()
        for c in a.columns[1:]: a[c] = (a[c] / 1e3).round(0)
        a = a.rename(columns={"Register_depreciation": "Register depreciation ($K)", "Posted_to_GL_6900": "Posted to GL 6900 ($K)", "Unposted": "Difference: not posted ($K)", "Closing_NBV": "Closing NBV, register ($K)"})
        T.card_title("Asset register vs general ledger, by fiscal year")
        U.table(a, hide_index=True, use_container_width=True, column_config={c: st.column_config.NumberColumn(c, format="localized") for c in a.columns[1:]})
        fyc = rc[rc["PERIOD"].dt.month == 1].set_index("FY")["REGISTER_NBV_USD"]
        adds = fa.assign(FY=pd.to_datetime(fa["IN_SERVICE_DATE"]).map(T.fiscal_year)).groupby("FY")["COST_USD"].sum() if not fa.empty else pd.Series(dtype=float)
        dep = rc.groupby("FY")["REGISTER_DEPRECIATION_USD"].sum()
        rf = pd.DataFrame({"Opening NBV": fyc.shift(1), "Additions": adds.reindex(fyc.index).fillna(0), "Depreciation": -dep.reindex(fyc.index), "Closing NBV": fyc}).dropna().reset_index()
        rf["Other (disposals, rounding)"] = rf["Closing NBV"] - rf["Opening NBV"] - rf["Additions"] - rf["Depreciation"]
        T.card_title("Net book value rollforward ($K)")
        for c in rf.columns[1:]: rf[c] = (rf[c] / 1e3).round(0)
        U.table(rf, hide_index=True, use_container_width=True, column_config={c: st.column_config.NumberColumn(c, format="localized") for c in rf.columns[1:]})
        T.note("Mapping: depreciation maps to GL account 6900 Depreciation and amortization (memo) and accumulated depreciation to 1510. The synthetic GL extract is an operating-cost ledger "
               "that does not carry 6900, so nothing is posted and the whole register charge shows as a reconciling difference. The register is internally consistent (cost = accumulated depreciation + NBV on every row; verify checks).")
with t3:
    a = T.run_query("SELECT a.assumption_id, a.category, a.name, a.value, a.unit, a.owner, a.source, a.version_id, a.effective_from, a.last_reviewed, u.display_name AS owner_name FROM FPA_LAB.FIN.ASSUMPTIONS a LEFT JOIN FPA_LAB.ADM.APP_USERS u ON u.user_id = a.owner ORDER BY category, name")
    cat = st.multiselect("Category", sorted(a["CATEGORY"].unique()) if not a.empty else [], key="as_cat")
    U.table(a[a["CATEGORY"].isin(cat)] if cat else a, hide_index=True, use_container_width=True, height=480)
