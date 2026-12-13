"""Accounting > Journal entries: posted JE register (balanced lines), manual JE approval queue with SoD check, accrual reversals."""
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Journal entries", show_compare=False)
user = U.acting_user()
h = T.run_query("SELECT je_id, period, je_type, source, offset_account_id, status, prepared_by, approved_by, reversal_of, auto_reverse, description FROM FPA_LAB.ACCT.JE_HEADER WHERE period BETWEEN ? AND ? OR status <> 'POSTED' ORDER BY period DESC, je_id", [f["start"], f["end"]])
if h.empty: T.empty_state(); st.stop()
pend = h[h["STATUS"] == "PENDING_APPROVAL"]
T.kpi_tiles([{"label": "JEs (selected period)", "value": T.fmt_count(len(h))}, {"label": "Manual JEs", "value": T.fmt_count((h["JE_TYPE"] == "MANUAL").sum())},
             {"label": "Pending approval", "value": T.fmt_count(len(pend)), "good": len(pend) == 0},
             {"label": "Auto-reversals", "value": T.fmt_count(h["REVERSAL_OF"].notna().sum())}])
t1, t2, t3 = st.tabs(["Approval queue", "JE register & lines", "Accrual reversals"])
with t1:
    if pend.empty: T.empty_state("Nothing waiting for approval.")
    else:
        je = st.selectbox("Pending entry", pend["JE_ID"].tolist(), key="je_sel")
        hd = pend[pend["JE_ID"] == je].iloc[0]
        st.caption("Prepared by %s · %s · %s" % (hd["PREPARED_BY"], hd["DESCRIPTION"], str(hd["PERIOD"])[:7]))
        ln = T.run_query("SELECT je_id, line_no, account_id, dept_id, cost_center, debit_usd, credit_usd, memo FROM FPA_LAB.ACCT.JE_LINES_PENDING WHERE je_id = ? ORDER BY line_no", [je])
        U.table(ln, hide_index=True, use_container_width=True, column_config=U.fmt_df(ln, ["DEBIT_USD", "CREDIT_USD"]))
        bal = abs(ln["DEBIT_USD"].sum() - ln["CREDIT_USD"].sum()) < 0.005 if not ln.empty else False
        (st.success if bal else st.error)(U.esc("Balanced: debits %s = credits %s" % (T.fmt_num(ln["DEBIT_USD"].sum(), "$K", 3), T.fmt_num(ln["CREDIT_USD"].sum(), "$K", 3))))
        c1, c2 = st.columns(2)
        if c1.button("Approve", type="primary", key="je_ok"):
            r = U.write("JE_APPROVE", {"user": user, "je_id": je}); (st.success if r.get("ok") else st.error)("Approved." if r.get("ok") else r.get("reason"))
        if c2.button("Reject", key="je_no"):
            r = U.write("JE_REJECT", {"user": user, "je_id": je}); (st.success if r.get("ok") else st.error)("Rejected." if r.get("ok") else r.get("reason"))
        T.note("The procedure blocks approval by the preparer and by users without approval rights, and logs every attempt.")
with t2:
    pick = st.selectbox("Entry", h["JE_ID"].head(400).tolist(), key="je_reg")
    jl = T.run_query("SELECT je_id, line_id, period, account_id, dept_id, entity_id, debit_usd, credit_usd, memo FROM FPA_LAB.ACCT.V_JE_LINES WHERE je_id = ? ORDER BY line_id", [pick])
    U.table(h, hide_index=True, use_container_width=True, height=260)
    U.table(jl, hide_index=True, use_container_width=True, column_config=U.fmt_df(jl, ["DEBIT_USD", "CREDIT_USD"]))
    if not jl.empty: st.caption(U.esc("Debits %s · credits %s" % (T.fmt_num(jl["DEBIT_USD"].sum(), "$K", 3), T.fmt_num(jl["CREDIT_USD"].sum(), "$K", 3))))
with t3:
    rv = h[h["REVERSAL_OF"].notna() | (h["AUTO_REVERSE"] == True)]
    U.table(rv, hide_index=True, use_container_width=True, height=400)
