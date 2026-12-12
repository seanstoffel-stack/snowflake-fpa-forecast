"""Local stand-in for snowflake.snowpark.context, used only to smoke-test the Streamlit app offline.
Builds each query result from the CSVs in data/ and the Python forecast model (same logic as the SQL files).
Run:  PYTHONPATH=tools/local_mock streamlit run streamlit/fpa_app.py"""
import functools, json, os, sys

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "scripts"), os.path.join(ROOT, "snowpark"), os.path.join(ROOT, "streamlit")]
import fpa_model as fm          # noqa: E402
import verify_local as v        # noqa: E402
import headcount_local as hl    # noqa: E402

D = os.path.join(ROOT, "data")
LINES = {"Product revenue": "REVENUE", "Professional services revenue": "REVENUE", "Cost of product revenue": "COST_OF_REVENUE",
         "Cost of professional services": "COST_OF_REVENUE", "Sales and marketing": "OPEX", "Research and development": "OPEX",
         "General and administrative": "OPEX", "Interest income": "OTHER", "Income taxes": "OTHER"}
ADJ = {"6050": "SBC_RELATED", "5300": "AMORT_INTANGIBLES", "6800": "AMORT_INTANGIBLES", "7100": "ACQ_RELATED",
       "7200": "RESTRUCTURING", "7300": "OFFICE_IMPAIRMENT"}
ADJ_LABEL = {"SBC_RELATED": ("Stock-based compensation-related charges", 1), "AMORT_INTANGIBLES": ("Amortization of acquired intangibles", 2),
             "ACQ_RELATED": ("Expenses (benefits) associated with acquisitions and strategic investments", 3),
             "RESTRUCTURING": ("Restructuring (recoveries), net", 4),
             "OFFICE_IMPAIRMENT": ("Asset impairment related to office facility exits, net of sublease income", 5)}
FC_LINES = {"PRODUCT_REV": "Product revenue", "SERVICES_REV": "Professional services revenue", "GAAP_PRODUCT_COGS": "Cost of product revenue",
            "GAAP_SERVICES_COGS": "Cost of professional services", "GAAP_SM_OPEX": "Sales and marketing", "GAAP_RND_OPEX": "Research and development",
            "GAAP_GA_OPEX": "General and administrative", "INTEREST_INCOME": "Interest income", "INCOME_TAX": "Income taxes"}
FC_ADJ = {"SBC_COGS_PRODUCT": ("SBC_RELATED", "Cost of product revenue"), "SBC_COGS_SERVICES": ("SBC_RELATED", "Cost of professional services"),
          "SBC_SM": ("SBC_RELATED", "Sales and marketing"), "SBC_RND": ("SBC_RELATED", "Research and development"),
          "SBC_GA": ("SBC_RELATED", "General and administrative"), "AMORT_COGS_PRODUCT": ("AMORT_INTANGIBLES", "Cost of product revenue"),
          "AMORT_SM": ("AMORT_INTANGIBLES", "Sales and marketing"), "AMORT_RND": ("AMORT_INTANGIBLES", "Research and development"),
          "ACQ_EXPENSE": ("ACQ_RELATED", "General and administrative"), "RESTRUCTURING": ("RESTRUCTURING", "General and administrative"),
          "IMPAIRMENT": ("OFFICE_IMPAIRMENT", "General and administrative")}
ACCT = {"4000": "Compute consumption revenue", "4010": "Storage revenue", "4020": "Data transfer revenue", "4030": "AI services revenue",
        "4100": "Professional services revenue", "5000": "Hosting - compute (AWS/Azure/GCP)", "5010": "Hosting - storage",
        "5020": "Hosting - data transfer", "5030": "AI inference (GPU)", "5100": "Support and SRE personnel",
        "5200": "Professional services delivery", "5300": "Amortization of acquired intangibles (cost of product revenue)",
        "6000": "Salaries and benefits", "6050": "Stock-based compensation-related charges", "6100": "Software and tools",
        "6200": "Marketing programs", "6300": "Travel and entertainment", "6400": "Rent and facilities", "6500": "Professional fees",
        "6600": "Sales commissions", "6700": "R&D cloud environments", "6800": "Amortization of acquired intangibles (opex)",
        "7000": "Interest income", "7100": "Expenses (benefits) associated with acquisitions", "7200": "Restructuring",
        "7300": "Asset impairment related to office facility exits", "7500": "Income taxes"}


