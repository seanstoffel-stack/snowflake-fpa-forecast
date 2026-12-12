"""Finance > Headcount detail: department / level / location / cost center, hires vs plan, open reqs, fully loaded cost, span of control, ramp."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Finance", "Headcount detail", show_compare=False)
e = T.run_query("SELECT e.employee_id, e.job_title, e.dept_id, e.region, e.hire_date, e.base_salary_usd, e.bonus_target_pct, a.manager_id, a.cost_center, a.entity_id, a.vp_owner, a.ramp_months, a.annual_quota_usd "
                "FROM FPA_LAB.CORE.EMPLOYEES e JOIN FPA_LAB.FIN.EMPLOYEE_ATTRIBUTES a ON a.employee_id = e.employee_id")
reqs = T.run_query("SELECT item_key, item_name, dept_id, MIN(period) start_period, MAX(rate) monthly_loaded_cost FROM FPA_LAB.FIN.PLAN_LINE_ITEMS WHERE version_id = 'FCST_Q4_FY2027_WIP' AND item_type = 'POSITION' AND item_key LIKE 'TBH%' GROUP BY 1, 2, 3")
if e.empty: T.empty_state("Employee data not loaded."); st.stop()
e = e[e["DEPT_ID"].isin(U.dept_ids(f))]
for k, col in (("region", "REGION"), ("entity", "ENTITY_ID"), ("cc", "COST_CENTER")):
    if f[k] != U.ALL: e = e[e[col] == f[k]]
e["LEVEL"] = e["JOB_TITLE"].map(lambda t: "Director+" if any(w in t for w in ("Director", "VP", "Chief", "Head")) else "Manager" if "Manager" in t else "Individual contributor")
e["LOADED_COST_USD"] = e["BASE_SALARY_USD"] * (1 + e["BONUS_TARGET_PCT"]) * 1.22
span = e.groupby("MANAGER_ID").size()
hires = (pd.to_datetime(e["HIRE_DATE"]) >= "2026-02-01").sum()
T.kpi_tiles([{"label": "Headcount", "value": T.fmt_count(len(e))}, {"label": "FY27 hires", "value": T.fmt_count(hires)},
             {"label": "Open reqs (TBH in WIP forecast)", "value": T.fmt_count(len(reqs))},
             {"label": "Avg fully loaded cost", "value": T.fmt_num(e["LOADED_COST_USD"].mean(), "$K")},
             {"label": "Avg span of control", "value": "%.1f" % (span.mean() if len(span) else 0)},
             {"label": "Attrition (FY27)", "value": "0", "delta": "synthetic roster has no exits"}])
e["LOCATION"] = e["REGION"]
e["ONE"] = 1
c1, c2 = st.columns(2)
with c1:
    T.card_title("Headcount explorer: department > level > location")
    U.explorer(e.assign(COL="Heads"), ["DEPT_ID", "LEVEL", "LOCATION"], "COL", "ONE", "hc", unit="$", depth_default=1)
with c2:
    T.card_title("Fully loaded cost by department and level ($K)")
    g = e.groupby(["DEPT_ID", "LEVEL"])["LOADED_COST_USD"].sum().reset_index()
    T.show_chart(alt.Chart(g).mark_bar().encode(y=alt.Y("DEPT_ID:N", title=None), x=alt.X("LOADED_COST_USD:Q", title="USD", axis=alt.Axis(format="$,.0f")), color=alt.Color("LEVEL:N", title=None)), 300)
T.card_title("Roster (compensation columns are masked by CORE.MP_COMPENSATION for roles without access)")
st.dataframe(e.drop(columns=["ONE", "LOCATION"]), hide_index=True, use_container_width=True, height=300, column_config=U.fmt_df(e, ["BASE_SALARY_USD", "LOADED_COST_USD", "ANNUAL_QUOTA_USD"]))
T.card_title("Open requisitions in the working forecast (ramp starts at the first planned month)")
st.dataframe(reqs, hide_index=True, use_container_width=True, column_config=U.fmt_df(reqs, ["MONTHLY_LOADED_COST"]))
