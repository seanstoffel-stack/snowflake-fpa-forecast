"""Accounting > Treasury: cash by bank and entity, short-term investments, FX rates and the 13-week cash forecast."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Treasury", show_compare=False)
T.note("Liquidity is bank cash plus short-term investments (Treasury bills and notes, commercial paper). The 13-week cash forecast shows expected receipts and payments by week.")
bb = T.run_query("SELECT b.period, a.bank_name, a.entity_id, a.currency, a.account_purpose, b.balance_local, b.balance_usd FROM FPA_LAB.ACCT.BANK_BALANCES b "
                 "JOIN FPA_LAB.ACCT.BANK_ACCOUNTS a ON a.bank_account_id = b.bank_account_id WHERE b.period = (SELECT MAX(period) FROM FPA_LAB.ACCT.BANK_BALANCES WHERE period <= ?)", [f["end"]])
inv = T.run_query("SELECT security_id, description, asset_type, purchase_date, maturity_date, par_usd, cost_usd, yield, entity_id FROM FPA_LAB.ACCT.INVESTMENTS ORDER BY maturity_date")
cf = T.run_query("SELECT week_start, category, amount_usd FROM FPA_LAB.ACCT.CASH_FORECAST_13W ORDER BY week_start")
fx = T.run_query("SELECT period, currency, usd_per_unit FROM FPA_LAB.ACCT.FX_RATES WHERE period = ?", [f["end"]])
cash = bb["BALANCE_USD"].sum() if not bb.empty else 0.0
invc = inv["COST_USD"].sum() if not inv.empty else 0.0
wy = (inv["YIELD"] * inv["COST_USD"]).sum() / invc if invc else 0.0
T.kpi_tiles([{"label": "Total liquidity", "value": T.fmt_num(cash + invc, "$K")},
             {"label": "Cash in bank", "value": T.fmt_num(cash, "$K"), "delta": "%d accounts" % len(bb)},
             {"label": "Investments (cost)", "value": T.fmt_num(invc, "$K"), "delta": "%s weighted yield" % T.fmt_pct(wy, 2)},
             {"label": "13-week net cash flow", "value": T.fmt_num(cf["AMOUNT_USD"].sum() if not cf.empty else 0, "$K"), "good": (cf["AMOUNT_USD"].sum() >= 0) if not cf.empty else None}])
c1, c2 = st.columns(2)
with c1:
    T.card_title("Cash by entity and bank, $K")
    if not bb.empty:
        b = bb.assign(Value=bb["BALANCE_USD"] / 1e3)
        T.show_chart(alt.Chart(b).mark_bar().encode(y=alt.Y("ENTITY_ID:N", title=None, sort="-x"), x=alt.X("sum(Value):Q", title="$K", axis=alt.Axis(format="$,.0f")),
                                                    color=alt.Color("ACCOUNT_PURPOSE:N", title=None, scale=alt.Scale(range=T.PALETTE)),
                                                    tooltip=["ENTITY_ID", "BANK_NAME", "ACCOUNT_PURPOSE", "CURRENCY", alt.Tooltip("Value:Q", format="$,.0f", title="USD $K")]), 240)
with c2:
    T.card_title("13-week cash forecast, $K")
    if not cf.empty:
        c = cf.assign(Value=cf["AMOUNT_USD"] / 1e3)
        T.show_chart(alt.Chart(c).mark_bar(size=14).encode(x=alt.X("WEEK_START:T", title=None, axis=alt.Axis(format="%b %d", labelAngle=-35)), y=alt.Y("Value:Q", title="$K", stack=True, axis=alt.Axis(format="$,.0f")),
                                                    color=alt.Color("CATEGORY:N", title=None, scale=alt.Scale(range=T.PALETTE)),
                                                    tooltip=["CATEGORY", alt.Tooltip("WEEK_START:T", format="%b %d, %Y"), alt.Tooltip("Value:Q", format="$,.0f")]), 240)
        T.note("Receipts are above zero and payments below, by week. Net change in cash over the 13 weeks: %s." % T.fmt_num(cf["AMOUNT_USD"].sum(), "$K"))
T.card_title("Bank accounts at %s" % (str(bb["PERIOD"].iloc[0])[:7] if not bb.empty else f["end"][:7]))
if not bb.empty:
    show = bb[["ENTITY_ID", "BANK_NAME", "ACCOUNT_PURPOSE", "CURRENCY", "BALANCE_LOCAL", "BALANCE_USD"]].rename(columns={
        "ENTITY_ID": "Entity", "BANK_NAME": "Bank", "ACCOUNT_PURPOSE": "Purpose", "CURRENCY": "Currency", "BALANCE_LOCAL": "Balance (local, K)", "BALANCE_USD": "Balance USD"})
    show["Balance (local, K)"] = (show["Balance (local, K)"] / 1e3).round(0)
    U.table(show, hide_index=True, use_container_width=True, column_config=U.fmt_df(show, ["Balance USD"]))
T.card_title("Investment portfolio, by maturity")
if not inv.empty:
    show = inv[["DESCRIPTION", "ASSET_TYPE", "ENTITY_ID", "PURCHASE_DATE", "MATURITY_DATE", "YIELD", "PAR_USD", "COST_USD"]].copy()
    show["YIELD"] = (show["YIELD"] * 100).round(2)
    show = show.rename(columns={"DESCRIPTION": "Security", "ASSET_TYPE": "Type", "ENTITY_ID": "Entity", "PURCHASE_DATE": "Bought", "MATURITY_DATE": "Matures",
                                "YIELD": "Yield %", "PAR_USD": "Par", "COST_USD": "Cost"})
    U.table(show, hide_index=True, use_container_width=True, column_config=U.fmt_df(show, ["Par", "Cost"]))
    T.note("A money market fund has no maturity date; it can be redeemed any day.")
if not fx.empty:
    T.card_title("FX rates at %s (USD per unit)" % f["end"][:7])
    rates = fx[fx["CURRENCY"] != "USD"].set_index("CURRENCY")["USD_PER_UNIT"]
    T.kpi_tiles([{"label": k, "value": ("%.4f" % v) if v < 0.1 else ("%.3f" % v)} for k, v in rates.items()])
