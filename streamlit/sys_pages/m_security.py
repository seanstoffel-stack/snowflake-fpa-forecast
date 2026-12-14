"""Admin > Roles, users & SOX: app users and roles mapped to Snowflake RBAC, SoD conflicts, access review, ITGCs, security policies, audit log."""
import streamlit as st
import theme as T
import sys_ui as U

T.page_header("Roles, users & SOX", "Admin", "RBAC · SoD · access review · ITGC · policies")
sod = T.run_query("SELECT user_id, rule_id, risk, description FROM FPA_LAB.ADM.V_SOD_CONFLICTS ORDER BY user_id")
itgc = T.run_query("SELECT control_id, domain, control_name, frequency, owner, evidence_status, last_tested, result FROM FPA_LAB.ADM.ITGC_CONTROLS ORDER BY control_id")
_ev = itgc["EVIDENCE_STATUS"].str.strip().str.upper().value_counts().to_dict() if not itgc.empty else {}   # data values: Collected / Pending / Exception
rev = T.run_query("SELECT review_id, review_period, user_id, app_role, reviewer, decision, decided_at FROM FPA_LAB.ADM.ACCESS_REVIEWS ORDER BY review_period DESC, user_id")
T.kpi_tiles([{"label": "Active users", "value": T.fmt_count(len(U.dims()["users"]))}, {"label": "SoD conflicts", "value": T.fmt_count(len(sod)), "good": len(sod) == 0},
             {"label": "ITGC evidence collected", "value": "%d / %d" % (_ev.get("COLLECTED", 0), len(itgc)),
              "delta": "%d pending · %d exception" % (_ev.get("PENDING", 0), _ev.get("EXCEPTION", 0)), "good": None},
             {"label": "Access review decisions", "value": T.fmt_count(len(rev))}])
t = st.tabs(["Roles & users", "SoD conflicts", "Access review", "ITGCs", "Security policies", "Audit log"])
with t[0]:
    T.card_title("Roles and what each can do")
    U.table(T.run_query("SELECT app_role, description, snowflake_role, can_view, can_plan, can_prepare_je, can_approve_je, can_lock_version, can_admin_users FROM FPA_LAB.ADM.APP_ROLES"), hide_index=True, use_container_width=True)
    T.card_title("Users and their roles")
    U.table(T.run_query("SELECT u.user_id, u.display_name, u.title, u.dept_id, u.status, u.mfa_enabled, r.app_role, a.snowflake_role FROM FPA_LAB.ADM.APP_USERS u JOIN FPA_LAB.ADM.USER_ROLES r ON r.user_id = u.user_id JOIN FPA_LAB.ADM.APP_ROLES a ON a.app_role = r.app_role ORDER BY 1"), hide_index=True, use_container_width=True, height=420)
with t[1]:
    U.table(T.run_query("SELECT rule_id, permission_a, permission_b, risk, description FROM FPA_LAB.ADM.SOD_RULES"), hide_index=True, use_container_width=True)
    U.table(sod, hide_index=True, use_container_width=True)
with t[2]: U.table(rev, hide_index=True, use_container_width=True, height=460)
with t[3]:
    if itgc.empty:
        T.empty_state()
    else:
        for dom in sorted(itgc["DOMAIN"].dropna().unique()):   # grouped by ITGC domain, like the Assumptions page
            g = itgc[itgc["DOMAIN"] == dom]
            ev = g["EVIDENCE_STATUS"].str.strip().str.upper()
            label = "%s  ·  %d controls  ·  %d evidence collected" % (dom, len(g), int((ev == "COLLECTED").sum()))
            with st.expander(label, expanded=bool((ev == "EXCEPTION").any())):
                U.table(g.drop(columns=["DOMAIN"]), hide_index=True, use_container_width=True)
with t[4]:
    U.table(T.run_query("SELECT policy_name, policy_type, applies_to, column_or_key, logic FROM FPA_LAB.ADM.SECURITY_POLICIES"), hide_index=True, use_container_width=True)
    T.note("Row access (CORE.RAP_REGION) and masking (CORE.MP_COMPENSATION, CORE.MP_PCT) are live Snowflake policies. Access history lives in SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY, which the app role cannot read; CTRL.V_ACCESS_REVIEW_LATEST snapshots grants.")
with t[5]: U.table(T.run_query("SELECT event_id, event_ts, user_id, action, object_type, object_key, detail, outcome FROM FPA_LAB.ADM.AUDIT_LOG ORDER BY event_ts DESC"), hide_index=True, use_container_width=True, height=460)