@functools.lru_cache(None)
def forecast_rows(opt=0.0, price=0.0, mix=0.0, host=0.0, ai=1.0, down=0.0):
    d = v.drivers()
    d.update(optimization_pct=opt, price_change=price, bc_mix_shift=mix, hosting_cost_change=host, ai_ramp=ai, top_customer_downsell=down)
    df = pd.DataFrame(fm.run(d, v.opening()))
    return df


@functools.lru_cache(None)
def gl_frame():
    a = pd.concat([pd.read_csv(os.path.join(D, "gl_actuals.csv"), dtype={"ACCOUNT_ID": str}),
                   pd.read_csv(os.path.join(D, "incoming", "gl_actuals_2027_01.csv"), dtype={"ACCOUNT_ID": str})]).assign(VERSION="ACTUAL")
    b = pd.read_csv(os.path.join(D, "budget_fy2027.csv"), dtype={"ACCOUNT_ID": str}).assign(VERSION="BUDGET_FY2027")
    pv = pd.read_csv(os.path.join(D, "plan_versions_fy2027.csv"), dtype={"ACCOUNT_ID": str})   # budget cases + forecast snapshots
    g = pd.concat([a, b, pv], ignore_index=True)
    g["PNL_LINE"] = [v.pnl_line(x, y) for x, y in zip(g.ACCOUNT_ID, g.DEPT_ID)]
    g["ADJ_TYPE"] = g.ACCOUNT_ID.map(ADJ)
    g["ACCOUNT_NAME"] = g.ACCOUNT_ID.map(ACCT)
    g["SORT_ORDER"] = g.ACCOUNT_ID.astype(int)
    return g


def q_adj():
    g = gl_frame()
    a = g[g.ADJ_TYPE.notna()].groupby(["VERSION", "PERIOD", "ADJ_TYPE", "PNL_LINE"], as_index=False).AMOUNT_USD.sum()
    f = forecast_rows()
    fr = [dict(VERSION="FORECAST_BASE", PERIOD=r.PERIOD, ADJ_TYPE=t, PNL_LINE=l, AMOUNT_USD=getattr(r, c))
          for r in f.itertuples() for c, (t, l) in FC_ADJ.items()]
    out = pd.concat([a, pd.DataFrame(fr)], ignore_index=True)
    out["ADJ_LABEL"] = out.ADJ_TYPE.map(lambda x: ADJ_LABEL[x][0])
    out["SORT_ORDER"] = out.ADJ_TYPE.map(lambda x: ADJ_LABEL[x][1])
    return out


def q_pnl():
    g = gl_frame()
    gaap = g.groupby(["VERSION", "PERIOD", "PNL_LINE"], as_index=False).AMOUNT_USD.sum()
    f = forecast_rows()
    fr = [dict(VERSION="FORECAST_BASE", PERIOD=r.PERIOD, PNL_LINE=l, AMOUNT_USD=getattr(r, c)) for r in f.itertuples() for c, l in FC_LINES.items()]
    gaap = pd.concat([gaap, pd.DataFrame(fr)], ignore_index=True)
    gaap = gaap[gaap.PNL_LINE.isin(LINES)]
    adj = q_adj().groupby(["VERSION", "PERIOD", "PNL_LINE"], as_index=False).AMOUNT_USD.sum().rename(columns={"AMOUNT_USD": "ADJ"})
    ng = gaap.merge(adj, how="left", on=["VERSION", "PERIOD", "PNL_LINE"]).fillna({"ADJ": 0})
    ng["AMOUNT_USD"] = ng.AMOUNT_USD - ng.ADJ
    out = pd.concat([gaap.assign(BASIS="GAAP"), ng.drop(columns="ADJ").assign(BASIS="NON_GAAP")], ignore_index=True)
    out["LINE_GROUP"] = out.PNL_LINE.map(LINES)
    return out


