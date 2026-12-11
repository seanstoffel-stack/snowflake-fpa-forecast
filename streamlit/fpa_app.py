"""FP&A Copilot - Streamlit in Snowflake app for the FPA_LAB demo (synthetic data).

Snowflake Jr. (Demo) is a consumption-priced cloud data platform: customers prepay capacity
or pay on demand, and product revenue is recognized as credits, storage and transfer are consumed.

Tabs:
  1. Scenario controls   - optimization, price per credit, edition mix, hosting cost, AI ramp, top-customer downsell
  2. P&L / cash forecast - 36-month forecast from PLAN.FORECAST_SCENARIO (revenue, margins, RPO, FCF)
  3. ML forecast vs plan - SNOWFLAKE.ML.FORECAST band vs the driver plan, hosting-spend anomalies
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
PLAN = {"optimization_pct": 0.0, "price_change": 0.0, "bc_mix_shift": 0.0, "hosting_cost_change": 0.0,
        "ai_ramp": 1.0, "top_customer_downsell": 0.0}

st.set_page_config(page_title="FP&A Copilot", layout="wide")
session = get_active_session()


def md_safe(text: str) -> str:
    """Escape characters Streamlit markdown would interpret (dollar signs become LaTeX)."""
    return str(text).replace("\\", "\\\\").replace("$", "\\$")


@st.cache_data(ttl=300)
def query(sql: str, params: Optional[Sequence] = None) -> pd.DataFrame:
    return session.sql(sql, params=list(params) if params else None).to_pandas()


@st.cache_data(ttl=300)
def scenario(opt: float, price: float, bc_mix: float, hosting: float, ai_ramp: float, downsell: float) -> pd.DataFrame:
    return session.sql(
        "CALL FPA_LAB.PLAN.FORECAST_SCENARIO(?, ?, ?, ?, ?, ?)",
        params=[float(opt), float(price), float(bc_mix), float(hosting), float(ai_ramp), float(downsell)],
    ).to_pandas()


def annual(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("FISCAL_YEAR").agg(
        product_revenue=("PRODUCT_REV", "sum"), ai_revenue=("AI_REV", "sum"), revenue=("TOTAL_REV", "sum"),
        product_cogs=("PRODUCT_COGS", "sum"), nongaap_op_income=("NONGAAP_OP_INCOME", "sum"),
        free_cash_flow=("FREE_CASH_FLOW", "sum"), rpo=("RPO", "last"), crpo=("CRPO", "last"),
        nrr=("NRR", "max"), customers_1m=("CUSTOMERS_1M", "max"), ending_cash=("ENDING_CASH", "last"),
        headcount=("HEADCOUNT", "last"))
    g["product_gm_pct"] = (100 * (g["product_revenue"] - g["product_cogs"]) / g["product_revenue"]).round(1)
    g["nongaap_op_margin_pct"] = (100 * g["nongaap_op_income"] / g["revenue"]).round(1)
    g["nrr_pct"] = (100 * g["nrr"]).round(1)
    return g.drop(columns=["nrr"]).round(1)


st.title("FP&A Copilot - Snowflake Jr. (Demo)")
st.caption("Synthetic data for a demo, modeled on a public consumption business model. "
           "Driver-based plan + Snowflake ML + Cortex AI, all inside Snowflake.")

tab_ctl, tab_pnl, tab_ml, tab_chat = st.tabs(["Scenario controls", "P&L / cash forecast", "ML forecast vs plan", "Ask the agent"])

with tab_ctl:
    c1, c2 = st.columns(2)
    opt = c1.slider("Consumption optimization / slowdown (cut to compute)", -0.20, 0.40, PLAN["optimization_pct"], 0.01, format="%.2f")
    price = c1.slider("Price per credit change at renewal", -0.20, 0.20, PLAN["price_change"], 0.01, format="%.2f")
    bc_mix = c1.slider("Enterprise consumption moving to Business Critical", 0.0, 1.0, PLAN["bc_mix_shift"], 0.05, format="%.2f")
    hosting = c2.slider("Hyperscaler hosting cost change", -0.30, 0.30, PLAN["hosting_cost_change"], 0.01, format="%.2f")
    ai_ramp = c2.slider("AI services usage ramp (1 = plan)", 0.0, 3.0, PLAN["ai_ramp"], 0.25, format="%.2f")
    downsell = c2.slider("Largest customer downsell from month 7 (1 = churn)", 0.0, 1.0, PLAN["top_customer_downsell"], 0.05, format="%.2f")
    inputs = (opt, price, bc_mix, hosting, ai_ramp, downsell)
    base = annual(scenario(*PLAN.values()))
    scen = annual(scenario(*inputs))
    fy = 2027
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("FY2027 product revenue", f"{scen.loc[fy, 'product_revenue']:,.0f}", f"{scen.loc[fy, 'product_revenue'] - base.loc[fy, 'product_revenue']:,.0f}")
    m2.metric("FY2027 NRR %", f"{scen.loc[fy, 'nrr_pct']:.1f}", f"{scen.loc[fy, 'nrr_pct'] - base.loc[fy, 'nrr_pct']:.1f}")
    m3.metric("FY2027 product GM %", f"{scen.loc[fy, 'product_gm_pct']:.1f}", f"{scen.loc[fy, 'product_gm_pct'] - base.loc[fy, 'product_gm_pct']:.1f}")
    m4.metric("FY2027 non-GAAP op margin %", f"{scen.loc[fy, 'nongaap_op_margin_pct']:.1f}", f"{scen.loc[fy, 'nongaap_op_margin_pct'] - base.loc[fy, 'nongaap_op_margin_pct']:.1f}")
    m5, m6, m7, m8 = st.columns(4)
    m5.metric("FY2027 RPO", f"{scen.loc[fy, 'rpo']:,.0f}", f"{scen.loc[fy, 'rpo'] - base.loc[fy, 'rpo']:,.0f}")
    m6.metric("FY2027 cRPO", f"{scen.loc[fy, 'crpo']:,.0f}", f"{scen.loc[fy, 'crpo'] - base.loc[fy, 'crpo']:,.0f}")
    m7.metric("FY2027 FCF", f"{scen.loc[fy, 'free_cash_flow']:,.0f}", f"{scen.loc[fy, 'free_cash_flow'] - base.loc[fy, 'free_cash_flow']:,.0f}")
    m8.metric("Customers > 1M (FY2027)", f"{scen.loc[fy, 'customers_1m']:.1f}", f"{scen.loc[fy, 'customers_1m'] - base.loc[fy, 'customers_1m']:.1f}")
    st.subheader("Scenario vs plan by year")
    st.dataframe((scen - base).add_suffix("_vs_plan").join(scen), use_container_width=True)

with tab_pnl:
    df = scenario(*inputs)
    st.subheader("Annual P&L, KPIs and cash")
    st.dataframe(annual(df), use_container_width=True)
    st.subheader("Monthly product revenue, non-GAAP operating income and billings")
    st.line_chart(df.set_index("PERIOD")[["PRODUCT_REV", "NONGAAP_OP_INCOME", "BILLINGS"]])
    st.subheader("Deferred revenue, RPO and cash")
    st.line_chart(df.set_index("PERIOD")[["DEFERRED_REV", "RPO", "CRPO", "ENDING_CASH"]])
    with st.expander("Monthly detail"):
        st.dataframe(df, use_container_width=True, hide_index=True)

with tab_ml:
    ml = query("SELECT period, plan_product_rev, ml_forecast, ml_lower_90, ml_upper_90, check_flag "
               "FROM FPA_LAB.ML.V_ML_VS_PLAN ORDER BY period")
    st.subheader("FY2027 product revenue: driver plan vs ML forecast (90% band)")
    if ml.empty:
        st.warning("Run sql/08_ml_forecast_anomaly.sql first.")
    else:
        st.line_chart(ml.set_index("PERIOD")[["PLAN_PRODUCT_REV", "ML_FORECAST", "ML_LOWER_90", "ML_UPPER_90"]])
        st.dataframe(ml, use_container_width=True, hide_index=True)
    st.subheader("Hyperscaler hosting-spend anomalies flagged in 2026")
    an = query("SELECT cloud, spend_date, amount_usd, upper_bound, distance FROM FPA_LAB.ML.HOSTING_ANOMALIES "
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
    q = st.chat_input("e.g. If customers optimize 15% of compute, what happens to FY2027 product revenue and NRR?")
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
