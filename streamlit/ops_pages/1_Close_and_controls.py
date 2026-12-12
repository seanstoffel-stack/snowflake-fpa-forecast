"""Operations > Close & controls: January 2027 close cockpit and the SOX / ITGC controls matrix (read-only)."""
import altair as alt
import pandas as pd
import streamlit as st

import theme as T

T.page_header("Close & controls", "Operations", "January 2027 close · as of business day 4")

k = T.run_query("SELECT pct_complete, tasks_complete, tasks, tasks_late, planned_days_to_close, last_close_days, slowest_close_days_12m, "
                "key_controls_complete, key_control_tasks FROM FPA_LAB.OPS.V_CLOSE_KPIS")
ctl = T.run_query("SELECT control_id, process, control_name, risk, control_type, nature, frequency, owner_role, exceptions, result "
                    "FROM FPA_LAB.CTRL.V_CONTROL_STATUS ORDER BY control_id")
if k.empty:
    T.empty_state("Close data is not loaded yet. Run the operations build (files 20 to 24).")
    st.stop()
r = k.iloc[0]
passed = int((ctl["RESULT"] == "PASS").sum()) if not ctl.empty else 0
T.kpi_tiles([
    {"label": "Close progress", "value": T.fmt_pct(r["PCT_COMPLETE"], 0), "delta": "%d of %d tasks" % (r["TASKS_COMPLETE"], r["TASKS"])},
    {"label": "Late tasks", "value": T.fmt_count(r["TASKS_LATE"]), "delta": "need attention" if r["TASKS_LATE"] else "on track", "good": not bool(r["TASKS_LATE"])},
    {"label": "Planned days to close", "value": "%d days" % r["PLANNED_DAYS_TO_CLOSE"],
     "delta": "%d last month · %d at worst" % (r["LAST_CLOSE_DAYS"], r["SLOWEST_CLOSE_DAYS_12M"]), "good": r["PLANNED_DAYS_TO_CLOSE"] <= r["LAST_CLOSE_DAYS"] + 1},
    {"label": "Key controls done", "value": "%d / %d" % (r["KEY_CONTROLS_COMPLETE"], r["KEY_CONTROL_TASKS"])},
    {"label": "Automated controls passing", "value": "%d / %d" % (passed, len(ctl)), "delta": "exceptions routed to owners", "good": passed == len(ctl)},
])

tasks = T.run_query("SELECT task_id, business_day, workstream, task_name, owner_role, due_date, status_label, key_control "
                    "FROM FPA_LAB.OPS.V_CLOSE_STATUS ORDER BY business_day, task_id")
hist = T.run_query("SELECT period, days_to_close FROM FPA_LAB.OPS.CLOSE_HISTORY ORDER BY period")

c1, c2 = st.columns([3, 2])
with c1:
    T.card_title("Close calendar by business day")
    if not tasks.empty:
        colors = alt.Scale(domain=["Complete", "In progress", "Late", "Not started"], range=[T.GREEN, T.BLUE, T.RED, T.GREY])
        chart = alt.Chart(tasks).mark_bar().encode(
            x=alt.X("BUSINESS_DAY:O", title="Business day (0 = last day of January)"),
            y=alt.Y("count():Q", title="Tasks"),
            color=alt.Color("STATUS_LABEL:N", scale=colors, title=None),
            tooltip=[alt.Tooltip("TASK_NAME:N", title="Task"), alt.Tooltip("OWNER_ROLE:N", title="Owner"), alt.Tooltip("STATUS_LABEL:N", title="Status")])
        T.show_chart(chart, 260)
with c2:
    T.card_title("Days to close, last 12 closes")
    if not hist.empty:
        hist["PERIOD"] = pd.to_datetime(hist["PERIOD"])
        line = alt.Chart(hist).mark_line(point=True, color=T.BLUE).encode(
            x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")), y=alt.Y("DAYS_TO_CLOSE:Q", title="Business days", scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("PERIOD:T", format="%Y-%m-%d", title="Close"), alt.Tooltip("DAYS_TO_CLOSE:Q", title="Days")])
        T.show_chart(line, 260)

T.card_title("Close checklist")
ws = st.multiselect("Workstream", sorted(tasks["WORKSTREAM"].unique()) if not tasks.empty else [], key="ops_close_ws")
view = tasks[tasks["WORKSTREAM"].isin(ws)] if ws else tasks
st.dataframe(view.rename(columns={"TASK_ID": "Task", "BUSINESS_DAY": "BD", "WORKSTREAM": "Workstream", "TASK_NAME": "Task name",
                                  "OWNER_ROLE": "Owner", "DUE_DATE": "Due", "STATUS_LABEL": "Status", "KEY_CONTROL": "Key control"}),
             hide_index=True, use_container_width=True, height=320)

T.card_title("SOX and ITGC controls matrix (automated tests)")
if ctl.empty:
    T.empty_state("Controls have not been tested yet.")
else:
    p = st.segmented_control("Process", ["All"] + sorted(ctl["PROCESS"].unique()), default="All", key="ops_ctl_proc") or "All"
    cv = ctl if p == "All" else ctl[ctl["PROCESS"] == p]
    st.dataframe(cv[["CONTROL_ID", "PROCESS", "CONTROL_NAME", "RISK", "CONTROL_TYPE", "NATURE", "FREQUENCY", "OWNER_ROLE", "EXCEPTIONS", "RESULT"]]
                 .rename(columns={"CONTROL_ID": "Control", "PROCESS": "Process", "CONTROL_NAME": "Control activity", "RISK": "Risk",
                                  "CONTROL_TYPE": "Type", "NATURE": "Nature", "FREQUENCY": "Frequency", "OWNER_ROLE": "Owner",
                                  "EXCEPTIONS": "Exceptions", "RESULT": "Result"}),
                 hide_index=True, use_container_width=True)
    T.note("A control fails when its evidence query finds exceptions; the seeded failures (a self-approved entry, a manual revenue entry, "
           "intercompany breaks, match exceptions and duplicate invoices) are the ones the tests are meant to catch.")

T.card_title("Agent activity log")
log = T.run_query("SELECT event_ts, agent_name, action, object_ref, invoked_role, outcome FROM FPA_LAB.CTRL.AGENT_AUDIT_LOG ORDER BY event_ts DESC LIMIT 200")
if log.empty:
    T.empty_state("No agent activity yet.")
else:
    st.dataframe(log.rename(columns={"EVENT_TS": "When", "AGENT_NAME": "Agent", "ACTION": "Action", "OBJECT_REF": "Object",
                                     "INVOKED_ROLE": "Triggered by role", "OUTCOME": "Outcome"}), hide_index=True, use_container_width=True, height=260)
