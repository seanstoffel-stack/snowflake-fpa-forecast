"""Operations > Payables & P2P: three-way match, duplicates, AI invoice capture, agent-drafted accruals, process mining."""
import altair as alt
import streamlit as st

import theme as T


_MONEY = set()


def money(label, unit="$K"):
    """Money column shown in $K: the column is registered here and kdf() divides it by 1,000."""
    _MONEY.add(label)
    return T.money_column(label)


def kdf(df, **kw):
    return st.dataframe(T.to_k(df, [c for c in df.columns if c in _MONEY]), **kw)

T.page_header("Payables & procure-to-pay", "Operations", "Invoices through January 31, 2027")
m = T.run_query("SELECT invoice_id, vendor_name, vendor_invoice_no, po_id, invoice_date, amount_usd, invoice_qty, qty_received, "
                "invoice_price, po_price, match_status, amount_at_risk_usd FROM FPA_LAB.OPS.V_AP_THREE_WAY_MATCH ORDER BY invoice_id")
if m.empty:
    T.empty_state("Payables data is not loaded yet. Run the operations build (files 20 to 24).")
    st.stop()
dup = T.run_query("SELECT original_invoice_id, suspect_invoice_id, vendor_id, amount_usd, original_no, suspect_no, original_date, suspect_date, rule "
                    "FROM FPA_LAB.OPS.V_AP_DUPLICATES")
jep = T.run_query("SELECT proposal_id, je_type, debit_account_id, credit_account_id, dept_id, amount_usd, memo, prepared_by, status, decided_by, decision_note "
                  "FROM FPA_LAB.OPS.JE_PROPOSED ORDER BY proposal_id")
k = T.run_query("SELECT avg_req_to_pay_days, touchless_rate FROM FPA_LAB.OPS.V_P2P_KPIS")
exc = m[m["MATCH_STATUS"].isin(["QTY_MISMATCH", "PRICE_VARIANCE", "NO_RECEIPT"])]
T.kpi_tiles([
    {"label": "Invoices matched first pass", "value": T.fmt_pct((m["MATCH_STATUS"] == "MATCHED").mean(), 0), "delta": "%d invoices" % len(m), "good": True},
    {"label": "Match exceptions", "value": T.fmt_count(len(exc)), "delta": T.fmt_num(exc["AMOUNT_USD"].sum(), "$K") + " on hold", "good": False},
    {"label": "Duplicate invoices caught", "value": T.fmt_count(len(dup)), "delta": T.fmt_num(dup["AMOUNT_USD"].sum() if not dup.empty else 0, "$K") + " not paid twice", "good": True},
    {"label": "Requisition to pay", "value": ("%.1f days" % k.iloc[0]["AVG_REQ_TO_PAY_DAYS"]) if not k.empty else "–", "delta": "average, paid cases"},
    {"label": "Touchless rate", "value": T.fmt_pct(k.iloc[0]["TOUCHLESS_RATE"], 0) if not k.empty else "–", "delta": "paid with no exception"},
])

c1, c2 = st.columns([2, 3])
with c1:
    T.card_title("Three-way match results")
    agg = m.groupby("MATCH_STATUS", as_index=False).agg(invoices=("INVOICE_ID", "count"), amount=("AMOUNT_USD", "sum")); agg["amount"] = agg["amount"] / 1000.0
    pie = alt.Chart(agg).mark_arc(innerRadius=55).encode(
        theta="invoices:Q", color=alt.Color("MATCH_STATUS:N", scale=alt.Scale(range=T.PALETTE), title=None),
        tooltip=[alt.Tooltip("MATCH_STATUS:N", title="Status"), alt.Tooltip("invoices:Q", title="Invoices"), alt.Tooltip("amount:Q", title="Amount ($K)", format="$,.0f")])
    T.show_chart(pie, 250)
