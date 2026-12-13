"""Accounting > Subledgers: revenue recognition (deferred revenue rollforward), leases, prepaids, tax, treasury and consolidation."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Revenue, leases, tax, treasury & consolidation", show_compare=False)
rng = [f["start"], f["end"]]
t = st.tabs(["Revenue recognition", "RPO rollforward", "Leases & prepaids", "Tax", "Treasury", "Consolidation"])
with t[0]:
    d = T.run_query("SELECT period, opening_usd, billings_capacity_usd, adjustments_usd, recognized_from_deferred_usd, closing_usd, overage_billed_in_arrears_usd, on_demand_revenue_usd, product_revenue_usd FROM FPA_LAB.ACCT.DEFERRED_REVENUE_ROLLFORWARD WHERE period BETWEEN ? AND ? ORDER BY period", rng)
    gl = T.run_query("SELECT period, SUM(amount_usd) gl FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id IN ('4000','4010','4020','4030') AND period BETWEEN ? AND ? GROUP BY 1", rng)
    if not d.empty:
        diff = d["PRODUCT_REVENUE_USD"].sum() - (gl["GL"].sum() if not gl.empty else 0)
        T.kpi_tiles([{"label": "Billings (capacity)", "value": T.fmt_num(d["BILLINGS_CAPACITY_USD"].sum(), "$K")},
                     {"label": "Recognized from deferred", "value": T.fmt_num(d["RECOGNIZED_FROM_DEFERRED_USD"].sum(), "$K")},
                     {"label": "Closing deferred revenue", "value": T.fmt_num(d["CLOSING_USD"].iloc[-1], "$K")},
                     {"label": "Product revenue vs GL", "value": T.fmt_num(diff, "$K", 3), "good": abs(diff) < 5},
                     {"label": "Closing vs billing snapshot", "value": T.fmt_num(d["CLOSING_USD"].iloc[-1] - float(T.run_query("SELECT SUM(prepaid_balance_usd) AS x FROM FPA_LAB.CORE.FCT_CAPACITY_BALANCES")["X"].iloc[0]), "$K", 3) if str(d["PERIOD"].iloc[-1])[:7] == "2027-01" else "n/a", "delta": "Jan 2027 ties to the snapshot"}])
        m = d.melt("PERIOD", ["OPENING_USD", "CLOSING_USD"])
        T.show_chart(alt.Chart(m.assign(value=m["value"] / 1e3)).mark_line().encode(x=alt.X("PERIOD:T", title=None), y=alt.Y("value:Q", title="$K", axis=alt.Axis(format="$,.0f")), color=alt.Color("variable:N", title=None)), 220)
        U.table(d, hide_index=True, use_container_width=True, height=260)
with t[1]:
    r = T.run_query("SELECT period, opening_rpo_usd, new_bookings_usd, consumed_usd, adjustments_usd, closing_rpo_usd, crpo_usd FROM FPA_LAB.ACCT.RPO_ROLLFORWARD WHERE period BETWEEN ? AND ? ORDER BY period", rng)
    snap = T.run_query("SELECT SUM(prepaid_balance_usd) AS d, SUM(remaining_commit_usd) AS r FROM FPA_LAB.CORE.FCT_CAPACITY_BALANCES")
    if not r.empty:
        last = r.iloc[-1]
        T.kpi_tiles([{"label": "Closing RPO", "value": T.fmt_num(last["CLOSING_RPO_USD"], "$K")}, {"label": "Current RPO", "value": T.fmt_num(last["CRPO_USD"], "$K"), "delta": "%s of RPO" % T.fmt_pct(last["CRPO_USD"] / last["CLOSING_RPO_USD"], 0)},
                     {"label": "New bookings (selected period)", "value": T.fmt_num(r["NEW_BOOKINGS_USD"].sum(), "$K")}, {"label": "Consumed (selected period)", "value": T.fmt_num(r["CONSUMED_USD"].sum(), "$K")},
                     {"label": "RPO vs billing snapshot", "value": T.fmt_num(last["CLOSING_RPO_USD"] - snap["R"].iloc[0], "$K", 3) if str(last["PERIOD"])[:7] == "2027-01" else "Not available (selected period ends before Jan 2027)"}])
        m = r.melt("PERIOD", ["CLOSING_RPO_USD", "CRPO_USD"]); m["VALUE"] = m["value"] / 1e3
        T.show_chart(alt.Chart(m).mark_line(strokeWidth=2).encode(x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")), y=alt.Y("VALUE:Q", title="$K", axis=alt.Axis(format="$,.0f")), color=alt.Color("variable:N", title=None)), 240)
        U.table(r, hide_index=True, use_container_width=True, height=280, column_config=U.fmt_df(r, [c for c in r.columns if c.endswith("_USD")]))
        T.note("Opening + new bookings - consumption + adjustments (expansions, amendments, rollover, expiries) = closing. January 2027 closes at the billing-system snapshot (CORE.V_RPO_SNAPSHOT); deferred revenue on the previous tab closes at the snapshot prepaid balance. Current RPO uses the snapshot ratio in every month.")
with t[2]:
    ls = T.run_query("SELECT l.lease_id, l.entity_id, l.location, l.commencement_date, l.term_months, l.monthly_payment_usd, l.discount_rate, l.classification, s.period, s.payment_usd, s.interest_usd, s.principal_usd, s.liability_end_usd, s.rou_end_usd, s.lease_cost_usd FROM FPA_LAB.ACCT.LEASES l JOIN FPA_LAB.ACCT.LEASE_SCHEDULE s ON s.lease_id = l.lease_id WHERE s.period = ?", [f["end"]])
    U.table(ls, hide_index=True, use_container_width=True)
    pp = T.run_query("SELECT prepaid_id, description, account_id, dept_id, start_period, amort_months, total_usd FROM FPA_LAB.ACCT.PREPAIDS ORDER BY start_period")
    if not pp.empty:
        end = pd.Timestamp(f["end"]); sp = pd.to_datetime(pp["START_PERIOD"])
        used = ((end.year - sp.dt.year) * 12 + end.month - sp.dt.month + 1).clip(lower=0).clip(upper=pp["AMORT_MONTHS"])
        pp["AMORTIZED_USD"] = (pp["TOTAL_USD"] / pp["AMORT_MONTHS"] * used).round(2); pp["REMAINING_USD"] = pp["TOTAL_USD"] - pp["AMORTIZED_USD"]
        T.card_title("Prepaids amortization at %s" % f["end"][:7])
        U.table(pp, hide_index=True, use_container_width=True, column_config=U.fmt_df(pp, ["TOTAL_USD", "AMORTIZED_USD", "REMAINING_USD"]))
with t[3]:
    tx = T.run_query("SELECT jurisdiction, tax_type, taxable_sales_usd, tax_collected_usd, tax_remitted_usd, filing_status FROM FPA_LAB.ACCT.INDIRECT_TAX WHERE period BETWEEN ? AND ?", rng)
    prov = T.run_query("SELECT period, SUM(amount_usd) provision_usd FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id = '7500' AND period BETWEEN ? AND ? GROUP BY 1 ORDER BY 1", rng)
    if not tx.empty:
        g = tx.groupby(["JURISDICTION", "TAX_TYPE"])[["TAXABLE_SALES_USD", "TAX_COLLECTED_USD", "TAX_REMITTED_USD"]].sum().reset_index()
        g["UNREMITTED_USD"] = g["TAX_COLLECTED_USD"] - g["TAX_REMITTED_USD"]
        T.kpi_tiles([{"label": "Income tax provision (GL 7500)", "value": T.fmt_num(prov["PROVISION_USD"].sum() if not prov.empty else 0, "$K")},
                     {"label": "Indirect tax collected", "value": T.fmt_num(g["TAX_COLLECTED_USD"].sum(), "$K")},
                     {"label": "Filings open", "value": T.fmt_count((tx["FILING_STATUS"] != "FILED").sum())}])
        U.table(g, hide_index=True, use_container_width=True, column_config=U.fmt_df(g, ["TAXABLE_SALES_USD", "TAX_COLLECTED_USD", "TAX_REMITTED_USD", "UNREMITTED_USD"]))
with t[4]:
    bb = T.run_query("SELECT b.period, a.bank_name, a.entity_id, a.currency, b.balance_local, b.balance_usd FROM FPA_LAB.ACCT.BANK_BALANCES b JOIN FPA_LAB.ACCT.BANK_ACCOUNTS a ON a.bank_account_id = b.bank_account_id WHERE b.period = (SELECT MAX(period) FROM FPA_LAB.ACCT.BANK_BALANCES WHERE period <= ?)", [f["end"]])
    inv = T.run_query("SELECT security_id, description, asset_type, purchase_date, maturity_date, par_usd, cost_usd, yield, entity_id FROM FPA_LAB.ACCT.INVESTMENTS")
    cf = T.run_query("SELECT week_start, category, amount_usd FROM FPA_LAB.ACCT.CASH_FORECAST_13W ORDER BY week_start")
    T.kpi_tiles([{"label": "Cash (bank)", "value": T.fmt_num(bb["BALANCE_USD"].sum() if not bb.empty else 0, "$K")},
                 {"label": "Investments (cost)", "value": T.fmt_num(inv["COST_USD"].sum() if not inv.empty else 0, "$K")},
                 {"label": "13-week net flow", "value": T.fmt_num(cf["AMOUNT_USD"].sum() if not cf.empty else 0, "$K")}])
    c1, c2 = st.columns(2)
    with c1: T.card_title("Cash by bank and entity"); U.table(bb, hide_index=True, use_container_width=True, column_config=U.fmt_df(bb, ["BALANCE_USD"]))
    with c2:
        T.card_title("13-week cash forecast")
        if not cf.empty: T.show_chart(alt.Chart(cf.assign(AMOUNT_USD=cf["AMOUNT_USD"] / 1000.0)).mark_bar().encode(x=alt.X("WEEK_START:T", title=None), y=alt.Y("sum(AMOUNT_USD):Q", title="$K", axis=alt.Axis(format="$,.0f")), color=alt.Color("CATEGORY:N", title=None)), 240)
    fx = T.run_query("SELECT period, currency, usd_per_unit FROM FPA_LAB.ACCT.FX_RATES WHERE period = ?", [f["end"]])
    U.table(inv, hide_index=True, use_container_width=True); U.table(fx, hide_index=True)
with t[5]:
    w, p = U.gl_where(f)
    c = T.run_query(f"SELECT d.entity_id, e.entity_name, e.functional_ccy, a.statement_line, SUM(d.amount_usd) amount_usd FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ENTITIES e ON e.entity_id = d.entity_id JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id WHERE {w} GROUP BY 1, 2, 3, 4", p)
    if not c.empty:
        pv = c.pivot_table(index="STATEMENT_LINE", columns="ENTITY_ID", values="AMOUNT_USD", aggfunc="sum").fillna(0)
        pv["Consolidated"] = pv.sum(axis=1)
        U.table((pv / 1e3).round(0), use_container_width=True, column_config={k: st.column_config.NumberColumn(k, format="localized") for k in pv.columns})
        T.note("Amounts in $K, USD reporting currency. Intercompany matching and eliminations are on Accounting > Reconciliations (OPS intercompany).")
