"""FP&A Copilot - Streamlit in Snowflake app for the FPA_LAB demo (synthetic data).

Tabs:
  1. Scenario controls  - tariff rate, price, headcount, churn, sourcing lane
  2. P&L / cash forecast - 36-month driver forecast from PLAN.FORECAST_SCENARIO
  3. ML forecast vs plan - SNOWFLAKE.ML.FORECAST band vs the driver plan, spend anomalies
  4. Ask the agent       - Cortex Agent (Analyst + Search + scenario procedure)

Security:
  * Runs inside Snowflake with the app owner's role (FPA_APP: read-only). No credentials in code.
  * Every query uses bind parameters; user input is never formatted into SQL.
  * Model output is rendered as plain text: no unsafe_allow_html, and "$" is escaped for st.markdown.
  * The app never writes data.
"""
import json
from typing import Optional, Sequence

import pandas as pd
import streamlit as st
from snowflake.snowpark.context import get_active_session

AGENT = "FPA_LAB.AI.FPA_AGENT"
PLAN = {"tariff_rate": 0.35, "price_change": 0.0, "headcount_change": 0.0, "churn_rate": 0.08, "sourcing_lane": 0.0}

st.set_page_config(page_title="FP&A Copilot", layout="wide")
session = get_active_session()


def md_safe(text: str) -> str:
    """Escape characters Streamlit markdown would interpret (dollar signs become LaTeX)."""
    return str(text).replace("\\", "\\\\").replace("$", "\\$")


@st.cache_data(ttl=300)
def query(sql: str, params: Optional[Sequence] = None) -> pd.DataFrame:
    return session.sql(sql, params=list(params) if params else None).to_pandas()


@st.cache_data(ttl=300)
def scenario(tariff: float, price: float, heads: float, churn: float, lane: float) -> pd.DataFrame:
    return session.sql(
        "CALL FPA_LAB.PLAN.FORECAST_SCENARIO(?, ?, ?, ?, ?)",
        params=[float(tariff), float(price), float(heads), float(churn), float(lane)],
    ).to_pandas()