with c2:
    T.card_title("Exceptions on hold")
    kdf(exc.rename(columns={"INVOICE_ID": "Invoice", "VENDOR_NAME": "Vendor", "VENDOR_INVOICE_NO": "Vendor inv #", "PO_ID": "PO",
                                     "INVOICE_DATE": "Date", "AMOUNT_USD": "Amount", "INVOICE_QTY": "Inv qty", "QTY_RECEIVED": "Received",
                                     "INVOICE_PRICE": "Inv price", "PO_PRICE": "PO price", "MATCH_STATUS": "Exception", "AMOUNT_AT_RISK_USD": "At risk"}),
                 hide_index=True, use_container_width=True, height=250,
                 column_config={"Amount": money("Amount"), "At risk": money("At risk")})

T.card_title("Duplicate invoice detection")
kdf(dup.rename(columns={"ORIGINAL_INVOICE_ID": "Original", "SUSPECT_INVOICE_ID": "Suspect", "VENDOR_ID": "Vendor", "AMOUNT_USD": "Amount",
                                 "ORIGINAL_NO": "Original #", "SUSPECT_NO": "Suspect #", "ORIGINAL_DATE": "Original date", "SUSPECT_DATE": "Suspect date", "RULE": "Rule"}),
             hide_index=True, use_container_width=True, column_config={"Amount": money("Amount")})

c3, c4 = st.columns(2)
with c3:
    T.card_title("AI invoice capture (AI_EXTRACT) tied to the ERP")
    x = T.run_query("SELECT invoice_id, extracted_vendor, extracted_invoice_no, extracted_total_usd, erp_amount_usd, total_ties FROM FPA_LAB.OPS.V_AP_EXTRACT_TIEOUT ORDER BY invoice_id")
    kdf(x.rename(columns={"INVOICE_ID": "Invoice", "EXTRACTED_VENDOR": "Vendor (read)", "EXTRACTED_INVOICE_NO": "Inv # (read)",
                                   "EXTRACTED_TOTAL_USD": "Total (read)", "ERP_AMOUNT_USD": "ERP amount", "TOTAL_TIES": "Ties"}),
                 hide_index=True, use_container_width=True, height=280,
                 column_config={"Total (read)": money("Total (read)"), "ERP amount": money("ERP amount")})
with c4:
    T.card_title("Process mining: where invoices wait")
    b = T.run_query("SELECT step, cases, avg_wait_days, median_wait_days FROM FPA_LAB.OPS.V_P2P_BOTTLENECKS ORDER BY avg_wait_days DESC LIMIT 8")
    if not b.empty:
        ch = alt.Chart(b).mark_bar(color=T.AMBER).encode(
            y=alt.Y("STEP:N", sort="-x", title=None), x=alt.X("AVG_WAIT_DAYS:Q", title="Average wait (days)"),
            tooltip=[alt.Tooltip("STEP:N", title="Step"), alt.Tooltip("CASES:Q", title="Cases"), alt.Tooltip("MEDIAN_WAIT_DAYS:Q", title="Median days")])
        T.show_chart(ch, 280)

T.card_title("Agent-drafted accruals awaiting the controller")
if jep.empty:
    T.empty_state("No proposed entries yet.")
else:
    kdf(jep.rename(columns={"PROPOSAL_ID": "Proposal", "JE_TYPE": "Type", "DEBIT_ACCOUNT_ID": "Dr", "CREDIT_ACCOUNT_ID": "Cr", "DEPT_ID": "Dept",
                                     "AMOUNT_USD": "Amount", "MEMO": "Memo (AI)", "PREPARED_BY": "Prepared by", "STATUS": "Status",
                                     "DECIDED_BY": "Decided by", "DECISION_NOTE": "Note"}),
                 hide_index=True, use_container_width=True, column_config={"Amount": money("Amount")})
    T.note("Amounts come from receipts x PO price; the model writes only the memo. Entries stay PROPOSED until a user with the controller "
           "role approves them, the preparer can never approve their own entry, and nothing posts to the ledger from this app.")
