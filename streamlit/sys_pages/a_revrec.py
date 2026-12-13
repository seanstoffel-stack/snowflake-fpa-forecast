"""Accounting > Revenue recognition: deferred revenue rollforward (capacity billings in, consumption out) and the RPO rollforward."""
import altair as alt
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Revenue recognition", show_compare=False)
rng = [f["start"], f["end"]]
T.note("Customers prepay for capacity, which is billed into deferred revenue. Revenue is recognized as they consume credits, plus on-demand usage billed in arrears. "
       "Remaining performance obligations (RPO) are the committed contract value not yet consumed; current RPO is the part expected in the next 12 months.")
t = st.tabs(["Deferred revenue", "Remaining performance obligations (RPO)"])
with t[0]:
    d = T.run_query("SELECT period, opening_usd, billings_capacity_usd, adjustments_usd, recognized_from_deferred_usd, closing_usd, overage_billed_in_arrears_usd, on_demand_revenue_usd, product_revenue_usd FROM FPA_LAB.ACCT.DEFERRED_REVENUE_ROLLFORWARD WHERE period BETWEEN ? AND ? ORDER BY period", rng)
    gl = T.run_query("SELECT period, SUM(amount_usd) AS gl FROM FPA_LAB.ACCT.GL_DETAIL WHERE account_id IN ('4000','4010','4020','4030') AND period BETWEEN ? AND ? GROUP BY 1", rng)
    if d.empty:
        T.empty_state()
    else:
        diff = d["PRODUCT_REVENUE_USD"].sum() - (gl["GL"].sum() if not gl.empty else 0)
        snap = T.run_query("SELECT SUM(prepaid_balance_usd) AS x FROM FPA_LAB.CORE.FCT_CAPACITY_BALANCES")
        last_is_jan27 = str(d["PERIOD"].iloc[-1])[:7] == "2027-01"
        T.kpi_tiles([{"label": "Capacity billed", "value": T.fmt_num(d["BILLINGS_CAPACITY_USD"].sum(), "$K")},
                     {"label": "Recognized from deferred", "value": T.fmt_num(d["RECOGNIZED_FROM_DEFERRED_USD"].sum(), "$K")},
                     {"label": "Closing deferred revenue", "value": T.fmt_num(d["CLOSING_USD"].iloc[-1], "$K")},
                     {"label": "Product revenue vs GL", "value": T.fmt_num(diff, "$K", 3), "delta": "ties" if abs(diff) < 5 else "check", "good": abs(diff) < 5},
                     {"label": "Closing vs billing system", "value": T.fmt_num(d["CLOSING_USD"].iloc[-1] - float(snap["X"].iloc[0]), "$K", 3) if last_is_jan27 and not snap.empty else "n/a",
                      "delta": "Jan 2027 ties to the snapshot"}])
        T.card_title("Deferred revenue balance, $K")
        m = d.melt("PERIOD", ["CLOSING_USD"]); m["Value"] = m["value"] / 1e3
        T.show_chart(alt.Chart(m).mark_area(opacity=.35, line=True).encode(x=alt.X("PERIOD:T", title=None, axis=T.month_axis()), y=alt.Y("Value:Q", title="$K", axis=alt.Axis(format="$,.0f")),
                                                                         tooltip=[alt.Tooltip("PERIOD:T", format="%b %Y"), alt.Tooltip("Value:Q", format="$,.0f")]), 220)
        show = d.rename(columns={"PERIOD": "Month", "OPENING_USD": "Opening", "BILLINGS_CAPACITY_USD": "Capacity billed", "ADJUSTMENTS_USD": "Adjustments",
                                 "RECOGNIZED_FROM_DEFERRED_USD": "Recognized", "CLOSING_USD": "Closing", "OVERAGE_BILLED_IN_ARREARS_USD": "Overage billed in arrears",
                                 "ON_DEMAND_REVENUE_USD": "On-demand revenue", "PRODUCT_REVENUE_USD": "Product revenue"})
        T.card_title("Rollforward: opening + billed + adjustments - recognized = closing")
        U.table(show, hide_index=True, use_container_width=True, height=300, column_config=U.fmt_df(show, [c for c in show.columns if c != "Month"]))
with t[1]:
    r = T.run_query("SELECT period, opening_rpo_usd, new_bookings_usd, consumed_usd, adjustments_usd, closing_rpo_usd, crpo_usd FROM FPA_LAB.ACCT.RPO_ROLLFORWARD WHERE period BETWEEN ? AND ? ORDER BY period", rng)
    snap = T.run_query("SELECT SUM(prepaid_balance_usd) AS d, SUM(remaining_commit_usd) AS r FROM FPA_LAB.CORE.FCT_CAPACITY_BALANCES")
    if r.empty:
        T.empty_state()
    else:
        last = r.iloc[-1]
        T.kpi_tiles([{"label": "Closing RPO", "value": T.fmt_num(last["CLOSING_RPO_USD"], "$K")},
                     {"label": "Current RPO (next 12 months)", "value": T.fmt_num(last["CRPO_USD"], "$K"), "delta": "%s of RPO" % T.fmt_pct(last["CRPO_USD"] / last["CLOSING_RPO_USD"], 0)},
                     {"label": "New bookings", "value": T.fmt_num(r["NEW_BOOKINGS_USD"].sum(), "$K")},
                     {"label": "Consumed", "value": T.fmt_num(r["CONSUMED_USD"].sum(), "$K")},
                     {"label": "RPO vs billing system", "value": T.fmt_num(last["CLOSING_RPO_USD"] - snap["R"].iloc[0], "$K", 3) if str(last["PERIOD"])[:7] == "2027-01" and not snap.empty else "n/a",
                      "delta": "Jan 2027 ties to the snapshot"}])
        T.card_title("RPO and current RPO, $K")
        m = r.melt("PERIOD", ["CLOSING_RPO_USD", "CRPO_USD"]); m["Value"] = m["value"] / 1e3
        m["Series"] = m["variable"].map({"CLOSING_RPO_USD": "RPO", "CRPO_USD": "Current RPO"})
        T.show_chart(alt.Chart(m).mark_line(strokeWidth=2).encode(x=alt.X("PERIOD:T", title=None, axis=T.month_axis()), y=alt.Y("Value:Q", title="$K", axis=alt.Axis(format="$,.0f")),
                                                                 color=alt.Color("Series:N", title=None, scale=alt.Scale(range=T.PALETTE)),
                                                                 tooltip=["Series", alt.Tooltip("PERIOD:T", format="%b %Y"), alt.Tooltip("Value:Q", format="$,.0f")]), 240, legend_symbol="stroke")
        show = r.rename(columns={"PERIOD": "Month", "OPENING_RPO_USD": "Opening RPO", "NEW_BOOKINGS_USD": "New bookings", "CONSUMED_USD": "Consumed",
                                 "ADJUSTMENTS_USD": "Adjustments", "CLOSING_RPO_USD": "Closing RPO", "CRPO_USD": "Current RPO"})
        U.table(show, hide_index=True, use_container_width=True, height=300, column_config=U.fmt_df(show, [c for c in show.columns if c != "Month"]))
        T.note("Opening + new bookings - consumption + adjustments (expansions, amendments, rollover, expiries) = closing. January 2027 closes at the billing-system snapshot "
               "(CORE.V_RPO_SNAPSHOT); deferred revenue closes at the snapshot prepaid balance. Current RPO uses the snapshot ratio in every month.")