def q_gl():
    g = gl_frame()
    out = g.groupby(["VERSION", "PERIOD", "ACCOUNT_ID", "ACCOUNT_NAME", "SORT_ORDER", "DEPT_ID", "PNL_LINE"], dropna=False,
                    as_index=False).AMOUNT_USD.sum()
    out["ADJ_TYPE"] = out.ACCOUNT_ID.map(ADJ)
    fw = pd.read_csv(os.path.join(D, "system", "accounts.csv"), dtype=str).set_index("ACCOUNT_ID")["FAVORABLE_WHEN"]
    out["FAVORABLE_WHEN"] = out.ACCOUNT_ID.astype(str).map(fw)          # ADM.V_ACCOUNT_ATTR in the real stack
    return out


def q_kpi():
    rows = [dict(VERSION="ACTUAL", FISCAL_YEAR=y, NRR=n, CUSTOMERS_1M=c, G2000_CUSTOMERS=g2, RPO_USD=None, CRPO_USD=None, DEFERRED_REVENUE_USD=None)
            for y, n, c, g2 in [(2025, 1.2243, 4, 9), (2026, 1.2238, 6, 11), (2027, 1.2270, 8, 12)]]
    rows[-1].update(RPO_USD=37699489.55, CRPO_USD=19368322.10, DEFERRED_REVENUE_USD=5202900.48)
    return pd.DataFrame(rows)


def q_cons():
    c = pd.read_csv(os.path.join(D, "consumption_monthly.csv"))
    cu = pd.read_csv(os.path.join(D, "customers.csv"))
    m = c.merge(cu, on="CUSTOMER_ID")
    return m.groupby(["MONTH", "SIZE_TIER", "EDITION", "CLOUD"], as_index=False).agg(
        ACTIVE_CUSTOMERS=("CUSTOMER_ID", "nunique"), COMPUTE_CREDITS=("COMPUTE_CREDITS", "sum"), STORAGE_TB=("STORAGE_TB", "sum"),
        PRODUCT_REV_USD=("PRODUCT_REV_USD", "sum"), AI_REV_USD=("AI_REV_USD", "sum")).rename(columns={"MONTH": "PERIOD"})


def q_ml():
    f = forecast_rows().head(12)
    # Placeholder 90% band: Snowflake ML FORECAST cannot run offline. The band is set to the live FY2028 run, where the interval scaled to the
    # working forecast was 57,211 to 64,211 around 60,692 ($K), i.e. 0.9426x to 1.0580x the ML forecast. The live interval is authoritative.
    return pd.DataFrame(dict(PERIOD=f.PERIOD, PLAN_PRODUCT_REV=f.PRODUCT_REV, ML_FORECAST=f.PRODUCT_REV * 0.97,
                             ML_LOWER_90=f.PRODUCT_REV * 0.97 * 0.9426, ML_UPPER_90=f.PRODUCT_REV * 0.97 * 1.0580, CHECK_FLAG="WITHIN BAND"))


def q_anom():
    d = pd.read_csv(os.path.join(D, "daily_hosting_spend.csv"))
    d = d[d.SPEND_DATE >= "2026-01-01"].copy()
    d["FORECAST"] = d.groupby("CLOUD").AMOUNT_USD.transform(lambda s: s.rolling(14, min_periods=1).median())
    d["UPPER_BOUND"] = d.FORECAST * 1.6
    d["IS_ANOMALY"] = d.AMOUNT_USD > d.UPPER_BOUND
    d["DISTANCE"] = (d.AMOUNT_USD - d.UPPER_BOUND).clip(lower=0)
    return d


