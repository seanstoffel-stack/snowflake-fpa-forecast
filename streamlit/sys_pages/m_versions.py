"""Admin > Versions: create (copy from), lock and unlock with an audit trail."""
import streamlit as st
import theme as T
import sys_ui as U

T.page_header("Version management", "Admin", "Create · copy · lock · unlock")
user = U.acting_user()
v = T.run_query("SELECT version_id, version_type, fiscal_year, status, copied_from, created_by, created_at, locked_by, locked_at, description FROM FPA_LAB.ADM.VERSIONS ORDER BY version_id")
U.table(v, hide_index=True, use_container_width=True)
c1, c2 = st.columns(2)
with c1:
    T.card_title("Lock or unlock")
    ids = v[~v["VERSION_TYPE"].isin(["ACTUALS", "MODEL"])]["VERSION_ID"].tolist() if not v.empty else []
    pick = st.selectbox("Version", ids, key="mv_pick")
    a, b = st.columns(2)
    if a.button("Lock", key="mv_lock"):
        r = U.write("VERSION_LOCK", {"user": user, "version": pick}); (st.success if r.get("ok") else st.error)("Locked." if r.get("ok") else r.get("reason"))
    if b.button("Unlock", key="mv_unlock"):
        r = U.write("VERSION_UNLOCK", {"user": user, "version": pick}); (st.success if r.get("ok") else st.error)("Unlocked." if r.get("ok") else r.get("reason"))
with c2:
    T.card_title("Create a version by copying")
    src = st.selectbox("Copy from", ids, key="mv_src")
    name = st.text_input("New version id", "FCST_Q4_FY2027_ALT", key="mv_new")
    if st.button("Create", key="mv_create"):
        r = U.write("VERSION_CREATE", {"user": user, "version": name, "copy_from": src}); (st.success if r.get("ok") else st.error)("Created." if r.get("ok") else r.get("reason"))
T.card_title("Version audit log")
U.table(T.run_query("SELECT event_id, event_ts, user_id, action, object_type, object_key, detail, outcome FROM FPA_LAB.ADM.AUDIT_LOG WHERE object_type = 'VERSION' ORDER BY event_ts DESC"), hide_index=True, use_container_width=True)
