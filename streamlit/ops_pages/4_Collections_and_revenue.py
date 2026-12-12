"""Operations > Collections & revenue: AR aging, prioritized worklist, AI dunning drafts, capacity drawdown (ASC 606)."""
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

T.page_header("Collections & revenue", "Operations", "Receivables as of January 31, 2027")
a = T.run_query("SELECT ar_invoice_id, customer_id, billing_type, due_date, open_usd, days_past_due, aging_bucket FROM FPA_LAB.OPS.V_AR_AGING")
if a.empty:
    T.empty_state("Receivables data is not loaded yet. Run the operations build (files 20 to 24).")
    st.stop()
p = T.run_query("SELECT ar_invoice_id, customer_id, size_tier, aging_bucket, days_past_due, open_usd, months_to_renewal, priority_score, next_action "
                "FROM FPA_LAB.OPS.V_COLLECTIONS_PRIORITY ORDER BY priority_score DESC")
d = T.run_query("SELECT ar_invoice_id, customer_id, open_usd, days_past_due, priority_score, draft_text, status FROM FPA_LAB.OPS.DUNNING_DRAFTS ORDER BY priority_score DESC")
cap = T.run_query("SELECT customer_id, remaining_commit_usd, months_to_renewal, avg_monthly_consumption_usd, expected_unused_capacity_usd, expected_overage_usd "
                  "FROM FPA_LAB.OPS.V_CAPACITY_DRAWDOWN ORDER BY expected_unused_capacity_usd DESC")
past = a[a["DAYS_PAST_DUE"] > 0]
T.kpi_tiles([
    {"label": "Open receivables", "value": T.fmt_num(a["OPEN_USD"].sum(), "$K"), "delta": "%d invoices" % len(a)},
    {"label": "Past due", "value": T.fmt_pct(past["OPEN_USD"].sum() / a["OPEN_USD"].sum(), 0), "delta": T.fmt_num(past["OPEN_USD"].sum(), "$K"), "good": False},
    {"label": "Over 90 days", "value": T.fmt_num(a.loc[a["AGING_BUCKET"] == "90+", "OPEN_USD"].sum(), "$K"), "delta": "%d invoices" % (a["AGING_BUCKET"] == "90+").sum(), "good": False},
    {"label": "Dunning drafts to review", "value": T.fmt_count(len(d)), "delta": "drafts only, never sent"},
    {"label": "Expected unused capacity", "value": T.fmt_num(cap["EXPECTED_UNUSED_CAPACITY_USD"].sum() if not cap.empty else 0, "$K"), "delta": "at renewal, current run-rate"},
])

order = ["Current", "1-30", "31-60", "61-90", "90+"]
c1, c2 = st.columns([2, 3])
with c1:
    T.card_title("AR aging")
    ag = a.groupby("AGING_BUCKET", as_index=False)["OPEN_USD"].sum(); ag["OPEN_USD"] = ag["OPEN_USD"] / 1000.0
    ch = alt.Chart(ag).mark_bar().encode(
        x=alt.X("AGING_BUCKET:N", sort=order, title="Days past due"), y=alt.Y("OPEN_USD:Q", title="Open ($K)", axis=alt.Axis(format="$,.0f")),
        color=alt.Color("AGING_BUCKET:N", sort=order, scale=alt.Scale(domain=order, range=[T.GREEN, T.SKY, T.BLUE, T.AMBER, T.RED]), legend=None),
        tooltip=[alt.Tooltip("AGING_BUCKET:N", title="Bucket"), alt.Tooltip("OPEN_USD:Q", title="Open ($K)", format="$,.0f")])
    T.show_chart(ch, 260)
with c2:
    T.card_title("Collections worklist (priority score 0-100)")
    kdf(p.rename(columns={"AR_INVOICE_ID": "Invoice", "CUSTOMER_ID": "Customer", "SIZE_TIER": "Tier", "AGING_BUCKET": "Bucket",
                                   "DAYS_PAST_DUE": "Days late", "OPEN_USD": "Open", "MONTHS_TO_RENEWAL": "Renewal (mo)",
                                   "PRIORITY_SCORE": "Score", "NEXT_ACTION": "Next action"}),
                 hide_index=True, use_container_width=True, height=260,
                 column_config={"Open": money("Open"),
                                "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f")})
T.note("Score = lateness (40) + open amount (30) + renewal within 6 months (15) + partial-payment history (15).")

T.card_title("Agent-drafted dunning emails (review before anyone sends)")
for _, r in d.iterrows():
    with st.expander("%s · %s · %s open · %d days late" % (r["AR_INVOICE_ID"], r["CUSTOMER_ID"], T.fmt_num(r["OPEN_USD"]), r["DAYS_PAST_DUE"])):
        st.text(r["DRAFT_TEXT"])
        st.caption("Status: %s. There is no email integration in this project." % r["STATUS"])

T.card_title("Capacity drawdown and expected unused capacity (ASC 606)")
kdf(cap.head(25).rename(columns={"CUSTOMER_ID": "Customer", "REMAINING_COMMIT_USD": "Remaining commit", "MONTHS_TO_RENEWAL": "Months to renewal",
                                          "AVG_MONTHLY_CONSUMPTION_USD": "Avg monthly use", "EXPECTED_UNUSED_CAPACITY_USD": "Expected unused",
                                          "EXPECTED_OVERAGE_USD": "Expected overage"}),
             hide_index=True, use_container_width=True, height=300,
             column_config={c: money(c) for c in ["Remaining commit", "Avg monthly use", "Expected unused", "Expected overage"]})
T.note("Revenue is recognized as credits are consumed, not ratably. Prepaid capacity is a contract liability (deferred revenue). "
       "Capacity expected to go unused at renewal is a renewal-risk and breakage signal for the revenue team, not a booking.")