def q_roster():
    r = pd.read_csv(os.path.join(D, "headcount", "hc_roster.csv"))
    r["BASE_SALARY_USD"] = None      # masked for the app's read-only role, as in Snowflake
    r["SBC_GRANT_USD"] = None
    return r


def q_hires():
    h = hl.hc_monthly()
    a = h[(h.VERSION == "ACTUAL") & (h.PERIOD >= "2026-02-01")][["PERIOD", "DEPT_ID", "HIRES"]].rename(columns={"HIRES": "ACTUAL_HIRES"})
    p = pd.read_csv(os.path.join(D, "headcount", "hc_hiring_plan.csv"), parse_dates=["PERIOD"])
    m = a.merge(p, how="outer", on=["PERIOD", "DEPT_ID"]).fillna(0)
    m["FISCAL_YEAR"] = m.PERIOD.map(lambda x: x.year + 1 if x.month >= 2 else x.year)
    return m


def q_attr():
    h = hl.hc_monthly()
    a = pd.read_csv(os.path.join(D, "headcount", "hc_attrition_assumptions.csv"))
    g = h.groupby(["FISCAL_YEAR", "DEPT_ID"], as_index=False).ENDING_HEADCOUNT.mean().rename(columns={"ENDING_HEADCOUNT": "AVG_HEADCOUNT"})
    g = g.merge(a, on="DEPT_ID")
    g["EXPECTED_DEPARTURES"] = (g.AVG_HEADCOUNT * g.ANNUAL_ATTRITION_PCT).round(1)
    g["ACTUAL_DEPARTURES"] = 0
    return g


def q_recon():
    h = hl.hc_monthly()
    r = h[h.VERSION == "ACTUAL"].merge(hl.gl_people_cost(), on=["PERIOD", "DEPT_ID"])
    r = r.rename(columns={"PEOPLE_COST_USD": "ROSTER_PEOPLE_COST_USD"})
    r["DIFFERENCE_USD"] = r.GL_PEOPLE_COST_USD - r.ROSTER_PEOPLE_COST_USD
    return r


class _Result:
    def __init__(self, df):
        self.df = df

    def to_pandas(self):
        return self.df.copy()

    def collect(self):
        return [self.df.iloc[0].to_dict()]


class MockSession:
    def sql(self, q, params=None):
        import fpa_data as Q
        if q == Q.Q_SCENARIO:
            return _Result(forecast_rows(*[float(x) for x in params]))
        if q == Q.Q_AGENT:
            ans = {"content": [{"type": "text", "text": "In Q3 FY2027 the GAAP operating loss was $1.88M. Adding back SBC-related charges "
                                "($3.62M), amortization of acquired intangibles ($0.29M) and acquisition-related items ($0.02M) gives "
                                "non-GAAP operating income of $2.05M (16.4% of revenue)."},
                               {"type": "tool_result", "tool_result": {"content": [{"json": {"sql": "SELECT ... FROM semantic view"}}]}}]}
            return _Result(pd.DataFrame([{"R": json.dumps(ans)}]))
        table = {Q.Q_PNL: q_pnl, Q.Q_ADJ: q_adj, Q.Q_GL: q_gl, Q.Q_FORECAST: forecast_rows, Q.Q_KPI: q_kpi, Q.Q_CONS: q_cons,
                 Q.Q_ML: q_ml, Q.Q_ANOM: q_anom, Q.Q_HC: hl.hc_monthly, Q.Q_ROSTER: q_roster,
                 Q.Q_REQS: lambda: pd.read_csv(os.path.join(D, "headcount", "hc_open_reqs.csv")),
                 Q.Q_HIRES: q_hires, Q.Q_ATTR: q_attr, Q.Q_HC_RECON: q_recon}
        fn = table.get(q)
        if fn is None:
            raise KeyError("unmocked query")
        return _Result(fn())


_S = MockSession()


def get_active_session():
    return _S
