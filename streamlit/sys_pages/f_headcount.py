"""Finance > Headcount detail: department / level / location, hires vs plan, open reqs, leavers and attrition, fully loaded cost, span of control."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U
import fpa_data as Q

f = U.filter_bar("Finance", "Headcount detail", show_compare=False)
e = T.run_query("SELECT r.employee_id, r.employee_name, r.dept_id, r.job_title, r.job_level, r.location, r.region, r.start_date AS hire_date, r.status, a.manager_id, a.cost_center, a.entity_id, "
                "a.vp_owner, a.ramp_months, a.annual_quota_usd, r.base_salary_usd, r.bonus_target_pct, r.benefits_load_pct, r.sbc_grant_usd FROM FPA_LAB.CORE.V_HC_ROSTER r JOIN FPA_LAB.FIN.EMPLOYEE_ATTRIBUTES a ON a.employee_id = r.employee_id")
pc = T.run_query("SELECT dept_id, ending_headcount, people_cost_usd, annualized_cost_per_head FROM FPA_LAB.PLAN.V_HC_PEOPLE_COST WHERE version = 'ACTUAL' "
                 "AND period = (SELECT MAX(period) FROM FPA_LAB.PLAN.HC_MONTHLY WHERE version = 'ACTUAL')")
reqs = T.run_query("SELECT req_id, dept_id, job_title, job_level, location, region, req_type, status, planned_start_month, base_salary_usd, bonus_target_pct, benefits_load_pct FROM FPA_LAB.PLAN.HC_OPEN_REQS ORDER BY planned_start_month, req_id")
lv = T.run_query("SELECT leaver_id, dept_id, cost_center, region, job_title, hire_date, term_date, reason, voluntary FROM FPA_LAB.FIN.EMPLOYEE_LEAVERS ORDER BY term_date")
plan = T.run_query("SELECT period, dept_id, planned_hires FROM FPA_LAB.PLAN.HC_HIRING_PLAN")
att = T.run_query("SELECT dept_id, annual_attrition_pct FROM FPA_LAB.PLAN.HC_ATTRITION_ASSUMPTIONS")
if e.empty: T.empty_state("Employee data not loaded."); st.stop()
ids = U.dept_ids(f)
def scope(df, dept="DEPT_ID", reg="REGION", cc="COST_CENTER"):
    if df.empty: return df
    df = df[df[dept].isin(ids)]
    if f["region"] != U.ALL and reg in df: df = df[df[reg] == f["region"]]
    if f["cc"] != U.ALL and cc in df: df = df[df[cc] == f["cc"]]
    if f["entity"] != U.ALL and "ENTITY_ID" in df: df = df[df["ENTITY_ID"] == f["entity"]]
    return df
e, reqs, lv = scope(e), scope(reqs, cc="NONE"), scope(lv)
fy0, fy1 = pd.Timestamp(f["start"]), pd.Timestamp(f["end"]) + pd.offsets.MonthEnd(0)
e["HIRE_DATE"] = pd.to_datetime(e["HIRE_DATE"]); lv["TERM_DATE"] = pd.to_datetime(lv["TERM_DATE"]); lv["HIRE_DATE"] = pd.to_datetime(lv["HIRE_DATE"])
def _level(l):
    return "Manager" if str(l).startswith("M") else "Director+" if str(l)[:1] in ("D", "V", "E") else "Individual contributor"
e["LEVEL"] = e["JOB_LEVEL"].map(_level)
if not reqs.empty: reqs["LEVEL"] = reqs["JOB_LEVEL"].map(_level)
lvl_opts = ["All levels"] + [x for x in ("Individual contributor", "Manager", "Director+") if x in set(e["LEVEL"])]
lc = st.columns([1, 3])
lvl = lc[0].selectbox("Level", lvl_opts, key="hc_level", help="Filters this page's headcount, hires, open reqs and roster. Leaver records have no level, so the leavers tab is not filtered.")
if lvl != "All levels":
    e = e[e["LEVEL"] == lvl]
    if not reqs.empty: reqs = reqs[reqs["LEVEL"] == lvl]
pc = pc[pc["DEPT_ID"].isin(ids)] if not pc.empty else pc
annual_cost = float(pc["PEOPLE_COST_USD"].sum() * 12) if not pc.empty else 0.0
avg_loaded = annual_cost / float(pc["ENDING_HEADCOUNT"].sum()) if not pc.empty and pc["ENDING_HEADCOUNT"].sum() else 0.0
span = e.groupby("MANAGER_ID").size()
lv_fy = lv[(lv["TERM_DATE"] >= fy0) & (lv["TERM_DATE"] <= fy1)]
hires = int(((e["HIRE_DATE"] >= fy0) & (e["HIRE_DATE"] <= fy1)).sum())
start_hc = int(((e["HIRE_DATE"] < fy0)).sum() + ((lv["HIRE_DATE"] < fy0) & (lv["TERM_DATE"] >= fy0)).sum())
end_hc = int((e["HIRE_DATE"] <= fy1).sum())
avg_hc = (start_hc + end_hc) / 2 or 1
vol = int(lv_fy["VOLUNTARY"].astype(bool).sum())
reqs["LOADED_ANNUAL_USD"] = reqs["BASE_SALARY_USD"] * (1 + reqs["BONUS_TARGET_PCT"]) * (1 + reqs["BENEFITS_LOAD_PCT"]) if not reqs.empty else 0
T.kpi_tiles([{"label": "Headcount (end of selected period)", "value": T.fmt_count(end_hc)}, {"label": "Hires (selected period)", "value": T.fmt_count(hires)},
             {"label": "Leavers (selected period)", "value": T.fmt_count(len(lv_fy)), "delta": "%d voluntary" % vol},
             {"label": "Attrition (annualized)", "value": T.fmt_pct(len(lv_fy) / avg_hc), "delta": "leavers / average headcount"},
             {"label": "Open reqs", "value": T.fmt_count(len(reqs)), "delta": "%s annual loaded cost" % T.fmt_num(reqs["LOADED_ANNUAL_USD"].sum() if not reqs.empty else 0, "$K")},
             {"label": "Avg fully loaded cost (annualized)", "value": T.fmt_num(avg_loaded, "$K") if avg_loaded else "–"},
             {"label": "Avg span of control", "value": "%.1f" % (span.mean() if len(span) else 0)}])
e["LOCATION"] = e["REGION"]; e["ONE"] = 1
t = st.tabs(["Headcount", "Hires vs plan", "Open reqs", "Leavers & attrition", "Roster"])
with t[0]:
    c1, c2 = st.columns(2)
    with c1:
        T.card_title("Headcount by department and location" + ("" if lvl == "All levels" else " (%s)" % lvl.lower()))
        ex = e.assign(COL="Heads", DEPT=e["DEPT_ID"].map(lambda d: T.DEPT_NAMES.get(d, d)))
        node, _ = U.explorer(ex, ["DEPT", "LOCATION"], "COL", "ONE", "hc", unit="count", depth_default=0)
    with c2:
        T.card_title("Annualized fully loaded people cost by department ($K)")
        if pc.empty: T.empty_state("People-cost aggregates are not available.")
        else:
            g = pc.assign(VALUE=pc["PEOPLE_COST_USD"] * 12 / 1e3, Department=pc["DEPT_ID"].map(T.DEPT_NAMES))
            T.show_chart(alt.Chart(g).mark_bar(color=T.BLUE).encode(
                y=alt.Y("Department:N", title=None, sort="-x", axis=alt.Axis(labelLimit=0, labelOverlap=False)),
                x=alt.X("VALUE:Q", title="$K", axis=alt.Axis(format="$,.0f")),
                tooltip=["Department", alt.Tooltip("VALUE:Q", format=",.0f", title="$K")]), 300)
    if node:
        m = pd.Series(True, index=ex.index)
        for k_, v_ in node.items():
            if not k_.startswith("_"): m &= ex[k_] == v_
        who = ex[m].sort_values(["DEPT", "LOCATION", "EMPLOYEE_NAME"])
        T.card_title("Employees in %s (%d)" % (" > ".join(str(v_) for k_, v_ in node.items() if not k_.startswith("_")), len(who)))
        U.table(who[["EMPLOYEE_ID", "EMPLOYEE_NAME", "JOB_TITLE", "JOB_LEVEL", "LEVEL", "DEPT", "LOCATION", "COST_CENTER", "MANAGER_ID", "HIRE_DATE"]].rename(columns={
            "EMPLOYEE_ID": "Employee", "EMPLOYEE_NAME": "Name", "JOB_TITLE": "Title", "JOB_LEVEL": "Grade", "LEVEL": "Level", "DEPT": "Department", "LOCATION": "Location",
            "COST_CENTER": "Cost center", "MANAGER_ID": "Manager", "HIRE_DATE": "Hired"}), hide_index=True, use_container_width=True, height=min(60 + 35 * len(who), 420))
with t[1]:
    ah = e[(e["HIRE_DATE"] >= fy0) & (e["HIRE_DATE"] <= fy1)].assign(PERIOD=lambda d: d["HIRE_DATE"].dt.to_period("M").dt.to_timestamp()).groupby(["PERIOD", "DEPT_ID"]).size().rename("ACTUAL").reset_index()
    if not plan.empty:
        plan["PERIOD"] = pd.to_datetime(plan["PERIOD"]); pl = plan[(plan["PERIOD"] >= fy0) & (plan["PERIOD"] <= fy1) & plan["DEPT_ID"].isin(ids)].rename(columns={"PLANNED_HIRES": "PLAN"})
        hv = pd.merge(ah, pl, on=["PERIOD", "DEPT_ID"], how="outer").fillna(0)
    else: hv = ah.assign(PLAN=0)
    if lvl != "All levels": T.note("The hiring plan is set by department, not by level, so the plan column below is for all levels while actual hires are %s only." % lvl.lower())
    if hv.empty: T.empty_state("No hires or hiring plan in this range. Open reqs start in FY2028.")
    else:
        d = hv.groupby("DEPT_ID")[["ACTUAL", "PLAN"]].sum().reset_index(); d["VARIANCE"] = d["ACTUAL"] - d["PLAN"]
        U.table(d, hide_index=True, use_container_width=True)
        m = hv.groupby("PERIOD")[["ACTUAL", "PLAN"]].sum().reset_index().melt("PERIOD")
        T.show_chart(alt.Chart(m).mark_bar().encode(x=alt.X("PERIOD:T", title=None, axis=T.month_axis()), y=alt.Y("value:Q", title="Hires"), color=alt.Color("variable:N", title="Actual or plan"), xOffset="variable:N"), 240)
with t[2]:
    if reqs.empty: T.empty_state("No open requisitions for these filters.")
    else:
        d = reqs.groupby("DEPT_ID").agg(Open_reqs=("REQ_ID", "count"), Annual_loaded_cost=("LOADED_ANNUAL_USD", "sum")).reset_index()
        c1, c2 = st.columns([2, 3])
        with c1: U.table(d, hide_index=True, use_container_width=True, column_config=U.fmt_df(d, ["Annual_loaded_cost"]))
        with c2: T.show_chart(alt.Chart(reqs.groupby("STATUS").size().rename("N").reset_index()).mark_bar().encode(y=alt.Y("STATUS:N", title=None, axis=alt.Axis(labelLimit=0)), x=alt.X("N:Q", title="Reqs")), 200)
        U.table(reqs, hide_index=True, use_container_width=True, height=300, column_config=U.fmt_df(reqs, ["BASE_SALARY_USD", "LOADED_ANNUAL_USD"]))
        T.note("Open reqs come from PLAN.HC_OPEN_REQS (planned starts in FY2028); their cost is in the working forecast, not in FY2027 actuals.")
with t[3]:
    if lv_fy.empty: T.empty_state("No leavers in this range.")
    else:
        d = lv_fy.groupby("DEPT_ID").agg(Leavers=("LEAVER_ID", "count"), Voluntary=("VOLUNTARY", "sum")).reset_index()
        hc = e.groupby("DEPT_ID").size().rename("Headcount").reset_index()
        d = d.merge(hc, on="DEPT_ID", how="left").merge(att, on="DEPT_ID", how="left")
        d["Actual attrition"] = d["Leavers"] / d["Headcount"]; d = d.rename(columns={"ANNUAL_ATTRITION_PCT": "Assumed attrition"})
        U.table(d, hide_index=True, use_container_width=True, column_config={"Actual attrition": st.column_config.NumberColumn(format="percent"), "Assumed attrition": st.column_config.NumberColumn(format="percent")})
        r = lv_fy.groupby("REASON").size().rename("N").reset_index()
        T.show_chart(alt.Chart(r).mark_bar().encode(y=alt.Y("REASON:N", sort="-x", title=None, axis=alt.Axis(labelLimit=0, labelOverlap=False)), x=alt.X("N:Q", title="Leavers")), 220)
        U.table(lv_fy, hide_index=True, use_container_width=True, height=260)
        T.note("Leavers are former employees outside the active roster. Their pay is already inside the GL payroll totals, so the roster-to-GL tie-out is unchanged.")
with t[4]:
    ros = e.drop(columns=["ONE", "LOCATION"]).copy()
    if ros["BASE_SALARY_USD"].isna().all():
        U.table(ros.drop(columns=["BASE_SALARY_USD", "BONUS_TARGET_PCT", "BENEFITS_LOAD_PCT", "SBC_GRANT_USD"]), hide_index=True, use_container_width=True, height=420, column_config=U.fmt_df(ros, ["ANNUAL_QUOTA_USD"]))
        T.note("Read through CORE.V_HC_ROSTER (the governed view; CORE.EMPLOYEES is not granted to anyone). Individual pay is masked for this role, so cost is shown from the department aggregates in PLAN.V_HC_PEOPLE_COST.")
    else:
        # Same compensation columns and units as the Open reqs table: base salary, annual loaded cost, SBC grant (all $K).
        ros["Annual loaded cost"] = ros["BASE_SALARY_USD"] * (1 + ros["BONUS_TARGET_PCT"]) * (1 + ros["BENEFITS_LOAD_PCT"])
        ros = ros.drop(columns=["BONUS_TARGET_PCT", "BENEFITS_LOAD_PCT"])
        if T.is_phone():
            comp = ros[["EMPLOYEE_NAME", "BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]].copy()
            for c_ in ("BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"):
                comp[c_] = comp[c_].astype(float) / 1000.0
            T.scroll_table(comp.rename(columns={"EMPLOYEE_NAME": "Name", "BASE_SALARY_USD": "Base salary ($K)", "Annual loaded cost": "Loaded annual ($K)",
                                                "SBC_GRANT_USD": "SBC grant ($K)"}), height=460)
            with st.expander("All roster columns"):
                U.table(ros, hide_index=True, use_container_width=True, height=420, column_config=U.fmt_df(ros, ["ANNUAL_QUOTA_USD", "BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]))
        else:
            front = ["EMPLOYEE_ID", "EMPLOYEE_NAME", "DEPT_ID", "JOB_TITLE", "BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]
            ros = ros[front + [c_ for c_ in ros.columns if c_ not in front]]
            U.table(ros, hide_index=True, use_container_width=True, height=420, column_config=U.fmt_df(ros, ["ANNUAL_QUOTA_USD", "BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]))
        T.note("Read through CORE.V_HC_ROSTER. Compensation uses the same columns as the Open reqs table, in $K: base salary, annual loaded cost = base salary x (1 + bonus target %) x (1 + benefits load %), "
               "and SBC grant. Annual loaded cost is the formula behind people cost (salary, bonus, benefits). Synthetic compensation.")
    # Tie-out: roster plus requisitions against the people-cost model and the GL, for the same period.
    rc = T.run_query("SELECT employee_id, dept_id, start_date, base_salary_usd, bonus_target_pct, benefits_load_pct FROM FPA_LAB.CORE.V_HC_ROSTER")
    qc = T.run_query("SELECT req_id, dept_id, planned_start_month, base_salary_usd, bonus_target_pct, benefits_load_pct FROM FPA_LAB.PLAN.HC_OPEN_REQS")
    hm = Q.hc_monthly()[["VERSION", "PERIOD", "DEPT_ID", "PEOPLE_COST_USD"]].copy()
    gl = T.run_query("SELECT period, dept_id, SUM(amount_usd) AS gl_usd FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id IN ('6000','5100','5200') GROUP BY 1, 2")
    if not rc.empty and rc["BASE_SALARY_USD"].notna().all() and not hm.empty:
        rc["LOADED"] = rc["BASE_SALARY_USD"] * (1 + rc["BONUS_TARGET_PCT"]) * (1 + rc["BENEFITS_LOAD_PCT"])
        if not qc.empty:
            qc["LOADED"] = qc["BASE_SALARY_USD"] * (1 + qc["BONUS_TARGET_PCT"]) * (1 + qc["BENEFITS_LOAD_PCT"])
        rc["START_DATE"] = pd.to_datetime(rc["START_DATE"])
        if not qc.empty:
            qc["PLANNED_START_MONTH"] = pd.to_datetime(qc["PLANNED_START_MONTH"])
        hm["PERIOD"] = pd.to_datetime(hm["PERIOD"])
        if not gl.empty:
            gl["PERIOD"] = pd.to_datetime(gl["PERIOD"])
        rows_ = []
        for label, p, fut in (("Jan 2027 (month)", pd.Timestamp("2027-01-01"), False), ("FY2027 (12 months)", None, False),
                              ("Jan 2028 (month, forecast)", pd.Timestamp("2028-01-01"), True), ("FY2028 (12 months, forecast)", None, True)):
            months = [p] if p is not None else list(pd.date_range("2026-02-01" if not fut else "2027-02-01", "2027-01-01" if not fut else "2028-01-01", freq="MS"))
            rr = qq = 0.0
            for m_ in months:
                me = m_ + pd.offsets.MonthEnd(0)
                fac = 1 / 1.035 ** (2026 - m_.year)       # the model's salary-year factor
                rr += rc[rc["START_DATE"] <= me]["LOADED"].sum() / 12 * fac
                if fut and not qc.empty:
                    qq += qc[qc["PLANNED_START_MONTH"] <= me]["LOADED"].sum() / 12 * fac
            model = hm[(hm["PERIOD"].isin(months)) & (hm["VERSION"] == ("WORKING_FORECAST" if fut else "ACTUAL"))]["PEOPLE_COST_USD"].sum()
            glv = gl[gl["PERIOD"].isin(months)]["GL_USD"].sum() if (not fut and not gl.empty) else None
            rows_.append({"Period": label, "Calculated from roster": rr, "Open requisitions": qq, "Roster + requisitions": rr + qq, "Workforce plan": model,
                          "Gap vs workforce plan": rr + qq - model, "GL actuals": glv, "GL actuals minus calculated": (glv - (rr + qq)) if glv is not None else None})
        tie = pd.DataFrame(rows_)
        T.card_title("Calculated personnel cost vs. GL actuals ($K)")
        show_ = tie.copy()
        for c_ in show_.columns[1:]:
            show_[c_] = show_[c_].map(lambda v: "–" if v is None or pd.isna(v) else ("$0.0K" if round(float(v) / 1000.0, 1) == 0 else T.fmt_num(v, "$K", 1)))
        if T.is_phone():
            T.wrapped_table(show_)
        else:
            T.scroll_table(show_, height=220)
        T.note("Calculated from roster and open-req cost = annual loaded cost / 12 per month, times the salary-year factor 1.035^(calendar year − 2026), summed over the people employed at each month end. "
               "Open reqs count from Feb 2027 (FY2028 forecast) only. GL actuals = accounts 6000, 5100 and 5200; they exist for actuals only, and differ from the calculated cost by monthly accrual true-ups.")