def annual(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("FISCAL_YEAR").agg(
        revenue=("TOTAL_REV", "sum"), gross_profit=("GROSS_PROFIT", "sum"), tariff_cost=("TARIFF_COST", "sum"),
        opex=("TOTAL_OPEX", "sum"), ebitda=("EBITDA", "sum"), free_cash_flow=("FREE_CASH_FLOW", "sum"),
        ending_arr=("END_ARR", "last"), ending_cash=("ENDING_CASH", "last"), headcount=("HEADCOUNT", "last"))
    g["gross_margin_pct"] = (100 * g["gross_profit"] / g["revenue"]).round(1)
    return g.round(0)


st.title("FP&A Copilot - Fabrikam Simulation (fictional)")
st.caption("Synthetic data for a demo. Driver-based plan + Snowflake ML + Cortex AI, all inside Snowflake.")

tab_ctl, tab_pnl, tab_ml, tab_chat = st.tabs(["Scenario controls", "P&L / cash forecast", "ML forecast vs plan", "Ask the agent"])

with tab_ctl:
    c1, c2 = st.columns(2)
    tariff = c1.slider("Lane A tariff rate", 0.0, 1.0, PLAN["tariff_rate"], 0.05, format="%.2f")
    price = c1.slider("Price change (new subscriptions and hardware)", -0.20, 0.20, PLAN["price_change"], 0.01, format="%.2f")
    heads = c2.slider("Headcount vs plan (heads)", -20, 40, int(PLAN["headcount_change"]), 1)
    churn = c2.slider("Annual logo churn", 0.0, 0.30, PLAN["churn_rate"], 0.01, format="%.2f")
    lane = st.radio("Hardware sourcing lane", ["Lane A (current)", "Lane B (alternate)"], horizontal=True)
    lane_val = 1.0 if lane.startswith("Lane B") else 0.0
    base = annual(scenario(**{k: v for k, v in zip(("tariff", "price", "heads", "churn", "lane"), PLAN.values())}))
    scen = annual(scenario(tariff, price, heads, churn, lane_val))
    fy = 2027
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("FY2027 revenue", f"{scen.loc[fy, 'revenue']:,.0f}", f"{scen.loc[fy, 'revenue'] - base.loc[fy, 'revenue']:,.0f}")
    m2.metric("FY2027 gross margin %", f"{scen.loc[fy, 'gross_margin_pct']:.1f}", f"{scen.loc[fy, 'gross_margin_pct'] - base.loc[fy, 'gross_margin_pct']:.1f}")
    m3.metric("FY2027 EBITDA", f"{scen.loc[fy, 'ebitda']:,.0f}", f"{scen.loc[fy, 'ebitda'] - base.loc[fy, 'ebitda']:,.0f}")
    m4.metric("FY2029 ending cash", f"{scen.loc[2029, 'ending_cash']:,.0f}", f"{scen.loc[2029, 'ending_cash'] - base.loc[2029, 'ending_cash']:,.0f}")
    st.subheader("Scenario vs plan by year (USD)")
    st.dataframe((scen - base).add_suffix("_vs_plan").join(scen), use_container_width=True)
    be = json.loads(session.sql(
        "CALL FPA_LAB.PLAN.SCENARIO_SUMMARY(?, ?, ?, ?, ?)",
        params=[float(tariff), float(price), float(heads), float(churn), float(lane_val)]).collect()[0][0])
    st.info(md_safe(
        f"Breakeven tariff for lane B: {be['breakeven_tariff_ex_setup']:.1%} excluding setup, "
        f"{be['breakeven_tariff_incl_setup']:.1%} including setup. Extra working capital in lane B: "
        f"${be['extra_working_capital_lane_b']:,.0f}."))

with tab_pnl:
    df = scenario(tariff, price, heads, churn, lane_val)
    st.subheader("Annual P&L and cash")
    st.dataframe(annual(df), use_container_width=True)
    st.subheader("Monthly revenue, EBITDA and cash")
    st.line_chart(df.set_index("PERIOD")[["TOTAL_REV", "EBITDA"]])
    st.line_chart(df.set_index("PERIOD")[["ENDING_CASH"]])
    with st.expander("Monthly detail"):
        st.dataframe(df, use_container_width=True, hide_index=True)

with tab_ml:
    ml = query("SELECT period, plan_subscription_rev, ml_forecast, ml_lower_90, ml_upper_90, check_flag "
               "FROM FPA_LAB.ML.V_ML_VS_PLAN ORDER BY period")
    st.subheader("FY2027 subscription revenue: driver plan vs ML forecast (90% band)")
    if ml.empty:
        st.warning("Run sql/08_ml_forecast_anomaly.sql first.")
    else:
        st.line_chart(ml.set_index("PERIOD")[["PLAN_SUBSCRIPTION_REV", "ML_FORECAST", "ML_LOWER_90", "ML_UPPER_90"]])
        st.dataframe(ml, use_container_width=True, hide_index=True)
    st.subheader("Spend anomalies flagged in 2026")
    an = query("SELECT category, spend_date, amount_usd, upper_bound, distance FROM FPA_LAB.ML.SPEND_ANOMALIES "
               "WHERE is_anomaly AND amount_usd > upper_bound ORDER BY distance DESC LIMIT ?", (10,))
    st.dataframe(an, use_container_width=True, hide_index=True)


def ask_agent(question: str, history: list) -> tuple:
    messages = [{"role": m["role"], "content": [{"type": "text", "text": m["content"]}]} for m in history]
    messages.append({"role": "user", "content": [{"type": "text", "text": question}]})
    raw = session.sql("SELECT SNOWFLAKE.CORTEX.DATA_AGENT_RUN(?, ?) AS r",
                      params=[AGENT, json.dumps({"messages": messages})]).collect()[0]["R"]
    resp = json.loads(raw)
    texts, sql_used = [], []
    for part in resp.get("content", []):
        if part.get("type") == "text":
            texts.append(part.get("text", ""))
        if part.get("type") == "tool_result":
            for c in part.get("tool_result", {}).get("content", []):
                j = c.get("json") or {}
                if isinstance(j, dict) and j.get("sql"):
                    sql_used.append(j["sql"])
    return ("\n\n".join(t for t in texts if t) or "(no text returned)"), (sql_used[-1] if sql_used else None)


with tab_chat:
    st.caption("Answers come from governed data and documents. The agent cannot change anything.")
    if "chat" not in st.session_state:
        st.session_state.chat = []
    for m in st.session_state.chat:
        with st.chat_message(m["role"]):
            st.markdown(md_safe(m["content"]))
            if m.get("sql"):
                st.code(m["sql"], language="sql")
    q = st.chat_input("e.g. If the tariff goes to 50%, what happens to FY2027 EBITDA?")
    if q:
        q = q[:2000]
        with st.chat_message("user"):
            st.markdown(md_safe(q))
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    hist = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat[-6:]]
                    a, sql_used = ask_agent(q, hist)
                except Exception:  # do not echo internal error text to a guest
                    a, sql_used = "The agent could not answer that. Try rephrasing.", None
            st.markdown(md_safe(a))
            if sql_used:
                st.code(sql_used, language="sql")
        st.session_state.chat += [{"role": "user", "content": q}, {"role": "assistant", "content": a, "sql": sql_used}]
    if st.button("Clear chat"):
        st.session_state.chat = []
        st.rerun()
