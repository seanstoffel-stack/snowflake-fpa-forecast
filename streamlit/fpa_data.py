"""Data access for the FP&A Copilot app. All SQL lives here (never shown in the UI); every loader is cached
and returns an empty DataFrame instead of raising, so pages can show a friendly empty state."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import theme as T

AGENT = "FPA_LAB.AI.FPA_AGENT"

Q_PNL = ("SELECT version, period, basis, pnl_line, line_group, amount_usd FROM FPA_LAB.PLAN.FCT_PNL")
Q_ADJ = ("SELECT a.version, a.period, a.adj_type, t.adj_label, t.sort_order, a.pnl_line, a.amount_usd "
         "FROM FPA_LAB.PLAN.FCT_PNL_ADJUSTMENT a JOIN FPA_LAB.PLAN.DIM_ADJUSTMENT_TYPE t ON t.adj_type = a.adj_type")
Q_GL = ("SELECT g.version, g.period, g.account_id, a.account_name, a.sort_order, g.dept_id, g.pnl_line, g.adj_type, a.favorable_when, "
        "SUM(g.amount_usd)::FLOAT AS amount_usd FROM FPA_LAB.CORE.V_GL_PNL g "
        "JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = g.account_id GROUP BY ALL")
Q_FORECAST = ("SELECT period, fiscal_year, compute_rev, storage_rev, transfer_rev, ai_rev, product_rev, services_rev, total_rev, credits, storage_tb, nongaap_op_income, sbc_cogs_product, sbc_cogs_services, sbc_sm, sbc_rnd, sbc_ga, amort_cogs_product, amort_sm, amort_rnd, acq_expense, restructuring, impairment, gaap_product_cogs, gaap_services_cogs, gaap_sm_opex, gaap_rnd_opex, gaap_ga_opex, gaap_op_income, interest_income, income_tax, payroll_tax_equity, adjusted_fcf, headcount, billings, deferred_rev, rpo, crpo, collections, capex, free_cash_flow, ending_cash, nrr, customers_1m, g2000_customers, capacity_customers "
              "FROM FPA_LAB.PLAN.FORECAST_BASE ORDER BY period")
Q_KPI = "SELECT version, fiscal_year, nrr, customers_1m, g2000_customers, rpo_usd, crpo_usd, deferred_revenue_usd FROM FPA_LAB.PLAN.KPI_ANNUAL"
Q_CONS = ("SELECT period, size_tier, edition, cloud, SUM(active_customers) AS active_customers, "
          "SUM(compute_credits) AS compute_credits, SUM(storage_tb) AS storage_tb, SUM(product_rev_usd) AS product_rev_usd, "
          "SUM(ai_rev_usd) AS ai_rev_usd FROM FPA_LAB.PLAN.CONSUMPTION_MONTHLY GROUP BY ALL")
Q_ML = ("SELECT period, plan_product_rev, ml_forecast, ml_lower_90, ml_upper_90, check_flag "
        "FROM FPA_LAB.ML.V_ML_VS_PLAN ORDER BY period")
Q_ANOM = ("SELECT cloud, spend_date, amount_usd, forecast, upper_bound, is_anomaly, distance "
          "FROM FPA_LAB.ML.HOSTING_ANOMALIES ORDER BY spend_date")
Q_SCENARIO = "CALL FPA_LAB.PLAN.FORECAST_SCENARIO(?, ?, ?, ?, ?, ?)"
Q_HC = ("SELECT version, period, fiscal_year, fiscal_quarter, dept_id, ending_headcount, hires, reqs_filled, "
        "people_cost_usd, sbc_run_rate_usd FROM FPA_LAB.PLAN.HC_MONTHLY")
Q_ROSTER = ("SELECT employee_id, employee_name, dept_id, job_title, job_level, location, region, start_date, "
            "base_salary_usd, bonus_target_pct, benefits_load_pct, sbc_grant_usd, status FROM FPA_LAB.CORE.V_HC_ROSTER")
Q_REQS = ("SELECT req_id, dept_id, job_title, job_level, location, region, status, planned_start_month, "
          "base_salary_usd, bonus_target_pct, benefits_load_pct, sbc_grant_usd FROM FPA_LAB.PLAN.HC_OPEN_REQS")
Q_HIRES = "SELECT period, dept_id, fiscal_year, actual_hires, planned_hires FROM FPA_LAB.PLAN.V_HC_HIRES_VS_PLAN"
Q_ATTR = ("SELECT fiscal_year, dept_id, annual_attrition_pct, avg_headcount, expected_departures, actual_departures "
          "FROM FPA_LAB.PLAN.V_HC_ATTRITION")
Q_HC_RECON = ("SELECT period, fiscal_year, dept_id, roster_people_cost_usd, gl_people_cost_usd, difference_usd "
              "FROM FPA_LAB.PLAN.V_HC_GL_RECON")
Q_AGENT = "SELECT SNOWFLAKE.CORTEX.DATA_AGENT_RUN(?, ?) AS r"


def _dates(df: pd.DataFrame, *cols) -> pd.DataFrame:
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c])
    return df


def pnl() -> pd.DataFrame:
    return _dates(T.run_query(Q_PNL), "PERIOD")


def adjustments() -> pd.DataFrame:
    return _dates(T.run_query(Q_ADJ), "PERIOD")


def gl() -> pd.DataFrame:
    return _dates(T.run_query(Q_GL), "PERIOD")


def forecast() -> pd.DataFrame:
    return _dates(T.run_query(Q_FORECAST), "PERIOD")


def kpi_annual() -> pd.DataFrame:
    return T.run_query(Q_KPI)


def consumption() -> pd.DataFrame:
    return _dates(T.run_query(Q_CONS), "PERIOD")


def ml_vs_plan() -> pd.DataFrame:
    return _dates(T.run_query(Q_ML), "PERIOD")


def anomalies() -> pd.DataFrame:
    return _dates(T.run_query(Q_ANOM), "SPEND_DATE")


def scenario(opt: float, price: float, bc_mix: float, hosting: float, ai_ramp: float, downsell: float) -> pd.DataFrame:
    return _dates(T.run_query(Q_SCENARIO, [float(opt), float(price), float(bc_mix), float(hosting), float(ai_ramp), float(downsell)]), "PERIOD")


def hc_monthly() -> pd.DataFrame:
    return _dates(T.run_query(Q_HC), "PERIOD")


def roster() -> pd.DataFrame:
    return _dates(T.run_query(Q_ROSTER), "START_DATE")


def open_reqs() -> pd.DataFrame:
    return _dates(T.run_query(Q_REQS), "PLANNED_START_MONTH")


def hires_vs_plan() -> pd.DataFrame:
    return _dates(T.run_query(Q_HIRES), "PERIOD")


def attrition() -> pd.DataFrame:
    return T.run_query(Q_ATTR)


def hc_gl_recon() -> pd.DataFrame:
    return _dates(T.run_query(Q_HC_RECON), "PERIOD")


def ask_agent(question: str, history: list) -> tuple:
    """Returns (answer text, list of SQL statements the agent ran). Raises on failure; the page shows a friendly message."""
    messages = [{"role": m["role"], "content": [{"type": "text", "text": m["content"]}]} for m in history]
    messages.append({"role": "user", "content": [{"type": "text", "text": question}]})
    raw = T.get_session().sql(Q_AGENT, params=[AGENT, json.dumps({"messages": messages})]).collect()[0]["R"]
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
    return ("\n\n".join(t for t in texts if t) or "No answer was returned."), sql_used
