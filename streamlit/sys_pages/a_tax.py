"""Accounting > Tax: income tax provision and effective rate, and indirect tax (sales tax, VAT, GST) collected, remitted and filed by jurisdiction."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Tax", show_compare=False)
rng = [f["start"], f["end"]]
T.note("Two kinds of tax are tracked here. Income tax is the company's own tax expense (the provision, GL 7500). "
       "Indirect tax (US sales tax, VAT, GST, Japanese consumption tax) is collected from customers on invoices and paid over to each tax authority; "
       "it is a liability until it is remitted, and each jurisdiction has filing deadlines.")
pl = T.run_query("SELECT d.period, a.account_type, SUM(d.amount_usd) AS amount_usd FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id "
                 "WHERE d.period BETWEEN ? AND ? AND a.statement = 'IS' GROUP BY 1, 2", rng)
tx = T.run_query("SELECT period, jurisdiction, tax_type, taxable_sales_usd, rate, tax_collected_usd, tax_remitted_usd, filing_due, filing_status "
                 "FROM FPA_LAB.ACCT.INDIRECT_TAX WHERE period BETWEEN ? AND ? ORDER BY period, jurisdiction", rng)
t = st.tabs(["Income tax provision", "Indirect tax (sales tax, VAT, GST)"])
with t[0]:
    if pl.empty:
        T.empty_state()
    else:
        s = pl.groupby("ACCOUNT_TYPE")["AMOUNT_USD"].sum()
        pretax = s.get("REVENUE", 0) - s.get("COGS", 0) - s.get("OPEX", 0) + s.get("OTHER_INCOME", 0)
        prov = s.get("TAX", 0)
        T.kpi_tiles([{"label": "Pre-tax income (loss)", "value": T.fmt_num(pretax, "$K")},
                     {"label": "Income tax provision", "value": T.fmt_num(prov, "$K")},
                     {"label": "Effective tax rate", "value": T.fmt_pct(prov / pretax, 1) if pretax > 0 else "n/m", "delta": "loss before tax" if pretax <= 0 else ""},
                     {"label": "Net income (loss)", "value": T.fmt_num(pretax - prov, "$K")}])
        m = pl[pl["ACCOUNT_TYPE"] == "TAX"].groupby("PERIOD", as_index=False)["AMOUNT_USD"].sum(); m["Value"] = m["AMOUNT_USD"] / 1e3
        T.card_title("Monthly income tax provision, $K")
        T.show_chart(alt.Chart(m).mark_bar(color=T.PALETTE[0], size=22).encode(x=alt.X("PERIOD:T", title=None, axis=T.month_axis()), y=alt.Y("Value:Q", title="$K", axis=alt.Axis(format="$,.0f")),
                                                                     tooltip=[alt.Tooltip("PERIOD:T", format="%b %Y"), alt.Tooltip("Value:Q", format="$,.1f", title="Provision $K")]), 220)
        T.note("Effective tax rate = provision / pre-tax income. When pre-tax income is negative it is shown as n/m (not meaningful).")
with t[1]:
    if tx.empty:
        T.empty_state()
    else:
        g = tx.groupby(["JURISDICTION", "TAX_TYPE"], as_index=False)[["TAXABLE_SALES_USD", "TAX_COLLECTED_USD", "TAX_REMITTED_USD"]].sum()
        g["OWED_USD"] = g["TAX_COLLECTED_USD"] - g["TAX_REMITTED_USD"]
        g["RATE"] = g["TAX_COLLECTED_USD"] / g["TAXABLE_SALES_USD"]
        today = pd.Timestamp(f["end"]) + pd.offsets.MonthEnd(0)
        tx["FILING_DUE"] = pd.to_datetime(tx["FILING_DUE"])
        open_f = tx[tx["FILING_STATUS"] != "FILED"]
        late = open_f[open_f["FILING_DUE"] < today]
        T.kpi_tiles([{"label": "Taxable sales", "value": T.fmt_num(g["TAXABLE_SALES_USD"].sum(), "$K")},
                     {"label": "Tax collected", "value": T.fmt_num(g["TAX_COLLECTED_USD"].sum(), "$K")},
                     {"label": "Remitted to authorities", "value": T.fmt_num(g["TAX_REMITTED_USD"].sum(), "$K")},
                     {"label": "Collected, not yet remitted", "value": T.fmt_num(g["OWED_USD"].sum(), "$K"), "delta": "a liability until paid"},
                     {"label": "Filings open", "value": T.fmt_count(len(open_f)), "delta": "%d past due" % len(late) if len(late) else "none past due", "good": len(late) == 0}])
        c1, c2 = st.columns([3, 2])
        with c1:
            T.card_title("Tax collected by jurisdiction, $K")
            b = g.assign(Value=g["TAX_COLLECTED_USD"] / 1e3, Label=g["JURISDICTION"] + " " + g["TAX_TYPE"])
            T.show_chart(alt.Chart(b).mark_bar(color=T.PALETTE[1]).encode(y=alt.Y("Label:N", title=None, sort="-x"), x=alt.X("Value:Q", title="$K", axis=alt.Axis(format="$,.0f")),
                                                                          tooltip=["Label", alt.Tooltip("Value:Q", format="$,.1f", title="Collected $K")]), 260)
        with c2:
            T.card_title("Filings still open")
            if open_f.empty:
                T.empty_state("Every filing in the selected period is filed.")
            else:
                of = open_f[["JURISDICTION", "TAX_TYPE", "PERIOD", "FILING_DUE", "FILING_STATUS", "TAX_COLLECTED_USD"]].copy()
                of["FILING_DUE"] = of["FILING_DUE"].dt.strftime("%Y-%m-%d")
                of = of.rename(columns={"JURISDICTION": "Jurisdiction", "TAX_TYPE": "Tax", "PERIOD": "Month", "FILING_DUE": "Due", "FILING_STATUS": "Status", "TAX_COLLECTED_USD": "Collected"})
                U.table(of, hide_index=True, use_container_width=True, height=260, column_config=U.fmt_df(of, ["Collected"]))
        T.card_title("By jurisdiction, selected period")
        show = g[["JURISDICTION", "TAX_TYPE", "RATE", "TAXABLE_SALES_USD", "TAX_COLLECTED_USD", "TAX_REMITTED_USD", "OWED_USD"]].copy()
        show["RATE"] = (show["RATE"] * 100).round(2)
        show = show.rename(columns={"JURISDICTION": "Jurisdiction", "TAX_TYPE": "Tax", "RATE": "Rate %", "TAXABLE_SALES_USD": "Taxable sales",
                                    "TAX_COLLECTED_USD": "Collected", "TAX_REMITTED_USD": "Remitted", "OWED_USD": "Not yet remitted"})
        U.table(show, hide_index=True, use_container_width=True, column_config=U.fmt_df(show, ["Taxable sales", "Collected", "Remitted", "Not yet remitted"]))
