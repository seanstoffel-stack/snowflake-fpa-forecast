"""Accounting > Subledgers: revenue recognition (deferred revenue rollforward), leases, prepaids, tax, treasury and consolidation."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Revenue, leases, tax, treasury & consolidation", show_compare=False)
rng = [f["start"], f["end"]]
t = st.tabs(["Revenue recognition", "Leases & prepaids", "Tax", "Treasury", "Consolidation"])
with t[0]:
    d = T.run_query("SELECT * FROM FPA_LAB.ACCT.DEFERRED_REVENUE_ROLLFORWARD WHERE period BETWEEN ? AND ? ORDER BY period", rng)
    gl = T.run_query("SELECT period, SUM(amount_usd) gl FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id IN ('4000','4010','4020','4030') AND period BETWEEN ? AND ? GROUP BY 1", rng)
    if not d.empty:
        diff = d["PRODUCT_REVENUE_USD"].sum() - (gl["GL"].sum() if not gl.empty else 0)
        T.kpi_tiles([{"label": "Billings (capacity)", "value": T.fmt_num(d["BILLINGS_CAPACITY_USD"].sum(), "$K")},
                     {"label": "Recognized from deferred", "value": T.fmt_num(d["RECOGNIZED_FROM_DEFERRED_USD"].sum(), "$K")},
                     {"label": "Closing deferred revenue", "value": T.fmt_num(d["CLOSING_USD"].iloc[-1], "$K")},
                     {"label": "Product revenue vs GL", "value": T.fmt_num(diff, "$", 2), "good": abs(diff) < 5}])
        m = d.melt("PERIOD", ["OPENING_USD", "CLOSING_USD"])
        T.show_chart(alt.Chart(m).mark_line().encode(x=alt.X("PERIOD:T", title=None), y=alt.Y("value:Q", title="USD", axis=alt.Axis(format="$,.0f")), color=alt.Color("variable:N", title=None)), 220)
        st.dataframe(d, hide_index=True, use_container_width=True, height=260)
with t[1]:
    ls = T.run_query("SELECT l.*, s.period, s.payment_usd, s.interest_usd, s.principal_usd, s.liability_end_usd, s.rou_end_usd, s.lease_cost_usd FROM FPA_LAB.ACCT.LEASES l JOIN FPA_LAB.ACCT.LEASE_SCHEDULE s ON s.lease_id = l.lease_id WHERE s.period = ?", [f["end"]])
    st.dataframe(ls, hide_index=True, use_container_width=True)
    pp = T.run_query("SELECT * FROM FPA_LAB.ACCT.PREPAIDS ORDER BY start_period")
    if not pp.empty:
        end = pd.Timestamp(f["end"]); sp = pd.to_datetime(pp["START_PERIOD"])
        used = ((end.year - sp.dt.year) * 12 + end.month - sp.dt.month + 1).clip(lower=0).clip(upper=pp["AMORT_MONTHS"])
        pp["AMORTIZED_USD"] = (pp["TOTAL_USD"] / pp["AMORT_MONTHS"] * used).round(2); pp["REMAINING_USD"] = pp["TOTAL_USD"] - pp["AMORTIZED_USD"]
        T.card_title("Prepaids amortization at %s" % f["end"][:7])
        st.dataframe(pp, hide_index=True, use_container_width=True, column_config=U.fmt_df(pp, ["TOTAL_USD", "AMORTIZED_USD", "REMAINING_USD"]))
with t[2]:
    tx = T.run_query("SELECT * FROM FPA_LAB.ACCT.INDIRECT_TAX WHERE period BETWEEN ? AND ?", rng)
    prov = T.run_query("SELECT period, SUM(amount_usd) provision_usd FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id = '7500' AND period BETWEEN ? AND ? GROUP BY 1 ORDER BY 1", rng)
    if not tx.empty:
        g = tx.groupby(["JURISDICTION", "TAX_TYPE"])[["TAXABLE_SALES_USD", "TAX_COLLECTED_USD", "TAX_REMITTED_USD"]].sum().reset_index()
        g["UNREMITTED_USD"] = g["TAX_COLLECTED_USD"] - g["TAX_REMITTED_USD"]
        T.kpi_tiles([{"label": "Income tax provision (GL 7500)", "value": T.fmt_num(prov["PROVISION_USD"].sum() if not prov.empty else 0, "$K")},
                     {"label": "Indirect tax collected", "value": T.fmt_num(g["TAX_COLLECTED_USD"].sum(), "$K")},
                     {"label": "Filings open", "value": T.fmt_count((tx["FILING_STATUS"] != "FILED").sum())}])
        st.dataframe(g, hide_index=True, use_container_width=True, column_config=U.fmt_df(g, ["TAXABLE_SALES_USD", "TAX_COLLECTED_USD", "TAX_REMITTED_USD", "UNREMITTED_USD"]))
with t[3]:
    bb = T.run_query("SELECT b.period, a.bank_name, a.entity_id, a.currency, b.balance_local, b.balance_usd FROM FPA_LAB.ACCT.BANK_BALANCES b JOIN FPA_LAB.ACCT.BANK_ACCOUNTS a ON a.bank_account_id = b.bank_account_id WHERE b.period = (SELECT MAX(period) FROM FPA_LAB.ACCT.BANK_BALANCES WHERE period <= ?)", [f["end"]])
    inv = T.run_query("SELECT * FROM FPA_LAB.ACCT.INVESTMENTS")
    cf = T.run_query("SELECT * FROM FPA_LAB.ACCT.CASH_FORECAST_13W ORDER BY week_start")
    T.kpi_tiles([{"label": "Cash (bank)", "value": T.fmt_num(bb["BALANCE_USD"].sum() if not bb.empty else 0, "$K")},
                 {"label": "Investments (cost)", "value": T.fmt_num(inv["COST_USD"].sum() if not inv.empty else 0, "$K")},
                 {"label": "13-week net flow", "value": T.fmt_num(cf["AMOUNT_USD"].sum() if not cf.empty else 0, "$K")}])
    c1, c2 = st.columns(2)
    with c1: T.card_title("Cash by bank and entity"); st.dataframe(bb, hide_index=True, use_container_width=True, column_config=U.fmt_df(bb, ["BALANCE_USD"]))
    with c2:
        T.card_title("13-week cash forecast")
        if not cf.empty: T.show_chart(alt.Chart(cf).mark_bar().encode(x=alt.X("WEEK_START:T", title=None), y=alt.Y("sum(AMOUNT_USD):Q", title="USD", axis=alt.Axis(format="$,.0f")), color=alt.Color("CATEGORY:N", title=None)), 240)
    fx = T.run_query("SELECT * FROM FPA_LAB.ACCT.FX_RATES WHERE period = ?", [f["end"]])
    st.dataframe(inv, hide_index=True, use_container_width=True); st.dataframe(fx, hide_index=True)
with t[4]:
    w, p = U.gl_where(f)
    c = T.run_query(f"SELECT d.entity_id, e.entity_name, e.functional_ccy, a.statement_line, SUM(d.amount_usd) amount_usd FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ENTITIES e ON e.entity_id = d.entity_id JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id WHERE {w} GROUP BY 1, 2, 3, 4", p)
    if not c.empty:
        pv = c.pivot_table(index="STATEMENT_LINE", columns="ENTITY_ID", values="AMOUNT_USD", aggfunc="sum").fillna(0)
        pv["Consolidated"] = pv.sum(axis=1)
        st.dataframe((pv / 1e3).round(0), use_container_width=True, column_config={k: st.column_config.NumberColumn(k, format="localized") for k in pv.columns})
        T.note("Amounts in $K, USD reporting currency. Intercompany matching and eliminations are on Accounting > Reconciliations (OPS intercompany).")
