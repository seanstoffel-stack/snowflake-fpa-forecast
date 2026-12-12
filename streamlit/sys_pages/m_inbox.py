"""Admin > Comments & mentions: every comment keyed to version / period / account / department / line item, with a 'Mentions for me' inbox."""
import streamlit as st
import theme as T
import sys_ui as U

T.page_header("Comments & mentions", "Admin", "Mentions inbox · all comments")
user = U.acting_user()
cm = T.run_query("SELECT comment_id, version_id, period, account_id, dept_id, line_item_id, note_text, mentions, status, author, created_at FROM FPA_LAB.ADM.COMMENTS ORDER BY created_at DESC")
mine = cm[cm["MENTIONS"].fillna("").str.split(",").map(lambda l: user in l)] if not cm.empty else cm
T.kpi_tiles([{"label": "Mentions for %s" % user, "value": T.fmt_count(len(mine))}, {"label": "Open", "value": T.fmt_count((mine["STATUS"] == "OPEN").sum() if not mine.empty else 0)},
             {"label": "All open comments", "value": T.fmt_count((cm["STATUS"] == "OPEN").sum() if not cm.empty else 0)}])
T.card_title("Mentions for me")
if mine.empty: T.empty_state("No mentions for this user.")
else:
    U.table(mine, hide_index=True, use_container_width=True)
    pick = st.selectbox("Comment", mine["COMMENT_ID"].tolist(), key="mi_pick")
    if st.button("Mark resolved", key="mi_res"):
        r = U.write("SET_COMMENT_STATUS", {"user": user, "comment_id": pick, "status": "RESOLVED"}); (st.success if r.get("ok") else st.error)("Resolved." if r.get("ok") else r.get("reason"))
T.card_title("All comments")
people = sorted({p for s in cm["MENTIONS"].fillna("") for p in s.split(",") if p}) if not cm.empty else []
who = st.multiselect("Filter by tagged person", people, key="mi_who")
U.table(cm[cm["MENTIONS"].fillna("").map(lambda s: any(w in s.split(",") for w in who))] if who else cm, hide_index=True, use_container_width=True)
