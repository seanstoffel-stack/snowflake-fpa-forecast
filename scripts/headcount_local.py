"""Offline mirror of sql/09c_headcount.sql (PLAN.HC_MONTHLY and PLAN.V_HC_GL_RECON) for expected values and the local app mock."""
import os
import pandas as pd

D = os.path.join(os.path.dirname(__file__), "..", "data")


def _fy(p):
    return p.year + 1 if p.month >= 2 else p.year


def hc_monthly() -> pd.DataFrame:
    ro = pd.read_csv(os.path.join(D, "headcount", "hc_roster.csv"), parse_dates=["START_DATE"])
    rq = pd.read_csv(os.path.join(D, "headcount", "hc_open_reqs.csv"), parse_dates=["PLANNED_START_MONTH"])
    ro["SRC"] = "EMP"
    rq = rq.rename(columns={"PLANNED_START_MONTH": "START_DATE"}).assign(SRC="REQ", SBC_VEST_YEARS=4)
    people = pd.concat([ro, rq], ignore_index=True)
    rows = []
    for p in pd.date_range("2023-02-01", "2028-01-01", freq="MS"):
        me = p + pd.offsets.MonthEnd(0)
        pp = people if p > pd.Timestamp("2027-01-01") else people[people.SRC == "EMP"]
        for dept, g in pp.groupby("DEPT_ID"):
            act = g[g.START_DATE <= me]
            cost = (act.BASE_SALARY_USD * (1 + act.BONUS_TARGET_PCT) * (1 + act.BENEFITS_LOAD_PCT) / 12 / 1.035 ** (2026 - p.year)).sum()
            rows.append(dict(VERSION="ACTUAL" if p <= pd.Timestamp("2027-01-01") else "WORKING_FORECAST", PERIOD=p,
                             FISCAL_YEAR=_fy(p), FISCAL_QUARTER=((p.month - 2) % 12) // 3 + 1, DEPT_ID=dept,
                             ENDING_HEADCOUNT=len(act), HIRES=int(((g.START_DATE >= p) & (g.START_DATE <= me)).sum()),
                             REQS_FILLED=int((act.SRC == "REQ").sum()), PEOPLE_COST_USD=float(cost),
                             SBC_RUN_RATE_USD=float((act.SBC_GRANT_USD / act.SBC_VEST_YEARS / 12).sum())))
    return pd.DataFrame(rows)


def gl_people_cost() -> pd.DataFrame:
    gl = pd.concat([pd.read_csv(os.path.join(D, "gl_actuals.csv")), pd.read_csv(os.path.join(D, "incoming", "gl_actuals_2027_01.csv"))])
    gl = gl[gl.ACCOUNT_ID.astype(str).isin(["6000", "5100", "5200"])]
    gl["PERIOD"] = pd.to_datetime(gl.PERIOD)
    return gl.groupby(["PERIOD", "DEPT_ID"], as_index=False).AMOUNT_USD.sum().rename(columns={"AMOUNT_USD": "GL_PEOPLE_COST_USD"})


if __name__ == "__main__":
    h = hc_monthly()
    r = h[h.VERSION == "ACTUAL"].merge(gl_people_cost(), on=["PERIOD", "DEPT_ID"])
    for fy, g in r.groupby("FISCAL_YEAR"):
        print("FY%d roster %.2f gl %.2f diff_pct %.4f" % (fy, g.PEOPLE_COST_USD.sum(), g.GL_PEOPLE_COST_USD.sum(),
              (g.GL_PEOPLE_COST_USD.sum() - g.PEOPLE_COST_USD.sum()) / g.PEOPLE_COST_USD.sum()))
    f27 = r[r.FISCAL_YEAR == 2027].groupby("DEPT_ID")[["PEOPLE_COST_USD", "GL_PEOPLE_COST_USD"]].sum()
    f27["pct"] = f27.GL_PEOPLE_COST_USD / f27.PEOPLE_COST_USD - 1
    print(f27.round(4))
    jan = h[h.PERIOD == "2027-01-01"]; jan28 = h[h.PERIOD == "2028-01-01"]
    print("HC Jan27", jan.ENDING_HEADCOUNT.sum(), "Jan28", jan28.ENDING_HEADCOUNT.sum(), "FY27 hires", h[h.FISCAL_YEAR == 2027].HIRES.sum(),
          "FY28 hires", h[h.FISCAL_YEAR == 2028].HIRES.sum(), "FY28 people cost %.2f" % h[h.FISCAL_YEAR == 2028].PEOPLE_COST_USD.sum())
    gl = pd.read_csv(os.path.join(D, "incoming", "gl_actuals_2027_01.csv"))
    print("SBC run-rate Jan27 %.2f vs GL Jan27 SBC %.2f" % (jan.SBC_RUN_RATE_USD.sum(), gl[gl.ACCOUNT_ID == 6050].AMOUNT_USD.sum()))
    plan = pd.read_csv(os.path.join(D, "headcount", "hc_hiring_plan.csv"))
    print("FY27 planned hires", plan[plan.PERIOD <= "2027-01-01"].PLANNED_HIRES.sum())
