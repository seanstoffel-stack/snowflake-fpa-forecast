"""Admin > Users, roles & SOX: app users and roles mapped to Snowflake RBAC, SoD conflicts, access review, ITGCs, security policies, audit log."""
import streamlit as st
import theme as T
import sys_ui as U

T.page_header("Users, roles & SOX", "Admin", "RBAC · SoD · access review · ITGC · policies")
sod = T.run_query("SELECT * FROM FPA_LAB.ADM.V_SOD_CONFLICTS ORDER BY user_id")
itgc = T.run_query("SELECT * FROM FPA_LAB.ADM.ITGC_CONTROLS ORDER BY control_id")
rev = T.run_query("SELECT * FROM FPA_LAB.ADM.ACCESS_REVIEWS ORDER BY review_period DESC, user_id")
T.kpi_tiles([{"label": "Active users", "value": T.fmt_count(len(U.dims()["users"]))}, {"label": "SoD conflicts", "value": T.fmt_count(len(sod)), "good": len(sod) == 0},
             {"label": "ITGC evidence complete", "value": "%d / %d" % ((itgc["EVIDENCE_STATUS"] == "COMPLETE").sum() if not itgc.empty else 0, len(itgc))},
             {"label": "Access review decisions", "value": T.fmt_count(len(rev))}])
t = st.tabs(["Users & roles", "SoD conflicts", "Access review", "ITGCs", "Security policies", "Audit log"])
with t[0]:
    st.dataframe(T.run_query("SELECT u.user_id, u.display_name, u.title, u.dept_id, u.status, u.mfa_enabled, r.app_role, a.snowflake_role FROM FPA_LAB.ADM.APP_USERS u JOIN FPA_LAB.ADM.USER_ROLES r ON r.user_id = u.user_id JOIN FPA_LAB.ADM.APP_ROLES a ON a.app_role = r.app_role ORDER BY 1"), hide_index=True, use_container_width=True, height=420)
    st.dataframe(T.run_query("SELECT * FROM FPA_LAB.ADM.APP_ROLES"), hide_index=True, use_container_width=True)
with t[1]:
    st.dataframe(T.run_query("SELECT * FROM FPA_LAB.ADM.SOD_RULES"), hide_index=True, use_container_width=True)
    st.dataframe(sod, hide_index=True, use_container_width=True)
with t[2]: st.dataframe(rev, hide_index=True, use_container_width=True, height=460)
with t[3]: st.dataframe(itgc, hide_index=True, use_container_width=True)
with t[4]:
    st.dataframe(T.run_query("SELECT * FROM FPA_LAB.ADM.SECURITY_POLICIES"), hide_index=True, use_container_width=True)
    T.note("Row access (CORE.RAP_REGION) and masking (CORE.MP_COMPENSATION, CORE.MP_PCT) are live Snowflake policies. Access history lives in SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY, which the app role cannot read; CTRL.V_ACCESS_REVIEW_LATEST snapshots grants.")
with t[5]: st.dataframe(T.run_query("SELECT * FROM FPA_LAB.ADM.AUDIT_LOG ORDER BY event_ts DESC"), hide_index=True, use_container_width=True, height=460)
