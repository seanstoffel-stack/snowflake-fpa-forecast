"""Accounting > Leases & prepaids: ASC 842 operating leases (liability, right-of-use asset, maturity) and prepaid amortization."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Leases & prepaids", show_compare=False)
end = f["end"]
T.note("Each office lease is an operating lease under ASC 842. At the start, the lease liability is the present value of the remaining rent at the discount rate, "
       "and the right-of-use (ROU) asset starts at the same amount. Each month the rent payment splits into interest and principal, the ROU asset is amortized, "
       "and rent expense stays flat (straight-line). Balances below are as of %s." % end[:7])
ls = T.run_query("SELECT l.lease_id, l.entity_id, l.location, l.commencement_date, l.term_months, l.monthly_payment_usd, l.discount_rate, l.classification, "
                 "s.period, s.payment_usd, s.interest_usd, s.principal_usd, s.liability_end_usd, s.rou_end_usd, s.lease_cost_usd "
                 "FROM FPA_LAB.ACCT.LEASES l JOIN FPA_LAB.ACCT.LEASE_SCHEDULE s ON s.lease_id = l.lease_id ORDER BY l.lease_id, s.period")
if ls.empty:
    T.empty_state()
else:
    ls["PERIOD"] = pd.to_datetime(ls["PERIOD"]); ls["COMMENCEMENT_DATE"] = pd.to_datetime(ls["COMMENCEMENT_DATE"])
    e = pd.Timestamp(end)
    ls["END_DATE"] = pd.to_datetime([c + pd.DateOffset(months=int(n)) - pd.DateOffset(days=1) for c, n in zip(ls["COMMENCEMENT_DATE"], ls["TERM_MONTHS"])])
    now = ls[ls["PERIOD"] == e].copy()
    fut = ls[ls["PERIOD"] > e]
    left = fut.groupby("LEASE_ID")["PERIOD"].count().rename("MONTHS_LEFT")
    now = now.merge(left, how="left", left_on="LEASE_ID", right_index=True).fillna({"MONTHS_LEFT": 0})
    liab = now["LIABILITY_END_USD"].sum()
    wtd_term = (now["MONTHS_LEFT"] * now["LIABILITY_END_USD"]).sum() / liab / 12 if liab else 0
    wtd_rate = (now["DISCOUNT_RATE"] * now["LIABILITY_END_USD"]).sum() / liab if liab else 0
    T.kpi_tiles([{"label": "Lease liability", "value": T.fmt_num(liab, "$K"), "delta": "%d active leases" % len(now)},
                 {"label": "Right-of-use assets", "value": T.fmt_num(now["ROU_END_USD"].sum(), "$K")},
                 {"label": "Monthly rent expense", "value": T.fmt_num(now["LEASE_COST_USD"].sum(), "$K")},
                 {"label": "Wtd avg remaining term", "value": "%.1f years" % wtd_term},
                 {"label": "Wtd avg discount rate", "value": T.fmt_pct(wtd_rate, 2)}])
    c1, c2 = st.columns(2)
    with c1:
        T.card_title("Lease liability by office, $K")
        h = ls.pivot_table(index="PERIOD", columns="LOCATION", values="LIABILITY_END_USD", aggfunc="sum").fillna(0.0).stack().rename("LIABILITY_END_USD").reset_index()
        h["Value"] = h["LIABILITY_END_USD"] / 1e3
        rule = alt.Chart(pd.DataFrame({"PERIOD": [e]})).mark_rule(strokeDash=[4, 3], color=T.NAVY).encode(x="PERIOD:T")
        area = alt.Chart(h).mark_area(opacity=.85).encode(x=alt.X("PERIOD:T", title=None, axis=T.month_axis()), y=alt.Y("Value:Q", title="$K", stack=True, axis=alt.Axis(format="$,.0f")),
                                                          color=alt.Color("LOCATION:N", title=None, scale=alt.Scale(range=T.PALETTE)),
                                                          tooltip=["LOCATION", alt.Tooltip("PERIOD:T", format="%b %Y"), alt.Tooltip("Value:Q", format="$,.0f", title="Liability $K")])
        T.show_chart(area + rule, 260)
        T.note("The dashed line is the selected month. The liability falls as rent is paid; each band ends when that lease expires.")
    with c2:
        T.card_title("Maturity: rent still to pay, by fiscal year, $K")
        if fut.empty:
            T.empty_state("No rent left to pay after this month.")
        else:
            m = fut.assign(FY=(fut["PERIOD"].dt.year + (fut["PERIOD"].dt.month >= 2).astype(int)).map(lambda y: "FY%d" % y))
            mg = m.groupby(["FY", "LOCATION"], as_index=False)["PAYMENT_USD"].sum(); mg["Value"] = mg["PAYMENT_USD"] / 1e3
            T.show_chart(alt.Chart(mg).mark_bar().encode(x=alt.X("FY:N", title=None, axis=alt.Axis(labelAngle=0)), y=alt.Y("Value:Q", title="$K", stack=True, axis=alt.Axis(format="$,.0f")),
                                                         color=alt.Color("LOCATION:N", title=None, scale=alt.Scale(range=T.PALETTE)),
                                                         tooltip=["FY", "LOCATION", alt.Tooltip("Value:Q", format="$,.0f", title="Rent $K")]), 260)
            undisc = fut["PAYMENT_USD"].sum()
            T.note("Undiscounted rent still to pay: %s. Less imputed interest of %s gives the lease liability of %s." % (
                T.fmt_num(undisc, "$K"), T.fmt_num(undisc - liab, "$K"), T.fmt_num(liab, "$K")))
    T.card_title("Lease register at %s" % end[:7])
    reg = now[["LOCATION", "ENTITY_ID", "COMMENCEMENT_DATE", "END_DATE", "MONTHS_LEFT", "MONTHLY_PAYMENT_USD", "DISCOUNT_RATE", "INTEREST_USD", "PRINCIPAL_USD", "LIABILITY_END_USD", "ROU_END_USD"]].copy()
    reg["COMMENCEMENT_DATE"] = reg["COMMENCEMENT_DATE"].dt.strftime("%Y-%m-%d"); reg["END_DATE"] = reg["END_DATE"].dt.strftime("%Y-%m-%d")
    reg["DISCOUNT_RATE"] = (reg["DISCOUNT_RATE"] * 100).round(2)
    reg = reg.rename(columns={"LOCATION": "Office", "ENTITY_ID": "Entity", "COMMENCEMENT_DATE": "Start", "END_DATE": "End", "MONTHS_LEFT": "Months left",
                              "MONTHLY_PAYMENT_USD": "Monthly rent", "DISCOUNT_RATE": "Discount rate %", "INTEREST_USD": "Interest this month",
                              "PRINCIPAL_USD": "Principal this month", "LIABILITY_END_USD": "Lease liability", "ROU_END_USD": "ROU asset"})
    for c in ("Monthly rent", "Interest this month", "Principal this month", "Lease liability", "ROU asset"):
        reg[c] = reg[c].round(0)
    reg = reg.rename(columns={c: c + " ($)" for c in ("Monthly rent", "Interest this month", "Principal this month", "Lease liability", "ROU asset")})
    U.table(reg, hide_index=True, use_container_width=True)

pp = T.run_query("SELECT prepaid_id, description, account_id, dept_id, start_period, amort_months, total_usd FROM FPA_LAB.ACCT.PREPAIDS ORDER BY start_period")
if not pp.empty:
    e = pd.Timestamp(end); sp = pd.to_datetime(pp["START_PERIOD"])
    used = ((e.year - sp.dt.year) * 12 + e.month - sp.dt.month + 1).clip(lower=0).clip(upper=pp["AMORT_MONTHS"])
    pp["AMORTIZED_USD"] = (pp["TOTAL_USD"] / pp["AMORT_MONTHS"] * used).round(2); pp["REMAINING_USD"] = pp["TOTAL_USD"] - pp["AMORTIZED_USD"]
    stop = pd.Series(pd.to_datetime([a + pd.DateOffset(months=int(n) - 1) for a, n in zip(sp, pp["AMORT_MONTHS"])]), index=pp.index)
    live = pp[(sp <= e) & (stop >= pd.Timestamp(f["start"]))]
    T.card_title("Prepaid expenses, %s to %s" % (f["start"][:7], end[:7]))
    T.note("Software and services paid up front are held as prepaids and expensed evenly over the months they cover. Showing the %d prepaids that were being expensed "
           "in the selected period; the prepaid balance is what is left to expense after %s." % (len(live), end[:7]))
    show = live.assign(PROGRESS=(used[live.index] / live["AMORT_MONTHS"] * 100).round(0))[["DESCRIPTION", "ACCOUNT_ID", "DEPT_ID", "START_PERIOD", "AMORT_MONTHS", "PROGRESS", "TOTAL_USD", "AMORTIZED_USD", "REMAINING_USD"]]
    show = show.rename(columns={"DESCRIPTION": "Prepaid", "ACCOUNT_ID": "Expense account", "DEPT_ID": "Department", "START_PERIOD": "Start", "AMORT_MONTHS": "Months",
                                "PROGRESS": "% expensed", "TOTAL_USD": "Paid", "AMORTIZED_USD": "Expensed to date", "REMAINING_USD": "Prepaid balance"})
    for c in ("Paid", "Expensed to date", "Prepaid balance"):
        show[c] = show[c].round(0)
    show = show.rename(columns={c: c + " ($)" for c in ("Paid", "Expensed to date", "Prepaid balance")})
    U.table(show, hide_index=True, use_container_width=True)
