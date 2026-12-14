"""Snowflake Jr. Finance & Accounting Suite - finance app modeled on Workday Adaptive Planning (Streamlit in Snowflake, synthetic data).

Layout: global filters in the left sidebar (version, fiscal year, time, level, basis, currency) and Adaptive-style
navigation: Reporting, Finance, Accounting, Admin, Assistant (one filter bar at the top, T.top_filters).

Security: runs with the app owner's read-only role (FPA_APP). Queries use bind parameters (fpa_data.py); no SQL,
tracebacks or debug output is shown; the app never writes data (what-ifs are session-only).
"""
from __future__ import annotations

import glob
import os

import altair as alt
import pandas as pd
import streamlit as st

import fpa_data as Q
import theme as T

st.set_page_config(page_title=T.APP_TITLE_SHORT, layout="wide", initial_sidebar_state="collapsed")
T.inject_css()

LINE_ORDER = ["Product revenue", "Professional services revenue", "Cost of product revenue", "Cost of professional services",
              "Sales and marketing", "Research and development", "General and administrative", "Interest income", "Income taxes"]
FC_LINES = {"PRODUCT_REV": "Product revenue", "SERVICES_REV": "Professional services revenue",
            "GAAP_PRODUCT_COGS": "Cost of product revenue", "GAAP_SERVICES_COGS": "Cost of professional services",
            "GAAP_SM_OPEX": "Sales and marketing", "GAAP_RND_OPEX": "Research and development",
            "GAAP_GA_OPEX": "General and administrative", "INTEREST_INCOME": "Interest income", "INCOME_TAX": "Income taxes"}
FC_ADJ = {"SBC_COGS_PRODUCT": ("SBC_RELATED", "Cost of product revenue"), "SBC_COGS_SERVICES": ("SBC_RELATED", "Cost of professional services"),
          "SBC_SM": ("SBC_RELATED", "Sales and marketing"), "SBC_RND": ("SBC_RELATED", "Research and development"),
          "SBC_GA": ("SBC_RELATED", "General and administrative"), "AMORT_COGS_PRODUCT": ("AMORT_INTANGIBLES", "Cost of product revenue"),
          "AMORT_SM": ("AMORT_INTANGIBLES", "Sales and marketing"), "AMORT_RND": ("AMORT_INTANGIBLES", "Research and development"),
          "ACQ_EXPENSE": ("ACQ_RELATED", "General and administrative"), "RESTRUCTURING": ("RESTRUCTURING", "General and administrative"),
          "IMPAIRMENT": ("OFFICE_IMPAIRMENT", "General and administrative")}
ADJ_LABELS = {"SBC_RELATED": "Stock-based compensation-related charges", "AMORT_INTANGIBLES": "Amortization of acquired intangibles",
              "ACQ_RELATED": "Acquisition-related expenses", "RESTRUCTURING": "Restructuring, net",
              "OFFICE_IMPAIRMENT": "Office exit impairment"}
SCN_DEFAULT = {"opt": 0.0, "price": 0.0, "mix": 0.0, "host": 0.0, "ai": 1.0, "down": 0.0}


# =============================================================== data shaping
@st.cache_data(ttl=600, show_spinner=False)
def forecast_frame(params: tuple | None = None) -> pd.DataFrame:
    return Q.scenario(*params) if params else Q.forecast()


def scenario_params() -> tuple:
    s = st.session_state.get("scn", SCN_DEFAULT)
    return (s["opt"], s["price"], s["mix"], s["host"], s["ai"], s["down"])


def long_from_forecast(fc: pd.DataFrame, version: str) -> pd.DataFrame:
    """Forecast rows -> long P&L frame: one non-adjusted row per line plus one row per adjustment type."""
    if fc.empty:
        return pd.DataFrame()
    rows = []
    for _, r in fc.iterrows():
        adj_by_line = {}
        for col, (t, line) in FC_ADJ.items():
            val = float(r.get(col, 0) or 0)
            if val:
                rows.append((version, r["PERIOD"], line, ADJ_LABELS[t], "ALL", t, val))
                adj_by_line[line] = adj_by_line.get(line, 0.0) + val
        for col, line in FC_LINES.items():
            rows.append((version, r["PERIOD"], line, line, "ALL", None, float(r.get(col, 0) or 0) - adj_by_line.get(line, 0.0)))
    return pd.DataFrame(rows, columns=["VERSION", "PERIOD", "PNL_LINE", "ACCOUNT", "DEPT_ID", "ADJ_TYPE", "AMOUNT"])


@st.cache_data(ttl=600, show_spinner=False)
def long_pnl(version: str, params: tuple | None = None) -> pd.DataFrame:
    """Unified long P&L: VERSION, PERIOD, PNL_LINE, ACCOUNT, DEPT_ID, ADJ_TYPE, AMOUNT (natural sign) + fiscal columns.
    GAAP = all rows; non-GAAP = rows without an adjustment type."""
    if version in T.GL_VERSIONS:
        g = Q.gl()
        if g.empty:
            return g
        g = g[(g["VERSION"] == version) & g["PNL_LINE"].isin(LINE_ORDER)]
        df = pd.DataFrame({"VERSION": version, "PERIOD": g["PERIOD"], "PNL_LINE": g["PNL_LINE"],
                           "ACCOUNT": g["ACCOUNT_NAME"], "DEPT_ID": g["DEPT_ID"],
                           "ADJ_TYPE": g["ADJ_TYPE"].where(g["ADJ_TYPE"].notna(), None), "AMOUNT": g["AMOUNT_USD"].astype(float)})
    else:
        df = long_from_forecast(forecast_frame(params if version == "SCENARIO" else None), version)
    return T.add_period_columns(df) if not df.empty else df


def version_frame(f: T.Filters) -> pd.DataFrame:
    return long_pnl(f.version, scenario_params() if f.version == "SCENARIO" else None)


def apply_basis(df: pd.DataFrame, basis: str) -> pd.DataFrame:
    return df if basis == "GAAP" else df[df["ADJ_TYPE"].isna()]


def col_label(df: pd.DataFrame, grain: str) -> pd.Series:
    return df[{"Month": "LBL_MONTH", "Quarter": "LBL_QUARTER", "Year": "LBL_YEAR"}[grain]]


def period_scope(df: pd.DataFrame, f: T.Filters) -> pd.DataFrame:
    return df if f.grain == "Year" else df[df["FY"] == f.fiscal_year]


def ordered_cols(df: pd.DataFrame, grain: str) -> list:
    tmp = df.assign(_c=col_label(df, grain)).groupby("_c")["PERIOD"].min().sort_values()
    return list(tmp.index)


def statement(df: pd.DataFrame, cols: list, with_accounts: bool, unit_total: bool = True, open_lines=None, arrows: bool = False) -> pd.DataFrame:
    """P&L statement rows (label, level, style, fmt) x period columns, from a long frame with a _c column.
    open_lines: statement lines whose accounts are shown even when with_accounts is off. arrows: prefix lines that have
    accounts with ▸ (closed) or ▾ (open); _node names the line so a click can open or close it."""
    piv = df.pivot_table(index=["PNL_LINE", "ACCOUNT"], columns="_c", values="AMOUNT", aggfunc="sum", fill_value=0.0)
    piv = piv.reindex(columns=cols, fill_value=0.0)
    line = piv.groupby(level=0).sum().reindex(LINE_ORDER, fill_value=0.0)
    out = []

    def add(label, vals, lvl=0, style="", fmt="money", node=None):
        out.append(dict(Line=label, _lvl=lvl, _style=style, _fmt=fmt, _node=node, **{c: vals.get(c, 0.0) for c in cols}))

    def lines(names, lvl=1):
        for n in names:
            sub = piv.loc[n] if n in piv.index.get_level_values(0) else None
            has_kids = sub is not None and (len(sub) > 1 or sub.index[0] != n)
            opened = has_kids and (with_accounts or (open_lines is not None and n in open_lines))
            add((("▾ " if opened else "▸ ") + n) if arrows and has_kids else n, line.loc[n], lvl, "", node=n if has_kids else None)
            if opened:
                for acct, vals in sub.iterrows():
                    if abs(vals).sum() > 0.5:
                        add(acct, vals, lvl + 1, "")

    rev = line.loc[["Product revenue", "Professional services revenue"]].sum()
    cor = line.loc[["Cost of product revenue", "Cost of professional services"]].sum()
    opx = line.loc[["Sales and marketing", "Research and development", "General and administrative"]].sum()
    gp, oi = rev - cor, rev - cor - opx
    ni = oi + line.loc["Interest income"] - line.loc["Income taxes"]
    safe = rev.replace(0, float("nan"))
    add("Revenue", {}, 0, "hdr"); lines(["Product revenue", "Professional services revenue"]); add("Total revenue", rev, 0, "sub")
    add("Cost of revenue", {}, 0, "hdr"); lines(["Cost of product revenue", "Cost of professional services"]); add("Total cost of revenue", cor, 0, "sub")
    add("Gross profit", gp, 0, "tot"); add("Gross margin %", gp / safe, 1, "pct", "pct")
    add("Operating expenses", {}, 0, "hdr"); lines(["Sales and marketing", "Research and development", "General and administrative"])
    add("Total operating expenses", opx, 0, "sub")
    add("Operating income (loss)", oi, 0, "tot"); add("Operating margin %", oi / safe, 1, "pct", "pct")
    add("Other", {}, 0, "hdr"); lines(["Interest income", "Income taxes"])
    add("Net income (loss)", ni, 0, "tot")
    return pd.DataFrame(out)


def totals(df: pd.DataFrame) -> dict:
    s = df.groupby("PNL_LINE")["AMOUNT"].sum().reindex(LINE_ORDER, fill_value=0.0)
    rev = s["Product revenue"] + s["Professional services revenue"]
    cor = s["Cost of product revenue"] + s["Cost of professional services"]
    opx = s["Sales and marketing"] + s["Research and development"] + s["General and administrative"]
    oi = rev - cor - opx
    return dict(rev=rev, prod=s["Product revenue"], pgp=s["Product revenue"] - s["Cost of product revenue"], gp=rev - cor,
                opx=opx, oi=oi, ni=oi + s["Interest income"] - s["Income taxes"], lines=s)


def ctx(f: T.Filters) -> str:
    return f.context + "  ·  " + f.unit


def need(df: pd.DataFrame, msg: str = "No data for the selected filters.") -> bool:
    if df is None or df.empty:
        T.empty_state(msg)
        return False
    return True


# =============================================================== charts
def waterfall(steps: list, unit: str, title: str = "") -> alt.Chart:
    """steps: [(label, value, kind)] kind in start/delta/end. Classic layout: navy totals, green favorable, red unfavorable;
    dark value labels sit outside (above) the bars."""
    rows, run = [], 0.0
    for i, (lbl, val, kind) in enumerate(steps):
        val = float(val) / T.UNITS[unit]
        if kind == "delta":
            y0, y1, run = run, run + val, run + val
            color = "Favorable" if val >= 0 else "Unfavorable"
        else:
            y0, y1, run = 0.0, val, val
            color = "Total"
        rows.append(dict(i=i, step=lbl, y0=y0, y1=y1, ytop=max(y0, y1), color=color, amount=T.fmt_num(val * T.UNITS[unit], unit)))
    d = pd.DataFrame(rows)
    order = list(d["step"])
    n = max(len(order), 1)
    wrap = 14 if n > 6 else 22
    lo, hi = min(0.0, float(d[["y0", "y1"]].min().min())), max(0.0, float(d[["y0", "y1"]].max().max()))
    span = (hi - lo) or 1.0
    ydom = [lo - (0.06 * span if lo < 0 else 0.0), hi + 0.14 * span]   # headroom so outside labels are never clipped
    enc_x = alt.X("step:N", sort=order, title=None, scale=alt.Scale(paddingInner=0.3, paddingOuter=0.25),
                  axis=alt.Axis(labelAngle=0, labelLimit=150, labelPadding=8, labelOverlap=False,
                                labelExpr="split(datum.label, ' ')" if n <= 7 else "datum.label"))
    bars = alt.Chart(d).mark_bar().encode(
        x=enc_x, y=alt.Y("y0:Q", title=unit, scale=alt.Scale(domain=ydom, nice=False), axis=alt.Axis(format=T.axis_format(unit), tickCount=6)), y2="y1:Q",
        color=alt.Color("color:N", scale=alt.Scale(domain=["Total", "Favorable", "Unfavorable"], range=[T.NAVY, T.FAV, T.UNFAV]),
                        legend=alt.Legend(orient="top", title=None, symbolType="square")),
        tooltip=["step", "amount"])
    text = alt.Chart(d).mark_text(dy=-9, fontSize=11, fontWeight="bold", color=T.TEXT).encode(x=enc_x, y=alt.Y("ytop:Q", scale=alt.Scale(domain=ydom, nice=False)), text="amount:N")
    rule = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#8A999E").encode(y="y:Q")
    return (rule + bars + text).properties(title=title)


# =============================================================== pages
def page_dashboard():
    f = T.get_filters()
    T.page_header("Executive dashboard", "Dashboards", ctx(f))
    fy = f.fiscal_year
    act, bud, fc = long_pnl("ACTUAL"), long_pnl("BUDGET_FY2027"), long_pnl("FORECAST_BASE")
    if not need(act, "Financial data is not loaded yet. Run the setup scripts through sql/14."):
        return
    allv = pd.concat([act, fc], ignore_index=True)
    src = allv[allv["FY"].isin([fy, fy - 1])]
    cur, prev = apply_basis(src[src["FY"] == fy], "GAAP"), src[src["FY"] == fy - 1]
    tg, tp = totals(cur), totals(prev)
    tn = totals(apply_basis(src[src["FY"] == fy], "NON_GAAP"))
    fcd = Q.forecast()
    hc = Q.hc_monthly()
    kpi = Q.kpi_annual()
    nrr = None
    if not kpi.empty:
        k = kpi[(kpi["FISCAL_YEAR"] == fy) & (kpi["VERSION"] == ("ACTUAL" if fy <= 2027 else "FORECAST_BASE"))]
        nrr = float(k["NRR"].iloc[0]) if not k.empty and pd.notna(k["NRR"].iloc[0]) else None
    fcf_lbl, fcf_val = "Free cash flow", None
    if not fcd.empty:
        y = fcd[fcd["FISCAL_YEAR"] == max(fy, 2028)]
        fcf_val = y["FREE_CASH_FLOW"].sum()
        if fy <= 2027:
            fcf_lbl = "FCF (FY2028 forecast)"
    end_hc, avg_hc = None, None
    if not hc.empty and fy <= 2028:
        h = hc[hc["FISCAL_YEAR"] == fy].groupby("PERIOD")["ENDING_HEADCOUNT"].sum()
        end_hc, avg_hc = (float(h.iloc[-1]), float(h.mean())) if len(h) else (None, None)
    elif not fcd.empty:
        h = fcd[fcd["FISCAL_YEAR"] == fy]["HEADCOUNT"]
        end_hc, avg_hc = float(h.iloc[-1]), float(h.mean())
    growth = tg["prod"] / tp["prod"] - 1 if tp["prod"] else None
    T.kpi_tiles([
        {"label": "Revenue FY%d" % fy, "value": T.fmt_num(tg["rev"], "$K"), "delta": "%s YoY" % T.fmt_pct(tg["rev"] / tp["rev"] - 1) if tp["rev"] else ""},
        {"label": "Product revenue growth", "value": T.fmt_pct(growth) if growth is not None else "–", "good": (growth or 0) > 0},
        {"label": "Net revenue retention", "value": T.fmt_pct(nrr, 0) if nrr else "–"},
        {"label": "GAAP operating margin", "value": T.fmt_pct(tg["oi"] / tg["rev"]) if tg["rev"] else "–", "good": tg["oi"] > 0},
        {"label": "Non-GAAP operating margin", "value": T.fmt_pct(tn["oi"] / tn["rev"]) if tn["rev"] else "–", "good": tn["oi"] > 0},
        {"label": fcf_lbl, "value": T.fmt_num(fcf_val, "$K") if fcf_val is not None else "–"},
        {"label": "Ending headcount", "value": T.fmt_count(end_hc) if end_hc else "–"},
        {"label": "Revenue per employee", "value": T.fmt_num(tg["rev"] / avg_hc, "$K") if avg_hc else "–"},
    ])
    c1, c2 = st.columns([3, 2])
    with c1:
        T.card_title("Revenue: actual, budget and working forecast (monthly)")
        parts = []
        for name, d in (("Actual", act), ("Budget FY2027", bud), ("Working Forecast", fc)):
            if not d.empty:
                r = d[d["PNL_LINE"].isin(["Product revenue", "Professional services revenue"])].groupby("PERIOD")["AMOUNT"].sum().reset_index()
                parts.append(r.assign(Version=name))
        rv = pd.concat(parts)
        rv["Value"] = rv["AMOUNT"] / T.UNITS[f.unit]
        ch = alt.Chart(rv).mark_line(strokeWidth=2.8).encode(
            x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")),
            y=alt.Y("Value:Q", title=f.unit, axis=alt.Axis(format=T.axis_format(f.unit))),
            color=alt.Color("Version:N", scale=alt.Scale(domain=list(T.VERSION_COLORS)[:3], range=list(T.VERSION_COLORS.values())[:3])),
            strokeDash=alt.StrokeDash("Version:N", scale=alt.Scale(domain=list(T.VERSION_DASH)[:3], range=list(T.VERSION_DASH.values())[:3])),
            tooltip=[alt.Tooltip("PERIOD:T", format="%Y-%m-%d"), "Version:N", alt.Tooltip("Value:Q", format=",.1f")])
        T.show_chart(ch, 300, "stroke")
    with c2:
        T.card_title("FY2027 operating income: budget to actual (%s)" % f.basis_label.replace("Side by side", "GAAP"))
        b = "NON_GAAP" if f.basis == "NON_GAAP" else "GAAP"
        if not bud.empty:
            ta, tb = totals(apply_basis(act[act["FY"] == 2027], b)), totals(apply_basis(bud[bud["FY"] == 2027], b))
            steps = [("Budget", tb["oi"], "start")]
            for lbl, names, sign in (("Revenue", ["Product revenue", "Professional services revenue"], 1),
                                     ("Cost of revenue", ["Cost of product revenue", "Cost of professional services"], -1),
                                     ("S&M", ["Sales and marketing"], -1), ("R&D", ["Research and development"], -1),
                                     ("G&A", ["General and administrative"], -1)):
                steps.append((lbl, sign * T.foot_var(ta["lines"][names].sum(), tb["lines"][names].sum()), "delta"))
            steps.append(("Actual", ta["oi"], "end"))
            T.show_chart(waterfall(steps, f.unit), 340)
    c3, c4 = st.columns(2)
    with c3:
        T.card_title("Operating expenses by department, FY%d" % min(fy, 2027))
        g = Q.gl()
        if need(g):
            o = g[(g["VERSION"] == "ACTUAL") & (g["PERIOD"].map(T.fiscal_year) == min(fy, 2027)) & (g["DEPT_ID"] != "CORP")
                  & g["PNL_LINE"].isin(["Sales and marketing", "Research and development", "General and administrative",
                                        "Cost of product revenue", "Cost of professional services"])]
            o = o.groupby("DEPT_ID")["AMOUNT_USD"].sum().reset_index()
            o["Department"] = o["DEPT_ID"].map(T.DEPT_NAMES)
            o["Value"] = o["AMOUNT_USD"] / T.UNITS[f.unit]
            ch = alt.Chart(o).mark_bar(color=T.BLUE, size=22).encode(
                y=alt.Y("Department:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)), x=alt.X("Value:Q", title=f.unit, axis=alt.Axis(format=T.axis_format(f.unit))),
                tooltip=["Department", alt.Tooltip("Value:Q", format=",.1f")])
            T.show_chart(ch, 260)
    with c4:
        T.card_title("Headcount: actual and working forecast")
        if need(hc, "Headcount data is not loaded yet (sql/09c_headcount.sql)."):
            h = hc.groupby(["PERIOD", "DEPT_ID"])["ENDING_HEADCOUNT"].sum().reset_index()
            h["Department"] = h["DEPT_ID"].map(T.DEPT_NAMES)
            ch = alt.Chart(h[h["PERIOD"] >= "2024-02-01"]).mark_area(opacity=0.9).encode(
                x=alt.X("PERIOD:T", title=None, axis=T.month_axis()), y=alt.Y("ENDING_HEADCOUNT:Q", title="Employees", stack=True),
                color=alt.Color("Department:N", scale=alt.Scale(range=T.PALETTE), legend=alt.Legend(title="Department")),
                tooltip=["Department", "ENDING_HEADCOUNT", alt.Tooltip("PERIOD:T", format="%b %Y")])
            rule = alt.Chart(pd.DataFrame({"x": [pd.Timestamp("2027-02-01")]})).mark_rule(strokeDash=[4, 3], color=T.GREY).encode(x="x:T")
            T.show_chart(ch + rule, 260)
            T.note("Each band is ending headcount by department. The dashed line is February 2027: actuals are to the left, and the working forecast is to the right.")
    T.note(T.as_of())


def click_grid(out: pd.DataFrame, show: list, key: str, on_node, unit_label: str = "$K", max_height: int = 1400, pct_cols=(), count_cols=(),
               qtr_cols=(), year_cols=(), total_suffix: str = " total") -> None:
    """A statement-style table where clicking a row that has a _node (a ▸/▾ line) calls on_node(node).
    Rows keep their formats (_fmt money/pct, _style hdr/sub/tot) and indent (_lvl).
    qtr_cols / year_cols are total columns among monthly ones: shaded and bold, with "total" in the header, so they read as totals."""
    ss = st.session_state
    nodes = list(out["_node"]) if "_node" in out else [None] * len(out)
    tkey = "%s_g%d" % (key, ss.get(key + "_gn", 0))

    def _click():
        ev = ss.get(tkey)
        sel = ev["selection"] if ev else {}
        rows = list(sel.get("rows", [])) + [c[0] for c in sel.get("cells", [])]
        nd = nodes[rows[0]] if rows and rows[0] < len(nodes) else None
        if nd:
            on_node(nd)
        ss[key + "_gn"] = ss.get(key + "_gn", 0) + 1   # new table key: clears the highlight so every click registers

    out = out.reset_index(drop=True)
    disp = out[["Line"] + list(show)].copy()
    if "_style" in out:
        disp.loc[out["_style"] == "hdr", list(show)] = 0.0   # header rows show blank cells (a null would print as "None")
    blank = disp[list(show)].isna()                          # other empty cells: hold 0.0, shown blank below
    disp[list(show)] = disp[list(show)].fillna(0.0)
    disp["Line"] = [("\u00a0" * 4 * int(lv)) + str(x) for x, lv in zip(disp["Line"], out["_lvl"])]
    style = out["_style"].fillna("") if "_style" in out else pd.Series("", index=out.index)
    fmt = out["_fmt"].fillna("money") if "_fmt" in out else pd.Series("money", index=out.index)
    sty = disp.style
    for kind, fn in (("money", lambda v: T.fmt_num(v)), ("pct", lambda v: T.fmt_pct(v)), ("count", lambda v: T.fmt_count(v, 0))):
        idx = [i for i in out.index if fmt[i] == kind and style[i] != "hdr"]
        if idx:
            sty = sty.format(fn, subset=pd.IndexSlice[idx, list(show)])
    pcs = [c for c in pct_cols if c in show]
    if pcs:
        sty = sty.format(lambda v: T.fmt_pct(v), subset=pd.IndexSlice[list(out.index), pcs])
    ccs = [c for c in count_cols if c in show]
    if ccs:
        sty = sty.format(lambda v: T.fmt_count(v, 0), subset=pd.IndexSlice[list(out.index), ccs])
    hdr = [i for i in out.index if style[i] == "hdr"]
    if hdr:
        sty = sty.format(lambda v: "", subset=pd.IndexSlice[hdr, list(show)])
    for c in show:
        rows_ = [i for i in out.index if blank.at[i, c]]
        if rows_:
            sty = sty.format(lambda v: "", subset=pd.IndexSlice[rows_, [c]])
    shade = {"hdr": "font-weight: 700; color: #11365F", "sub": "background-color: #EEF3F8; font-weight: 600",
             "tot": "background-color: #DDE6F0; font-weight: 700", "pct": "font-style: italic; color: #5B6B7F"}
    sty = sty.apply(lambda r: [shade.get(style[r.name], "")] * len(r), axis=1)
    qcs = [c for c in qtr_cols if c in show]
    ycs = [c for c in year_cols if c in show]
    if qcs:   # quarter totals: light blue and bold; deeper on subtotal rows so the row shading still shows
        sty = sty.apply(lambda col: ["background-color: %s; font-weight: 700; color: #11365F" % ("#C9DAEE" if style[i] in ("sub", "tot") else "#E1EBF7")
                                     for i in col.index], subset=qcs)
    if ycs:   # year total: the strongest column
        sty = sty.apply(lambda col: ["background-color: %s; font-weight: 800; color: #0B2545" % ("#A9C3E3" if style[i] in ("sub", "tot") else "#C4D7EE")
                                     for i in col.index], subset=ycs)
    cfg = {"Line": st.column_config.TextColumn("Line (%s)" % unit_label, width="medium" if T.is_phone() else "large", pinned=True)}
    for c in qcs + ycs:
        cfg[c] = st.column_config.Column(c + total_suffix)
    st.dataframe(sty, hide_index=True, use_container_width=True, column_config=cfg, on_select=_click,
                 selection_mode=["single-row", "single-cell"], key=tkey, height=min(38 + 35 * len(disp), max_height))


def pnl_compare(frames: dict, key: str, diff=None) -> pd.DataFrame:
    """Income-statement layout with one column per version (frames: label -> long P&L frame). Lines open to their accounts like the
    Income statement: click a ▸ line, or turn on Show account detail. diff=(a, b, label) adds a footed change column a - b."""
    ss = st.session_state
    labels = [k for k, d in frames.items() if d is not None and not d.empty]
    if not labels:
        T.empty_state()
        return pd.DataFrame()
    df = pd.concat([frames[k].assign(_c=k) for k in labels], ignore_index=True)
    ss.setdefault(key + "_open", [])
    ss.setdefault(key + "_all", False)
    show_all = st.toggle("Show account detail", key=key + "_all", help="Shows the accounts under every line. Or click a ▸ line to open just that one.")
    clickable = True   # triangles work on phones too (the line column is pinned and narrower there)
    stmt = statement(df, labels, show_all, open_lines=set(ss[key + "_open"]), arrows=clickable)
    nodes = [x for x in stmt["_node"].dropna().unique()]
    show = list(labels)
    if diff and diff[0] in labels and diff[1] in labels:
        a, b, lab = diff
        stmt[lab] = [None if r["_style"] == "hdr" else ((r[a] - r[b]) if r["_fmt"] == "pct" else T.foot_var(r[a], r[b])) for _, r in stmt.iterrows()]
        stmt[lab] = stmt[lab].astype(float)
        show.append(lab)

    def _toggle(n):
        cur = set(nodes) if ss.get(key + "_all") else set(ss.get(key + "_open", []))
        cur ^= {n}
        ss[key + "_all"] = False
        ss[key + "_open"] = sorted(cur)

    if clickable:
        click_grid(stmt, show, key, _toggle)
        st.caption("Click a ▸ line to show its accounts and ▾ to hide them, or turn on Show account detail for every line.")
    else:
        T.render_grid(stmt, "Line", show, unit="$K", level_col="_lvl", style_col="_style", fmt_col="_fmt", max_height=1400)
    return stmt


@st.cache_data(ttl=600, show_spinner=False)
def _account_mix() -> pd.DataFrame:
    """Each account's share of its P&L line in the FY2027 Base budget (non-GAAP rows), used to show forecast lines by account."""
    b = long_pnl("BUDGET_FY2027")
    if b is None or b.empty:
        return pd.DataFrame(columns=["PNL_LINE", "ACCOUNT", "SHARE"])
    b = b[(b["FY"] == 2027) & b["ADJ_TYPE"].isna()]
    m = b.groupby(["PNL_LINE", "ACCOUNT"])["AMOUNT"].sum().reset_index()
    tot = m.groupby("PNL_LINE")["AMOUNT"].transform("sum")
    m["SHARE"] = m["AMOUNT"] / tot.where(tot != 0)
    return m.dropna(subset=["SHARE"])[["PNL_LINE", "ACCOUNT", "SHARE"]]


def with_accounts(d: pd.DataFrame) -> pd.DataFrame:
    """Forecast P&L lines (planned by line) split to accounts by the FY2027 Base budget mix; adjustment rows stay as they are. Line totals are unchanged."""
    if d is None or d.empty:
        return d
    mix = _account_mix()
    base, adj = d[d["ADJ_TYPE"].isna()], d[d["ADJ_TYPE"].notna()]
    have = set(mix["PNL_LINE"])
    split = base[base["PNL_LINE"].isin(have)].drop(columns=["ACCOUNT"]).merge(mix, on="PNL_LINE")
    split["AMOUNT"] = split["AMOUNT"] * split["SHARE"]
    return pd.concat([split.drop(columns=["SHARE"]), base[~base["PNL_LINE"].isin(have)], adj], ignore_index=True)


def page_pnl():
    f = T.get_filters()
    T.page_header("Income statement", "Reports", ctx(f))
    df = version_frame(f)
    if not need(df):
        return
    if f.dept and f.version in T.GL_VERSIONS:
        df = df[df["DEPT_ID"] == f.dept]
    elif f.dept:
        T.note("Department detail is available for Actual and Budget; the forecast is planned by function.")
    # Opens at the summary line level. Click a ▸ line to show its accounts, or turn on Show account detail for all of them.
    ss = st.session_state
    ss.setdefault("pnl_open", [])
    ss.setdefault("pnl_all", False)
    show_accts = st.toggle("Show account detail", key="pnl_all", help="Shows the accounts under every line. Or click a ▸ line to open just that one.")
    clickable = True   # triangles work on phones too (the line column is pinned and narrower there)
    open_lines = set(ss["pnl_open"])

    def _toggle_line(n):
        allnodes = ss.get("pnl_nodes", [])
        cur = set(allnodes) if ss.get("pnl_all") else set(ss.get("pnl_open", []))
        cur ^= {n}
        ss["pnl_all"] = False
        ss["pnl_open"] = sorted(cur)

    df = period_scope(df, f)
    if f.basis == "BOTH":
        df = df.assign(_c="")
        g = statement(df.assign(_c="GAAP"), ["GAAP"], show_accts, open_lines=open_lines, arrows=clickable)
        n = statement(apply_basis(df, "NON_GAAP").assign(_c="Non-GAAP"), ["Non-GAAP"], show_accts, open_lines=open_lines, arrows=clickable)
        m = g.merge(n[["Line", "_lvl", "Non-GAAP"]].drop_duplicates(["Line", "_lvl"]), on=["Line", "_lvl"], how="left")
        m["Adjustments"] = m["Non-GAAP"] - m["GAAP"]
        m.loc[m["_fmt"] == "pct", "Adjustments"] = m["Non-GAAP"] - m["GAAP"]
        ss["pnl_nodes"] = [x for x in m["_node"].dropna().unique()]
        if clickable:
            click_grid(m, ["GAAP", "Adjustments", "Non-GAAP"], "pnl_both", _toggle_line)
        else:
            T.render_grid(m, "Line", ["GAAP", "Adjustments", "Non-GAAP"], unit=f.unit, level_col="_lvl", style_col="_style",
                          fmt_col="_fmt", total_cols=["Non-GAAP"])
        T.note("FY%d. Adjustments follow Snowflake's non-GAAP categories (SBC-related, amortization, acquisition, restructuring, impairment)." % f.fiscal_year)
        return
    df = apply_basis(df, f.basis)
    fycol = None
    if f.grain == "Year":
        df = df.assign(_c=col_label(df, "Year"))
        cols = ordered_cols(df, "Year")
        stmt = statement(df, cols, show_accts, open_lines=open_lines, arrows=clickable)
    else:
        # Columns like a reporting system: pick months, quarters and the year; months run in order, each quarter follows its
        # three months, and the full year comes last.
        dflt = ["Months", "Quarters", "Year"] if f.grain == "Month" else ["Quarters", "Year"]
        pick = (st.segmented_control("Columns", ["Months", "Quarters", "Year"], selection_mode="multi", default=dflt, key="pnl_cols_%s" % f.grain,
                                     help="Choose any mix. Months run in order, each quarter total follows its three months, and the year total is last.")
                or ["Year"])
        df = df.assign(_c=lambda d: pd.to_datetime(d["LBL_MONTH"]).dt.strftime("%b %Y"))
        mcols = list(df.groupby("_c")["PERIOD"].min().sort_values().index)
        qmap = df.groupby("_c")["LBL_QUARTER"].first()
        stmt = statement(df, mcols, show_accts, open_lines=open_lines, arrows=clickable)
        fycol = "FY%d" % f.fiscal_year
        cols, aggs = [], []
        for q in list(dict.fromkeys(qmap.reindex(mcols))):
            ms = [m for m in mcols if qmap[m] == q]
            stmt[q] = stmt[ms].sum(axis=1)
            aggs.append(q)
            if "Months" in pick:
                cols += ms
            if "Quarters" in pick:
                cols.append(q)
        stmt[fycol] = stmt[mcols].sum(axis=1)
        aggs.append(fycol)
        if "Year" in pick or not cols:
            cols.append(fycol)
        for c in aggs:   # margins on quarter and year columns are recomputed, not summed
            rev = stmt.loc[stmt["Line"] == "Total revenue", c].iloc[0]
            for lbl, num in (("Gross margin %", "Gross profit"), ("Operating margin %", "Operating income (loss)")):
                stmt.loc[stmt["Line"] == lbl, c] = stmt.loc[stmt["Line"] == num, c].iloc[0] / rev if rev else None
    ss["pnl_nodes"] = [x for x in stmt["_node"].dropna().unique()]
    phone_compact = T.is_phone() and f.grain != "Year" and len(cols) > 4
    if phone_compact and not st.toggle("Show the columns by %s" % f.grain.lower(), value=False, key="pnl_phone_cols",
                                       help="Off: a compact view with the full-year total, the budget and the variance. On: every %s." % f.grain.lower()):
        fycol = "FY%d" % f.fiscal_year
        bud = None
        if f.fiscal_year == 2027:
            b = long_pnl("BUDGET_FY2027")
            if not b.empty:
                b = b[b["FY"] == 2027]
                if f.dept:
                    b = b[b["DEPT_ID"] == f.dept]
                b = apply_basis(b, f.basis).assign(_c="Budget")
                bud = statement(b, ["Budget"], show_accts, open_lines=open_lines, arrows=clickable) if not b.empty else None
        comp = stmt[["Line", "_lvl", "_style", "_fmt", "_node", fycol]].copy()
        show = [fycol]
        if bud is not None and not bud.empty:
            bmap = {(r["Line"], r["_lvl"]): r["Budget"] for _, r in bud.iterrows()}
            comp["Budget"] = [bmap.get((r["Line"], r["_lvl"])) for _, r in comp.iterrows()]
            var = []
            for _, r in comp.iterrows():
                bv = r["Budget"]
                if r["_style"] == "hdr" or bv is None or pd.isna(bv) or pd.isna(r[fycol]):
                    var.append(None)
                elif r["_fmt"] == "pct":
                    var.append(float(r[fycol]) - float(bv))
                else:
                    var.append(T.foot_var(r[fycol], bv))
            comp["Var vs budget"] = var
            show += ["Budget", "Var vs budget"]
        click_grid(comp, show, "pnl_ph", _toggle_line)
        T.note("Compact phone view: full-year total%s. Variance = rounded %s minus rounded budget, in $K. Turn on the switch above for the columns by %s."
               % (" with the FY2027 budget and the variance to it" if len(show) > 1 else "", f.version_label.lower(), f.grain.lower()))
    else:
        if len(cols) > 8 and not phone_compact:
            T.note("The statement is wider than the screen: scroll sideways inside the table to see every month. The line name stays pinned while you scroll; quarter totals follow their months and the full year is last.")
        if clickable:
            qtot, ytot = [], []   # total columns among months/quarters are shaded and bold so they don't read as months
            if f.grain != "Year" and len(cols) > 1:
                if "Months" in pick:
                    qtot = [c for c in cols if c in aggs[:-1]]
                ytot = [fycol] if fycol in cols else []
            click_grid(stmt, cols, "pnl", _toggle_line, qtr_cols=qtot, year_cols=ytot)
            st.caption("Click a ▸ line to show its accounts and ▾ to hide them, or turn on Show account detail for every line.")
        else:
            T.render_grid(stmt, "Line", cols, unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt",
                          total_cols=[fycol] if fycol else cols[-1:], max_height=1400)
    csv = stmt.assign(Line=stmt["Line"].str.replace(r"^[▸▾] ", "", regex=True))[["Line"] + list(cols)].to_csv(index=False).encode()
    st.download_button("Export to CSV", csv, file_name="income_statement.csv", mime="text/csv")


def page_gaap():
    f = T.get_filters()
    T.page_header("GAAP vs non-GAAP", "Reports", ctx(f))
    df = version_frame(f)
    if not need(df):
        return
    if f.dept and f.version in T.GL_VERSIONS:
        df = df[df["DEPT_ID"] == f.dept]
    fyd = df[df["FY"] == f.fiscal_year]
    qs = ["Full year"] + ["Q%d" % q for q in sorted(fyd["FQ"].unique())]
    default = "Q3" if f.fiscal_year == 2027 and "Q3" in qs else "Full year"
    per = st.segmented_control("Period", qs, default=default, key="gaap_q") or "Full year"
    sel = fyd if per == "Full year" else fyd[fyd["FQ"] == int(per[1])]
    pct = st.toggle("Show % of revenue", value=False)
    g, n = totals(sel), totals(apply_basis(sel, "NON_GAAP"))
    T.kpi_tiles([
        {"label": "Product gross margin · GAAP", "value": T.fmt_pct(g["pgp"] / g["prod"]) if g["prod"] else "–"},
        {"label": "Product gross margin · non-GAAP", "value": T.fmt_pct(n["pgp"] / n["prod"]) if n["prod"] else "–"},
        {"label": "Operating margin · GAAP", "value": T.fmt_pct(g["oi"] / g["rev"]) if g["rev"] else "–", "good": g["oi"] > 0},
        {"label": "Operating margin · non-GAAP", "value": T.fmt_pct(n["oi"] / n["rev"]) if n["rev"] else "–", "good": n["oi"] > 0},
        {"label": "Total adjustments", "value": T.fmt_num(n["oi"] - g["oi"], f.unit)},
    ])
    gs = statement(sel.assign(_c="GAAP"), ["GAAP"], False)
    ns = statement(apply_basis(sel, "NON_GAAP").assign(_c="Non-GAAP"), ["Non-GAAP"], False)
    m = gs.merge(ns[["Line", "Non-GAAP"]], on="Line")
    m["Adjustments"] = m["Non-GAAP"] - m["GAAP"]
    cols = ["GAAP", "Adjustments", "Non-GAAP"]
    if pct:
        rev = m.loc[m["Line"] == "Total revenue", "GAAP"].iloc[0] or float("nan")
        for c in ("GAAP", "Non-GAAP"):
            m[c + " %"] = m[c] / rev
        cols += ["GAAP %", "Non-GAAP %"]
    c1, c2 = st.columns([3, 2])
    with c1:
        T.card_title("%s %s" % (per if per != "Full year" else "", "FY%d" % f.fiscal_year))
        html_rows = m.copy()
        T.render_grid(html_rows[[c for c in m.columns if not c.endswith(" %")]], "Line", ["GAAP", "Adjustments", "Non-GAAP"], unit=f.unit,
                      level_col="_lvl", style_col="_style", fmt_col="_fmt", total_cols=["Non-GAAP"])
        if pct:
            pr = m[m["_fmt"] != "pct"][["Line", "_lvl", "_style", "GAAP %", "Non-GAAP %"]].assign(_fmt="pct")
            T.render_grid(pr, "Line", ["GAAP %", "Non-GAAP %"], level_col="_lvl", style_col="_style", fmt_col="_fmt", max_height=420)
    with c2:
        T.card_title("Operating margin by quarter")
        q = []
        for (fy_, fq_), d in df.groupby(["FY", "FQ"]):
            a, b = totals(d), totals(apply_basis(d, "NON_GAAP"))
            if a["rev"]:
                q += [dict(Q="FY%s Q%d" % (str(fy_)[2:], fq_), o=fy_ * 10 + fq_, Basis="GAAP", m=a["oi"] / a["rev"]),
                      dict(Q="FY%s Q%d" % (str(fy_)[2:], fq_), o=fy_ * 10 + fq_, Basis="Non-GAAP", m=b["oi"] / b["rev"])]
        qd = pd.DataFrame(q)
        if need(qd):
            ch = alt.Chart(qd).mark_line(point=True, strokeWidth=2).encode(
                x=alt.X("Q:N", sort=alt.SortField("o"), title=None, axis=alt.Axis(labelAngle=-45)),
                y=alt.Y("m:Q", title="Operating margin", axis=alt.Axis(format="%")),
                color=alt.Color("Basis:N", scale=alt.Scale(domain=["GAAP", "Non-GAAP"], range=[T.NAVY, T.SKY])),
                tooltip=["Q", "Basis", alt.Tooltip("m:Q", format=".1%")])
            zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=T.GREY).encode(y="y:Q")
            T.show_chart(zero + ch, 330, "stroke")


def page_bridge():
    f = T.get_filters()
    T.page_header("GAAP to non-GAAP bridge", "Reports", ctx(f))
    df = version_frame(f)
    if not need(df):
        return
    fyd = df[df["FY"] == f.fiscal_year]
    c1, c2, c3 = st.columns([2, 2, 3])
    qs = ["Full year"] + ["Q%d" % q for q in sorted(fyd["FQ"].unique())]
    per = c1.segmented_control("Period", qs, default="Q3" if (f.fiscal_year == 2027 and "Q3" in qs) else "Full year", key="br_q") or "Full year"
    measure = c2.selectbox("Measure", ["Operating income", "Product gross profit", "Net income"], key="br_m")
    types = [t for t in ADJ_LABELS if t in set(fyd["ADJ_TYPE"].dropna())]
    chosen = c3.pills("Adjustments included", types, selection_mode="multi", default=types,
                      format_func=lambda t: ADJ_LABELS[t].replace("Stock-based compensation-related charges", "SBC-related"), key="br_t") or []
    sel = fyd if per == "Full year" else fyd[fyd["FQ"] == int(per[1])]
    g = totals(sel)
    key = {"Operating income": "oi", "Product gross profit": "pgp", "Net income": "ni"}[measure]
    lines = {"oi": LINE_ORDER[2:7], "pgp": ["Cost of product revenue"], "ni": LINE_ORDER[2:7]}[key]
    adj = sel[sel["ADJ_TYPE"].isin(chosen) & sel["PNL_LINE"].isin(lines)].groupby("ADJ_TYPE")["AMOUNT"].sum()
    steps = [("GAAP " + measure.lower(), g[key], "start")]
    for t in types:
        if t in chosen:
            steps.append((ADJ_LABELS[t].replace("Stock-based compensation-related charges", "SBC-related charges"), adj.get(t, 0.0), "delta"))
    end = g[key] + adj.sum()
    steps.append(("Non-GAAP " + measure.lower(), end, "end"))
    rev = g["rev"] if key != "pgp" else g["prod"]
    T.kpi_tiles([{"label": "GAAP " + measure.lower(), "value": T.fmt_num(g[key], f.unit), "delta": T.fmt_pct(g[key] / rev) + " of revenue" if rev else ""},
                 {"label": "Adjustments", "value": T.fmt_num(adj.sum(), f.unit)},
                 {"label": "Non-GAAP " + measure.lower(), "value": T.fmt_num(end, f.unit), "delta": T.fmt_pct(end / rev) + " of revenue" if rev else ""}])
    T.show_chart(waterfall(steps, f.unit), 340)
    ss = st.session_state
    ss.setdefault("br_open", [])
    adj_rows = sel[sel["ADJ_TYPE"].isin(chosen) & sel["PNL_LINE"].isin(lines)]
    kids = adj_rows.groupby(["ADJ_TYPE", "PNL_LINE", "ACCOUNT"]).agg(AMOUNT=("AMOUNT", "sum"), DEPTS=("DEPT_ID", lambda x: sorted(set(x)))).reset_index()
    rows = []
    for s_ in steps:
        if s_[2] != "delta":
            rows.append(dict(Line=s_[0], _lvl=0, _style="tot", _fmt="money", _node=None, Amount=s_[1], **{"% of revenue": s_[1] / rev if rev else None}))
            continue
        t_ = next(k for k in chosen if ADJ_LABELS[k].replace("Stock-based compensation-related charges", "SBC-related charges") == s_[0])
        kk = kids[kids["ADJ_TYPE"] == t_]
        opened = t_ in ss["br_open"]
        rows.append(dict(Line=(("▾ " if opened else "▸ ") if len(kk) else "") + s_[0], _lvl=1, _style="", _fmt="money", _node=("adj", t_) if len(kk) else None,
                         Amount=s_[1], **{"% of revenue": s_[1] / rev if rev else None}))
        if opened:
            for _, k_ in kk.iterrows():
                rows.append(dict(Line="%s · %s" % (k_["PNL_LINE"], k_["ACCOUNT"]), _lvl=2, _style="", _fmt="money",
                                 _node=("acct", t_, k_["ACCOUNT"], k_["PNL_LINE"], tuple(k_["DEPTS"]), float(k_["AMOUNT"])),
                                 Amount=k_["AMOUNT"], **{"% of revenue": k_["AMOUNT"] / rev if rev else None}))
    tbl = pd.DataFrame(rows)

    def _on_bridge(nd):
        if nd[0] == "adj":
            cur = list(ss.get("br_open", []))
            ss["br_open"] = [x for x in cur if x != nd[1]] if nd[1] in cur else cur + [nd[1]]
        else:
            ss["br_drill"] = nd

    click_grid(tbl, ["Amount", "% of revenue"], "br", _on_bridge, pct_cols=["% of revenue"], max_height=900)
    st.caption("Click a ▸ adjustment to see the accounts and functions behind it, then click an account row to see its transactions.")
    T.note("Reconciliation in the format of Snowflake's Q3 FY27 earnings release. Untick an adjustment to see the bridge without it.")
    nd = ss.get("br_drill")
    if not nd or nd[1] not in chosen:
        return
    _, t_, acct, pline, depts, amt = nd
    T.card_title("Transactions: %s · %s · %s" % (ADJ_LABELS[t_], acct, pline))
    if f.version not in T.GL_VERSIONS or f.version != "ACTUAL":
        T.note("Transactions exist for Actual only; switch Version to Actual to see them.")
        return
    glf = Q.gl()
    ids = sorted(set(glf.loc[glf["ACCOUNT_NAME"] == acct, "ACCOUNT_ID"].astype(str)))
    if not ids:
        return
    p0, p1 = pd.Timestamp(sel["PERIOD"].min()).strftime("%Y-%m-%d"), pd.Timestamp(sel["PERIOD"].max()).strftime("%Y-%m-%d")
    q = ("SELECT d.post_date, d.period, d.je_id, d.line_id, d.account_id, d.dept_id, d.cost_center, d.entity_id, d.source, d.counterparty_name, "
         "d.doc_type, d.doc_id, d.memo, d.amount_usd FROM FPA_LAB.ACCT.GL_DETAIL d WHERE d.account_id IN (%s) AND d.dept_id IN (%s) AND d.period BETWEEN ? AND ?"
         % (",".join("?" * len(ids)), ",".join("?" * len(depts))))
    det = T.run_query(q + " ORDER BY d.post_date, d.line_id", ids + list(depts) + [p0, p1])
    if det.empty:
        T.empty_state("No transactions for this account in the selected period.")
        return
    det["DEPT_ID"] = det["DEPT_ID"].map(lambda x: T.DEPT_NAMES.get(x, x))
    c1, c2, c3 = st.columns([2, 2, 1])
    c1.metric("Transactions", "{:,}".format(len(det)))
    c2.metric("Total", T.fmt_num(det["AMOUNT_USD"].sum()))
    if c3.button("Close", key="br_drill_close"):
        ss["br_drill"] = None
        st.rerun()
    if abs(det["AMOUNT_USD"].sum() - amt) < 1:
        st.caption("Ties to the bridge: these transactions add up to the row above.")
    st.dataframe(det, hide_index=True, use_container_width=True, height=min(60 + 35 * len(det), 460),
                 column_config={"AMOUNT_USD": st.column_config.NumberColumn("Amount ($)", format="localized"),
                                "DEPT_ID": st.column_config.TextColumn("Department")})


def page_cash():
    f = T.get_filters()
    T.page_header("Cash & balance sheet", "Reports", ctx(f))
    kpi = Q.kpi_annual()
    if not kpi.empty:
        k = kpi[(kpi["VERSION"] == "ACTUAL") & (kpi["FISCAL_YEAR"] == 2027)]
        if not k.empty:
            r = k.iloc[0]
            T.kpi_tiles([{"label": "Deferred revenue · Jan 31 2027", "value": T.fmt_num(r["DEFERRED_REVENUE_USD"], "$K")},
                         {"label": "RPO · Jan 31 2027", "value": T.fmt_num(r["RPO_USD"], "$K")},
                         {"label": "Current RPO · Jan 31 2027", "value": T.fmt_num(r["CRPO_USD"], "$K")},
                         {"label": "Opening cash", "value": "$30.0M"}])
    t1, t2 = st.tabs(["Balance sheet", "Cash flow"])
    with t1:
        balance_sheet_tab(f)
    with t2:
        fc = forecast_frame(scenario_params() if f.version == "SCENARIO" else None)
        if need(fc):
            cash_flow_tab(f, fc)

# =============================================================== balance sheet (from the subledgers)
def _month_ends(n: int = 3) -> list:
    """The latest closed month ends where every subledger (AR from Aug 2026, AP from Nov 2026) is loaded."""
    last = pd.Timestamp("2027-01-01")
    return [last - pd.DateOffset(months=i) for i in range(n - 1, -1, -1)]


@st.cache_data(ttl=600, show_spinner=False)
def balance_sheet_detail(periods: tuple) -> pd.DataFrame:
    """One row per (group, item, period): group = balance-sheet line, item = bank account, security, customer, asset class,
    lease, prepaid or vendor. Amounts in dollars, assets and liabilities both positive. Built from the subledger tables."""
    P = [pd.Timestamp(p) for p in periods]
    me = {p: (p + pd.offsets.MonthEnd(0)) for p in P}
    rows = []

    def add(group, item, p, amt, key=None):
        rows.append(dict(GROUP=group, ITEM=item, PERIOD=p, AMOUNT=float(amt or 0), KEY=key if key is not None else item))

    bb = T.run_query("SELECT b.period, b.bank_account_id, a.bank_name, a.account_purpose, a.currency, b.balance_usd "
                     "FROM FPA_LAB.ACCT.BANK_BALANCES b JOIN FPA_LAB.ACCT.BANK_ACCOUNTS a ON a.bank_account_id = b.bank_account_id")
    if not bb.empty:
        bb["PERIOD"] = pd.to_datetime(bb["PERIOD"])
        for p in P:
            for _, r in bb[bb["PERIOD"] == p].iterrows():
                add("Cash and cash equivalents", "%s %s (%s)" % (r["BANK_NAME"], r["ACCOUNT_PURPOSE"].lower(), r["CURRENCY"]), p, r["BALANCE_USD"], r["BANK_ACCOUNT_ID"])
    inv = T.run_query("SELECT security_id, description, purchase_date, maturity_date, cost_usd FROM FPA_LAB.ACCT.INVESTMENTS")
    if not inv.empty:
        for c in ("PURCHASE_DATE", "MATURITY_DATE"):
            inv[c] = pd.to_datetime(inv[c])
        for p in P:
            held = inv[(inv["PURCHASE_DATE"] <= me[p]) & (inv["MATURITY_DATE"].isna() | (inv["MATURITY_DATE"] > me[p]))]
            for _, r in held.iterrows():
                add("Short-term investments", r["DESCRIPTION"], p, r["COST_USD"], r["SECURITY_ID"])
    ar = T.run_query("SELECT ar_invoice_id, customer_id, invoice_date, amount_usd FROM FPA_LAB.OPS.AR_INVOICES")
    pay = T.run_query("SELECT ar_invoice_id, payment_date, amount_usd FROM FPA_LAB.OPS.AR_PAYMENTS")
    if not ar.empty:
        ar["INVOICE_DATE"] = pd.to_datetime(ar["INVOICE_DATE"])
        pay["PAYMENT_DATE"] = pd.to_datetime(pay["PAYMENT_DATE"]) if not pay.empty else pd.Series(dtype="datetime64[ns]")
        for p in P:
            a = ar[ar["INVOICE_DATE"] <= me[p]].copy()
            paid = pay[pay["PAYMENT_DATE"] <= me[p]].groupby("AR_INVOICE_ID")["AMOUNT_USD"].sum() if not pay.empty else pd.Series(dtype=float)
            a["OPEN"] = a["AMOUNT_USD"] - a["AR_INVOICE_ID"].map(paid).fillna(0)
            for cust, v in a[a["OPEN"].abs() > 0.005].groupby("CUSTOMER_ID")["OPEN"].sum().items():
                add("Accounts receivable", cust, p, v)
    pp = T.run_query("SELECT prepaid_id, description, start_period, amort_months, total_usd FROM FPA_LAB.ACCT.PREPAIDS")
    if not pp.empty:
        pp["START_PERIOD"] = pd.to_datetime(pp["START_PERIOD"])
        for p in P:
            for _, r in pp.iterrows():
                done = (p.year - r["START_PERIOD"].year) * 12 + (p.month - r["START_PERIOD"].month) + 1
                if 0 < done < int(r["AMORT_MONTHS"]):
                    add("Prepaid expenses", r["DESCRIPTION"], p, r["TOTAL_USD"] * (1 - done / float(r["AMORT_MONTHS"])), r["PREPAID_ID"])
    fa = T.run_query("SELECT a.asset_class, a.disposal_date, s.period, s.nbv_usd FROM FPA_LAB.FIN.FA_DEPRECIATION_SCHEDULE s "
                     "JOIN FPA_LAB.FIN.FIXED_ASSETS a ON a.asset_id = s.asset_id")
    if not fa.empty:
        fa["PERIOD"] = pd.to_datetime(fa["PERIOD"]); fa["DISPOSAL_DATE"] = pd.to_datetime(fa["DISPOSAL_DATE"])
        for p in P:
            f_ = fa[(fa["PERIOD"] == p) & (fa["DISPOSAL_DATE"].isna() | (fa["DISPOSAL_DATE"] > p))]
            for cls, v in f_.groupby("ASSET_CLASS")["NBV_USD"].sum().items():
                add("Property and equipment, net", cls, p, v)
    ls = T.run_query("SELECT l.lease_id, l.location, s.period, s.rou_end_usd, s.liability_end_usd FROM FPA_LAB.ACCT.LEASE_SCHEDULE s "
                     "JOIN FPA_LAB.ACCT.LEASES l ON l.lease_id = s.lease_id")
    if not ls.empty:
        ls["PERIOD"] = pd.to_datetime(ls["PERIOD"])
        for p in P:
            for _, r in ls[ls["PERIOD"] == p].iterrows():
                add("Operating lease right-of-use assets", r["LOCATION"], p, r["ROU_END_USD"], r["LEASE_ID"])
                add("Operating lease liabilities", r["LOCATION"], p, r["LIABILITY_END_USD"], r["LEASE_ID"])
    ap = T.run_query("SELECT i.invoice_id, i.vendor_id, v.vendor_name, i.invoice_date, i.due_date, i.amount_usd FROM FPA_LAB.OPS.AP_INVOICES i "
                     "LEFT JOIN FPA_LAB.OPS.VENDORS v ON v.vendor_id = i.vendor_id")
    if not ap.empty:
        ap["INVOICE_DATE"] = pd.to_datetime(ap["INVOICE_DATE"]); ap["DUE_DATE"] = pd.to_datetime(ap["DUE_DATE"])
        for p in P:
            o = ap[(ap["INVOICE_DATE"] <= me[p]) & (ap["DUE_DATE"] > me[p])]
            for (vid, vn), v in o.groupby(["VENDOR_ID", "VENDOR_NAME"], dropna=False)["AMOUNT_USD"].sum().items():
                add("Accounts payable", vn if isinstance(vn, str) else vid, p, v, vid)
    dr = T.run_query("SELECT period, closing_usd FROM FPA_LAB.ACCT.DEFERRED_REVENUE_ROLLFORWARD")
    if not dr.empty:
        dr["PERIOD"] = pd.to_datetime(dr["PERIOD"])
        for p in P:
            v = dr.loc[dr["PERIOD"] == p, "CLOSING_USD"]
            if len(v):
                add("Deferred revenue", "Deferred revenue (capacity contracts)", p, v.iloc[0], "DR")
    return pd.DataFrame(rows)


BS_ASSETS = ["Cash and cash equivalents", "Short-term investments", "Accounts receivable", "Prepaid expenses",
             "Property and equipment, net", "Operating lease right-of-use assets"]
BS_CURRENT_ASSETS = BS_ASSETS[:4]
BS_LIABS = ["Accounts payable", "Deferred revenue", "Operating lease liabilities"]
BS_CURRENT_LIABS = ["Accounts payable", "Deferred revenue"]


BS_LOADED_FROM = {"Accounts receivable": pd.Timestamp("2026-08-01"), "Accounts payable": pd.Timestamp("2026-11-01")}


def period_picker(key: str, default=("Months", "Quarters", "Year")) -> list:
    """The Months / Quarters / Year column picker used on the statements (any mix; months in order, each quarter after its months, year last)."""
    return (st.segmented_control("Columns", ["Months", "Quarters", "Year"], selection_mode="multi", default=list(default), key=key,
                                 help="Choose any mix. Months run in order, each quarter follows its three months, and the year is last.")
            or ["Year"])


def balance_sheet_tab(f) -> None:
    ss = st.session_state
    ss.setdefault("bs_open", [])
    fy = f.fiscal_year if f.fiscal_year in (2026, 2027) else 2027   # the subledgers run Feb 2025 - Jan 2027
    if fy != f.fiscal_year:
        T.note("The balance sheet is built from closed months (FY2026 and FY2027); showing FY2027.")
    pick = period_picker("bs_cols")
    months = [pd.Timestamp("%d-02-01" % (fy - 1)) + pd.DateOffset(months=i) for i in range(12)]
    det = balance_sheet_detail(tuple(p.strftime("%Y-%m-%d") for p in months))
    if not need(det, "Balance-sheet subledgers are not available."):
        return
    mkey = lambda p: (pd.Timestamp(p) + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d")
    det["_c"] = det["PERIOD"].map(mkey)
    # A balance sheet is a point in time: a quarter column is the balance at the quarter's last month end, the year column at Jan 31.
    cols, src, qcols, ycols = [], {}, [], []
    for q in range(4):
        ms = months[3 * q:3 * q + 3]
        if "Months" in pick:
            for m in ms:
                lab = (m + pd.offsets.MonthEnd(0)).strftime("%b %d %Y")
                cols.append(lab); src[lab] = mkey(m)
        if "Quarters" in pick:
            lab = "Q%d FY%d" % (q + 1, fy % 100)
            cols.append(lab); src[lab] = mkey(ms[-1]); qcols.append(lab)
    if "Year" in pick or not cols:
        lab = "FY%d" % fy
        cols.append(lab); src[lab] = mkey(months[-1]); ycols.append(lab)
    base = [mkey(m) for m in months]
    G0 = det.pivot_table(index="GROUP", columns="_c", values="AMOUNT", aggfunc="sum").reindex(columns=base).fillna(0.0)
    I0 = det.pivot_table(index=["GROUP", "ITEM", "KEY"], columns="_c", values="AMOUNT", aggfunc="sum").reindex(columns=base).fillna(0.0)
    G = pd.DataFrame({c: G0[src[c]] for c in cols})
    I = pd.DataFrame({c: I0[src[c]] for c in cols})
    # AR and AP subledgers start Aug and Nov 2026: earlier month ends show those lines blank, not zero.
    missing = {g: [c for c in cols if pd.Timestamp(src[c]) < d0] for g, d0 in BS_LOADED_FROM.items()}
    g = lambda name: G.loc[name] if name in G.index else pd.Series(0.0, index=cols)
    rows = []

    def add(label, vals=None, style="", fmt="money", lvl=1, node=None, blank=()):
        v = {} if vals is None else vals.to_dict()
        for c in blank:
            v[c] = None
        rows.append(dict(Line=label, _lvl=lvl, _style=style, _fmt=fmt, _node=node, **v))

    def section(names):
        for n in names:
            kids = I.loc[n] if n in I.index.get_level_values(0) else None
            opened = n in ss["bs_open"]
            add((("▾ " if opened else "▸ ") if kids is not None else "") + n, g(n), "", node=("grp", n) if kids is not None else None,
                blank=missing.get(n, ()))
            if opened and kids is not None:
                for (item, key), v in kids.sort_values(cols[-1], ascending=False).iterrows():
                    add(str(item), v, "", lvl=2, node=("item", n, str(item), str(key)), blank=missing.get(n, ()))

    ta = sum((g(n) for n in BS_ASSETS), pd.Series(0.0, index=cols))
    tl = sum((g(n) for n in BS_LIABS), pd.Series(0.0, index=cols))
    ca = sum((g(n) for n in BS_CURRENT_ASSETS), pd.Series(0.0, index=cols))
    cl = sum((g(n) for n in BS_CURRENT_LIABS), pd.Series(0.0, index=cols))
    add("Assets", None, "hdr", lvl=0)
    section(BS_ASSETS[:4]); add("Total current assets", ca, "sub")
    section(BS_ASSETS[4:]); add("Total assets", ta, "tot", lvl=0)
    add("Liabilities and equity", None, "hdr", lvl=0)
    section(BS_LIABS[:2]); add("Total current liabilities", cl, "sub")
    section(BS_LIABS[2:]); add("Total liabilities", tl, "sub")
    add("Stockholders' equity (balancing figure)", ta - tl, "")
    add("Total liabilities and equity", ta, "tot", lvl=0)
    add("Balance sheet metrics", None, "hdr", lvl=0)
    ratio = lambda n, d: (n / d.where(d != 0)).astype(float)
    add("Working capital (current assets - current liabilities)", ca - cl, "")
    add("Cash and investments", g("Cash and cash equivalents") + g("Short-term investments"), "")
    add("Current ratio", ratio(ca, cl), "pct", "pct")
    add("Quick ratio ((cash + investments + AR) / current liabilities)",
        ratio(g("Cash and cash equivalents") + g("Short-term investments") + g("Accounts receivable"), cl), "pct", "pct")
    add("Liabilities to assets", ratio(tl, ta), "pct", "pct")
    periods = [pd.Timestamp(src[cols[-1]]).replace(day=1)]   # the drill below reads records as of the last column
    tbl = pd.DataFrame(rows)

    def _on(nd):
        if nd[0] == "grp":
            cur = list(ss.get("bs_open", []))
            ss["bs_open"] = [x for x in cur if x != nd[1]] if nd[1] in cur else cur + [nd[1]]
        else:
            ss["bs_drill"] = nd

    T.card_title("Balance sheet at month end (from the subledgers)")
    mixed = len(cols) > 1
    click_grid(tbl, cols, "bs", _on, max_height=1400, qtr_cols=qcols if mixed and "Months" in pick else (), year_cols=ycols if mixed else (),
               total_suffix=" end")
    st.caption("Click a ▸ line to see the accounts behind it (bank accounts, securities, customers, asset classes, leases, vendors), "
               "then click one of those rows to see its records.")
    T.note("Built from the subledgers at each month end: bank balances, investments held, open AR invoices less payments, unamortized prepaids, "
           "fixed-asset net book value, the lease schedule, AP invoices not yet due and the deferred revenue rollforward. The AR and AP subledgers are "
           "loaded from Aug and Nov 2026, so those lines are blank before then (and equity absorbs them). A quarter or year column is the balance at its last month end. Accrued liabilities are not in the extract, so equity is "
           "the balancing figure. Current ratio and quick ratio are shown as percentages (150% = 1.5x).")
    nd = ss.get("bs_drill")
    if not nd:
        return
    _, grp, item, key = nd
    T.card_title("Records: %s · %s" % (grp, item))
    end = periods[-1] + pd.offsets.MonthEnd(0)
    if grp == "Cash and cash equivalents":
        d = T.run_query("SELECT period, bank_account_id, balance_local, fx_usd_per_unit, balance_usd FROM FPA_LAB.ACCT.BANK_BALANCES WHERE bank_account_id = ? ORDER BY period DESC", [key])
    elif grp == "Short-term investments":
        d = T.run_query("SELECT security_id, description, asset_type, purchase_date, maturity_date, par_usd, cost_usd, yield FROM FPA_LAB.ACCT.INVESTMENTS WHERE security_id = ?", [key])
    elif grp == "Accounts receivable":
        d = T.run_query("SELECT i.ar_invoice_id, i.invoice_date, i.due_date, i.billing_type, i.amount_usd, COALESCE(SUM(p.amount_usd), 0) AS paid_usd, "
                        "i.amount_usd - COALESCE(SUM(p.amount_usd), 0) AS open_usd FROM FPA_LAB.OPS.AR_INVOICES i LEFT JOIN FPA_LAB.OPS.AR_PAYMENTS p "
                        "ON p.ar_invoice_id = i.ar_invoice_id AND p.payment_date <= ? WHERE i.customer_id = ? AND i.invoice_date <= ? "
                        "GROUP BY 1, 2, 3, 4, 5 ORDER BY i.invoice_date", [end.strftime("%Y-%m-%d"), key, end.strftime("%Y-%m-%d")])
    elif grp == "Prepaid expenses":
        d = T.run_query("SELECT prepaid_id, description, account_id, dept_id, start_period, amort_months, total_usd FROM FPA_LAB.ACCT.PREPAIDS WHERE prepaid_id = ?", [key])
    elif grp == "Property and equipment, net":
        d = T.run_query("SELECT a.asset_id, a.description, a.entity_id, a.dept_id, a.in_service_date, a.cost_usd, a.useful_life_months, s.accum_depr_usd, s.nbv_usd "
                        "FROM FPA_LAB.FIN.FIXED_ASSETS a JOIN FPA_LAB.FIN.FA_DEPRECIATION_SCHEDULE s ON s.asset_id = a.asset_id "
                        "WHERE a.asset_class = ? AND s.period = ? AND (a.disposal_date IS NULL OR a.disposal_date > ?) ORDER BY s.nbv_usd DESC",
                        [key, periods[-1].strftime("%Y-%m-%d"), periods[-1].strftime("%Y-%m-%d")])
    elif grp in ("Operating lease right-of-use assets", "Operating lease liabilities"):
        d = T.run_query("SELECT period, payment_usd, interest_usd, principal_usd, liability_end_usd, rou_end_usd, lease_cost_usd FROM FPA_LAB.ACCT.LEASE_SCHEDULE "
                        "WHERE lease_id = ? AND period <= ? ORDER BY period DESC", [key, periods[-1].strftime("%Y-%m-%d")])
    elif grp == "Accounts payable":
        d = T.run_query("SELECT invoice_id, vendor_invoice_no, po_id, invoice_date, due_date, amount_usd FROM FPA_LAB.OPS.AP_INVOICES WHERE vendor_id = ? "
                        "AND invoice_date <= ? ORDER BY invoice_date", [key, end.strftime("%Y-%m-%d")])
    else:
        d = T.run_query("SELECT period, opening_usd, billings_capacity_usd, adjustments_usd, recognized_from_deferred_usd, closing_usd "
                        "FROM FPA_LAB.ACCT.DEFERRED_REVENUE_ROLLFORWARD WHERE period <= ? ORDER BY period DESC", [periods[-1].strftime("%Y-%m-%d")])
    c1, c2 = st.columns([5, 1])
    c1.caption("%d records" % len(d))
    if c2.button("Close", key="bs_drill_close"):
        ss["bs_drill"] = None
        st.rerun()
    if d.empty:
        T.empty_state("No records.")
    else:
        st.dataframe(d, hide_index=True, use_container_width=True, height=min(60 + 35 * len(d), 460))


def cash_flow_tab(f, fc) -> None:
    ss = st.session_state
    ss.setdefault("cf_open", ["Operating activities", "Investing activities", "Free cash flow"])
    fy = f.fiscal_year if f.fiscal_year >= 2028 else 2028
    if f.fiscal_year < 2028:
        T.note("The cash flow is planned in the forecast; showing FY2028.")
    qcols, ycols, pick = [], [], []
    if f.grain == "Year":
        d = T.add_period_columns(fc)
        d["_c"] = col_label(d, f.grain)
        cols = ordered_cols(d, f.grain)
        members = {c: [c] for c in cols}
        key_col = "_c"
    else:
        # Months / Quarters / Year picker: months in order, each quarter after its months, the year last. Flows add up; ending balances
        # (cash, deferred revenue, RPO) take the last month of the column.
        pick = period_picker("cf_cols_%s" % f.grain, ("Months", "Quarters", "Year") if f.grain == "Month" else ("Quarters", "Year"))
        d = T.add_period_columns(fc[fc["FISCAL_YEAR"] == fy]).sort_values("PERIOD")
        d["_m"] = pd.to_datetime(d["PERIOD"]).dt.strftime("%b %Y")
        key_col = "_m"
        cols, members = [], {}
        for q in list(dict.fromkeys(d["LBL_QUARTER"])):
            ms = list(dict.fromkeys(d.loc[d["LBL_QUARTER"] == q, "_m"]))
            if "Months" in pick:
                for m in ms:
                    cols.append(m); members[m] = [m]
            if "Quarters" in pick:
                cols.append(q); members[q] = ms; qcols.append(q)
        if "Year" in pick or not cols:
            lab = "FY%d" % fy
            cols.append(lab); members[lab] = list(dict.fromkeys(d["_m"])); ycols.append(lab)
    S = lambda c: pd.Series({k: float(d.loc[d[key_col].isin(v), c].sum()) for k, v in members.items()}).reindex(cols)
    E = lambda c: pd.Series({k: float(d.loc[d[key_col].isin(v), c].iloc[-1]) for k, v in members.items()}).reindex(cols)
    ratio = lambda n, m: (n / m.where(m != 0)).astype(float)
    rev, fcf, capex = S("TOTAL_REV"), S("FREE_CASH_FLOW"), S("CAPEX")
    groups = [
        ("Operating activities", fcf + capex, [("Revenue", rev, "money"), ("Billings", S("BILLINGS"), "money"), ("Bookings", S("BOOKINGS"), "money"),
                                               ("Collections", S("COLLECTIONS"), "money"), ("Change in deferred revenue", S("DELTA_DEFERRED_REV"), "money")]),
        ("Investing activities", -capex, [("Capital expenditures", -capex, "money")]),
        ("Free cash flow", fcf, [("Employer payroll tax on equity", S("PAYROLL_TAX_EQUITY"), "money"), ("Adjusted free cash flow", S("ADJUSTED_FCF"), "money")]),
        ("Cash flow metrics", None, [("Free cash flow margin", ratio(fcf, rev), "pct"), ("Adjusted free cash flow margin", ratio(S("ADJUSTED_FCF"), rev), "pct"),
                                     ("Operating cash flow margin", ratio(fcf + capex, rev), "pct"), ("Capex as % of revenue", ratio(capex, rev), "pct"),
                                     ("Collections as % of billings", ratio(S("COLLECTIONS"), S("BILLINGS")), "pct"),
                                     ("Book-to-bill (bookings / revenue)", ratio(S("BOOKINGS"), rev), "pct"),
                                     ("Cash conversion (free cash flow / non-GAAP net income)", ratio(fcf, S("NONGAAP_NET_INCOME")), "pct")]),
        ("Ending balances", None, [("Ending cash", E("ENDING_CASH"), "money"), ("Deferred revenue", E("DEFERRED_REV"), "money"),
                                   ("Remaining performance obligations (RPO)", E("RPO"), "money"), ("Current RPO (next 12 months)", E("CRPO"), "money"),
                                   ("Current RPO as % of RPO", ratio(E("CRPO"), E("RPO")), "pct")]),
    ]
    rows = []
    for name, total, kids in groups:
        opened = name in ss["cf_open"]
        style = "tot" if name == "Free cash flow" else ("sub" if total is not None else "hdr")
        rows.append(dict(Line=("▾ " if opened else "▸ ") + name, _lvl=0, _style=style, _fmt="money", _node=("grp", name),
                         **({} if total is None else total.to_dict())))
        if opened:
            for lbl, vals, fmt in kids:
                rows.append(dict(Line=lbl, _lvl=1, _style="pct" if fmt == "pct" else "", _fmt=fmt, _node=None, **vals.to_dict()))
    tbl = pd.DataFrame(rows)

    def _on(nd):
        cur = list(ss.get("cf_open", []))
        ss["cf_open"] = [x for x in cur if x != nd[1]] if nd[1] in cur else cur + [nd[1]]

    tot = lambda c: float(d[c].sum())
    if tot("TOTAL_REV"):
        T.kpi_tiles([{"label": "Free cash flow margin · FY%d" % fy, "value": T.fmt_pct(tot("FREE_CASH_FLOW") / tot("TOTAL_REV"))},
                     {"label": "Adjusted FCF margin · FY%d" % fy, "value": T.fmt_pct(tot("ADJUSTED_FCF") / tot("TOTAL_REV"))},
                     {"label": "Collections / billings · FY%d" % fy, "value": T.fmt_pct(tot("COLLECTIONS") / tot("BILLINGS")) if tot("BILLINGS") else "–"},
                     {"label": "Ending cash · FY%d" % fy, "value": T.fmt_num(float(d.sort_values("PERIOD")["ENDING_CASH"].iloc[-1]), "$K")}])
    T.card_title("Cash flow, FY%d working forecast" % fy)
    mixed = len(cols) > 1
    click_grid(tbl, cols, "cf", _on, max_height=1400, qtr_cols=qcols if mixed and "Months" in pick else (), year_cols=ycols if mixed else ())
    st.caption("Click a ▸ group to open it and ▾ to close it.")
    T.note("Operating cash flow = free cash flow + capital expenditures. Margins divide by revenue for the same period; cash conversion divides free cash flow "
           "by non-GAAP net income. Monthly ratios swing because annual contracts are billed upfront in February; the quarter and year columns are steadier. "
           "Ending balances in a quarter or year column are at its last month end. The forecast is a plan, so it has no transactions to open; the Balance sheet tab opens to the subledger records.")
    ch = alt.Chart(fc.assign(Value=fc["ENDING_CASH"] / T.UNITS[f.unit])).mark_area(color=T.BLUE, opacity=0.25, line={"color": T.BLUE}).encode(
        x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")), y=alt.Y("Value:Q", title="Ending cash " + f.unit, axis=alt.Axis(format=T.axis_format(f.unit))))
    T.show_chart(ch, 220)


def page_revenue():
    f = T.get_filters()
    T.page_header("Revenue", "Sheets", ctx(f))
    t1, t2, t3 = st.tabs(["Customers & segments", "Revenue drivers", "Retention"])
    with t1:
        customers_section(f)
    with t2:
        revenue_drivers(f)
    with t3:
        retention_section(f)


def revenue_drivers(f):
    if f.version in T.GL_VERSIONS:
        c = Q.consumption()
        if not need(c):
            return
        c = T.add_period_columns(c)
        c = period_scope(c, f)
        c["_c"] = col_label(c, f.grain)
        cols = ordered_cols(c, f.grain)
        g = c.groupby("_c").agg(cust=("ACTIVE_CUSTOMERS", "sum"), cr=("COMPUTE_CREDITS", "sum"), tb=("STORAGE_TB", "sum"),
                                rev=("PRODUCT_REV_USD", "sum"), ai=("AI_REV_USD", "sum"))
        months = c.groupby("_c")["PERIOD"].nunique()
        g["cust"] = g["cust"] / months
        g["tb"] = g["tb"] / months
        rows = [dict(Line="Volume drivers", _style="hdr", _lvl=0, _fmt="count"),
                dict(Line="Active customers (avg)", _lvl=1, _style="", _fmt="count", **g["cust"].round(0).to_dict()),
                dict(Line="Compute credits consumed", _lvl=1, _style="", _fmt="count", **g["cr"].to_dict()),
                dict(Line="Storage TB (avg)", _lvl=1, _style="", _fmt="count", **g["tb"].to_dict()),
                dict(Line="Revenue", _style="hdr", _lvl=0, _fmt="money"),
                dict(Line="AI services revenue", _lvl=1, _style="", _fmt="money", **g["ai"].to_dict()),
                dict(Line="Product revenue", _lvl=0, _style="sub", _fmt="money", **g["rev"].to_dict()),
                dict(Line="Product revenue per credit", _lvl=1, _style="pct", _fmt="money2", **(g["rev"] / g["cr"]).to_dict())]
        df = pd.DataFrame(rows)
        df.loc[df["_fmt"] == "money2", cols] = df.loc[df["_fmt"] == "money2", cols]
        money2 = df[df["_fmt"] == "money2"].copy()
        df = df[df["_fmt"] != "money2"]
        T.render_grid(df, "Line", cols, unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt")
        T.note("Average realized product revenue per credit: %s" % ", ".join(
            "%s $%.2f" % (k, money2.iloc[0][k]) for k in cols[-3:] if pd.notna(money2.iloc[0][k])))
        tier = c.groupby(["PERIOD", "SIZE_TIER"])["PRODUCT_REV_USD"].sum().reset_index()
    else:
        fc = forecast_frame(scenario_params() if f.version == "SCENARIO" else None)
        if not need(fc):
            return
        d = T.add_period_columns(fc)
        d = period_scope(d, f)
        d["_c"] = col_label(d, f.grain)
        cols = ordered_cols(d, f.grain)
        g = d.groupby("_c").agg(cust=("CAPACITY_CUSTOMERS", "mean"), cr=("CREDITS", "sum"), tb=("STORAGE_TB", "mean"),
                                comp=("COMPUTE_REV", "sum"), sto=("STORAGE_REV", "sum"), tr=("TRANSFER_REV", "sum"), ai=("AI_REV", "sum"),
                                rev=("PRODUCT_REV", "sum"), nrr=("NRR", "max"))
        rows = [dict(Line="Volume drivers", _style="hdr", _lvl=0, _fmt="count"),
                dict(Line="Capacity customers (avg)", _lvl=1, _style="", _fmt="count", **g["cust"].round(0).to_dict()),
                dict(Line="Compute credits", _lvl=1, _style="", _fmt="count", **g["cr"].to_dict()),
                dict(Line="Storage TB (avg)", _lvl=1, _style="", _fmt="count", **g["tb"].to_dict()),
                dict(Line="Product revenue", _style="hdr", _lvl=0, _fmt="money"),
                dict(Line="Compute", _lvl=1, _style="", _fmt="money", **g["comp"].to_dict()),
                dict(Line="Storage", _lvl=1, _style="", _fmt="money", **g["sto"].to_dict()),
                dict(Line="Data transfer", _lvl=1, _style="", _fmt="money", **g["tr"].to_dict()),
                dict(Line="AI services", _lvl=1, _style="", _fmt="money", **g["ai"].to_dict()),
                dict(Line="Total product revenue", _lvl=0, _style="sub", _fmt="money", **g["rev"].to_dict()),
                dict(Line="Net revenue retention", _lvl=1, _style="pct", _fmt="pct", **g["nrr"].to_dict())]
        T.render_grid(pd.DataFrame(rows), "Line", cols, unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt")
        tier = d.melt(id_vars=["PERIOD"], value_vars=["COMPUTE_REV", "STORAGE_REV", "TRANSFER_REV", "AI_REV"], var_name="SIZE_TIER", value_name="PRODUCT_REV_USD")
        tier["SIZE_TIER"] = tier["SIZE_TIER"].str.replace("_REV", "").str.title()
    T.card_title("Product revenue mix")
    tier["Value"] = tier["PRODUCT_REV_USD"] / T.UNITS[f.unit]
    ch = alt.Chart(tier).mark_bar().encode(x=alt.X("yearmonth(PERIOD):T", title=None), y=alt.Y("Value:Q", title=f.unit, stack=True),
                                           color=alt.Color("SIZE_TIER:N", title=None, scale=alt.Scale(range=T.PALETTE)))
    T.show_chart(ch, 240)


Q_RETENTION = ("SELECT f.customer_id, CASE WHEN MONTH(f.month) >= 2 THEN YEAR(f.month) + 1 ELSE YEAR(f.month) END AS fiscal_year, "
               "SUM(f.product_rev_usd) AS product_rev_usd, MAX(CASE WHEN MONTH(f.month) = 2 THEN 1 ELSE 0 END) AS active_first_month, "
               "MAX(CASE WHEN MONTH(f.month) IN (11, 12, 1) THEN 1 ELSE 0 END) AS active_q4, "
               "SUM(CASE WHEN MONTH(f.month) IN (11, 12, 1) THEN f.product_rev_usd ELSE 0 END) AS q4_product_rev_usd, "
               "MAX(c.billing_model) AS billing_model "
               "FROM FPA_LAB.CORE.FCT_CONSUMPTION f JOIN FPA_LAB.CORE.DIM_CUSTOMER c ON c.customer_id = f.customer_id GROUP BY 1, 2")


def retention_section(f):
    """Customer and retention metrics by fiscal year, from customer-level consumption. NRR uses the same cohort as PLAN.KPI_ANNUAL
    (capacity customers active in the first month of the prior fiscal year; churned customers count as zero), so the two tie."""
    d = T.run_query(Q_RETENTION)
    if d.empty:
        return
    kpi = Q.kpi_annual()
    years = [y for y in sorted(d["FISCAL_YEAR"].unique()) if y - 1 in set(d["FISCAL_YEAR"])][-3:]
    cap = d[d["BILLING_MODEL"] == "CAPACITY"]
    rev = cap.pivot_table(index="CUSTOMER_ID", columns="FISCAL_YEAR", values="PRODUCT_REV_USD", aggfunc="sum").fillna(0.0)
    first = cap.pivot_table(index="CUSTOMER_ID", columns="FISCAL_YEAR", values="ACTIVE_FIRST_MONTH", aggfunc="max").fillna(0)
    tot = d.groupby("FISCAL_YEAR")["PRODUCT_REV_USD"].sum()
    q4 = d.groupby("FISCAL_YEAR")["Q4_PRODUCT_REV_USD"].sum()
    active = d[d["ACTIVE_Q4"] == 1].groupby("FISCAL_YEAR")["CUSTOMER_ID"].nunique()
    cols = ["FY%d" % y for y in years]
    r = {k: {} for k in ("rev", "yoy", "rr", "nrr", "grr", "cohort", "lost", "cust", "c1m", "g2k")}
    for y, c in zip(years, cols):
        m = first[y - 1] == 1 if y - 1 in first else pd.Series(False, index=first.index)
        a, b = rev.loc[m, y - 1], rev.loc[m, y] if y in rev else 0.0
        r["rev"][c] = tot.get(y, 0.0)
        r["yoy"][c] = tot.get(y, 0.0) / tot.get(y - 1) - 1 if tot.get(y - 1) else None
        r["rr"][c] = q4.get(y, 0.0) * 4
        r["nrr"][c] = b.sum() / a.sum() if a.sum() else None
        r["grr"][c] = b.clip(upper=a).sum() / a.sum() if a.sum() else None
        r["cohort"][c] = int(m.sum()); r["lost"][c] = int((b == 0).sum())
        r["cust"][c] = int(active.get(y, 0))
        k = kpi[(kpi["VERSION"] == "ACTUAL") & (kpi["FISCAL_YEAR"] == y)] if not kpi.empty else kpi
        r["c1m"][c] = float(k["CUSTOMERS_1M"].iloc[0]) if not k.empty else None
        r["g2k"][c] = float(k["G2000_CUSTOMERS"].iloc[0]) if not k.empty else None
    rows = [dict(Line="Revenue", _style="hdr", _lvl=0, _fmt="money"),
            dict(Line="Product revenue", _lvl=1, _style="", _fmt="money", **r["rev"]),
            dict(Line="Year-over-year growth", _lvl=1, _style="pct", _fmt="pct", **r["yoy"]),
            dict(Line="Annualized run-rate (Q4 product revenue x 4)", _lvl=1, _style="", _fmt="money", **r["rr"]),
            dict(Line="Retention (capacity customers)", _style="hdr", _lvl=0, _fmt="pct"),
            dict(Line="Net revenue retention (NRR)", _lvl=1, _style="pct", _fmt="pct", **r["nrr"]),
            dict(Line="Gross revenue retention (GRR)", _lvl=1, _style="pct", _fmt="pct", **r["grr"]),
            dict(Line="Customers in the cohort", _lvl=1, _style="", _fmt="count", **r["cohort"]),
            dict(Line="Customers lost (no revenue this year)", _lvl=1, _style="", _fmt="count", **r["lost"]),
            dict(Line="Customers", _style="hdr", _lvl=0, _fmt="count"),
            dict(Line="Active customers (any revenue in Q4)", _lvl=1, _style="", _fmt="count", **r["cust"]),
            dict(Line="Customers over $1M trailing 12-month revenue", _lvl=1, _style="", _fmt="count", **r["c1m"]),
            dict(Line="Forbes Global 2000 customers (fictional flag)", _lvl=1, _style="", _fmt="count", **r["g2k"])]
    T.card_title("Retention and customer metrics, by fiscal year (actuals)")
    T.render_grid(pd.DataFrame(rows), "Line", cols, unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt")
    T.note("Snowflake sells consumption, not subscriptions, so its earnings releases report product revenue, remaining performance obligations (RPO), "
           "net revenue retention and customers over $1M or in the Forbes Global 2000, not ARR. "
           "NRR here uses Snowflake's method: this year's product revenue from capacity customers who were active at the start of last year, over their revenue last year "
           "(customers who left count as zero). Gross revenue retention caps each customer at last year's revenue, so it shows losses and contraction without expansion; "
           "it and the run-rate are internal metrics, not ones Snowflake publishes. RPO and current RPO are on Accounting > Revenue recognition.")


# =============================================================== customers and segments (customer-level consumption, actuals)
Q_CUSTOMER_MONTHS = ("SELECT f.month AS period, f.customer_id, f.compute_credits, f.compute_rev_usd, f.storage_rev_usd, f.transfer_rev_usd, "
                     "f.ai_rev_usd, f.product_rev_usd, c.size_tier, c.edition, c.cloud, c.region, c.billing_model, c.g2000_fictional, "
                     "c.first_month, c.churn_month "
                     "FROM FPA_LAB.CORE.FCT_CONSUMPTION f JOIN FPA_LAB.CORE.DIM_CUSTOMER c ON c.customer_id = f.customer_id")

_CO_A = ["Alder", "Basalt", "Cinder", "Dovetail", "Ember", "Fernwood", "Gullwing", "Hollowbrook", "Ironleaf", "Juniper",
         "Kestrel", "Lumen", "Marrowind", "Northpine", "Oakhollow", "Pinecrest", "Quillfeather", "Ridgeway", "Saltmarsh", "Tidewater"]
_CO_B = [("Analytics", "Technology"), ("Health", "Healthcare"), ("Logistics", "Transportation"), ("Outfitters", "Retail"),
         ("Bancorp", "Financial services"), ("Media", "Media"), ("Energy", "Energy"), ("Foods", "Consumer goods"),
         ("Mutual", "Insurance"), ("Labs", "Life sciences"), ("Systems", "Technology"), ("Games", "Media"),
         ("Mobility", "Transportation"), ("Therapeutics", "Life sciences"), ("Telecom", "Telecom"), ("Capital", "Financial services"),
         ("Travel", "Travel"), ("Apparel", "Retail"), ("Robotics", "Manufacturing"), ("Software", "Technology")]
SEGMENTS = {"Size tier": "SIZE_TIER", "Industry": "INDUSTRY", "Edition": "EDITION", "Cloud": "CLOUD", "Region": "REGION",
            "Billing model": "BILLING_MODEL", "Forbes Global 2000": "G2K"}
_SEG_ORDER = {"SIZE_TIER": ["Large", "Mid", "Small"], "EDITION": ["Business Critical", "Enterprise", "Standard"],
              "BILLING_MODEL": ["Capacity", "On Demand"], "G2K": ["Global 2000", "Other"]}


def _customer_name(cid: str) -> tuple:
    """A fictional company name and industry, assigned in the app from the customer number (the synthetic data has IDs only)."""
    try:
        i = int(str(cid).split("-")[-1]) - 1
    except ValueError:
        i = 0
    suf, ind = _CO_B[(i // 20) % 20]
    return "%s %s" % (_CO_A[i % 20], suf), ind


@st.cache_data(show_spinner=False)
def customer_months() -> pd.DataFrame:
    d = T.run_query(Q_CUSTOMER_MONTHS)
    if d.empty:
        return d
    d["PERIOD"] = pd.to_datetime(d["PERIOD"])
    d["FY"] = d["PERIOD"].dt.year + (d["PERIOD"].dt.month >= 2).astype(int)
    names = {c: _customer_name(c) for c in d["CUSTOMER_ID"].unique()}
    d["CUSTOMER"] = d["CUSTOMER_ID"].map(lambda c: names[c][0])
    d["INDUSTRY"] = d["CUSTOMER_ID"].map(lambda c: names[c][1])
    for c in ("SIZE_TIER", "EDITION", "CLOUD", "REGION", "BILLING_MODEL"):
        d[c] = d[c].astype(str).str.replace("_", " ")
        if c != "CLOUD" and c != "REGION":
            d[c] = d[c].str.title()
    d["CLOUD"] = d["CLOUD"].str.replace("AZURE", "Azure")
    d["G2K"] = d["G2000_FICTIONAL"].map(lambda x: "Global 2000" if bool(x) else "Other")
    return d


def customers_section(f) -> None:
    d = customer_months()
    if not need(d, "No customer data."):
        return
    ss = st.session_state
    fys = sorted(d["FY"].unique())
    fy = f.fiscal_year if f.fiscal_year in fys else fys[-1]
    if fy != f.fiscal_year:
        T.note("Customer detail is actuals only, so this shows FY%d, the latest actual year." % fy)
    c1, c2 = st.columns([1, 1])
    seg_label = c1.selectbox("Group customers by", list(SEGMENTS), key="cust_seg")
    seg = SEGMENTS[seg_label]
    metric = c2.radio("Chart", ["Revenue", "Customers"], horizontal=True, key="cust_metric")
    cur, prv = d[d["FY"] == fy], d[d["FY"] == fy - 1]
    by_c = cur.groupby(["CUSTOMER_ID", "CUSTOMER", seg])["PRODUCT_REV_USD"].sum().rename("rev").reset_index()
    by_c = by_c[by_c["rev"] > 0]
    prev_c = prv.groupby("CUSTOMER_ID")["PRODUCT_REV_USD"].sum()
    by_c["prev"] = by_c["CUSTOMER_ID"].map(prev_c).fillna(0.0)
    total = by_c["rev"].sum()
    order = _SEG_ORDER.get(seg) or list(by_c.groupby(seg)["rev"].sum().sort_values(ascending=False).index)
    order = [s for s in order if s in set(by_c[seg])]

    # visuals: revenue (or active customers) by segment by month, and the segment mix for the year
    T.card_title("Product revenue by %s, last 24 months" % seg_label.lower() if metric == "Revenue" else "Active customers by %s, last 24 months" % seg_label.lower())
    last = d["PERIOD"].max()
    recent = d[d["PERIOD"] > last - pd.DateOffset(months=24)]
    if metric == "Revenue":
        m = recent.groupby(["PERIOD", seg])["PRODUCT_REV_USD"].sum().reset_index()
        m["Value"] = m["PRODUCT_REV_USD"] / T.UNITS[f.unit]
        ytitle = f.unit
    else:
        m = recent[recent["PRODUCT_REV_USD"] > 0].groupby(["PERIOD", seg])["CUSTOMER_ID"].nunique().rename("Value").reset_index()
        ytitle = "Customers"
    m = m.rename(columns={seg: "Segment"})
    ch = alt.Chart(m).mark_area().encode(
        x=alt.X("yearmonth(PERIOD):T", title=None), y=alt.Y("Value:Q", title=ytitle, stack=True),
        color=alt.Color("Segment:N", title=None, sort=order, scale=alt.Scale(domain=order, range=T.PALETTE * 2)),
        order=alt.Order("Segment:N"), tooltip=[alt.Tooltip("yearmonth(PERIOD):T", title="Month"), "Segment:N", alt.Tooltip("Value:Q", format=",.0f")])
    T.show_chart(ch, 240)
    seg_tot = by_c.groupby(seg).agg(rev=("rev", "sum"), prev=("prev", "sum"), n=("CUSTOMER_ID", "nunique")).reindex(order).reset_index()
    seg_tot["Share"] = seg_tot["rev"] / total if total else 0
    seg_tot["Growth"] = seg_tot["rev"] / seg_tot["prev"].where(seg_tot["prev"] > 0) - 1
    seg_tot["Avg"] = seg_tot["rev"] / seg_tot["n"]
    v1, v2 = st.columns(2)
    with v1:
        T.card_title("FY%d revenue mix by %s" % (fy, seg_label.lower()))
        b = seg_tot.rename(columns={seg: "Segment"}).assign(Value=lambda x: x["rev"] / T.UNITS[f.unit])
        bars = alt.Chart(b).mark_bar().encode(y=alt.Y("Segment:N", sort=order, title=None), x=alt.X("Value:Q", title=f.unit),
                                              color=alt.Color("Segment:N", legend=None, sort=order, scale=alt.Scale(domain=order, range=T.PALETTE * 2)),
                                              tooltip=["Segment:N", alt.Tooltip("Value:Q", format=",.0f", title=f.unit), alt.Tooltip("Share:Q", format=".1%"),
                                                       alt.Tooltip("Growth:Q", format="+.1%", title="Growth vs prior year")])
        txt = bars.mark_text(align="left", dx=4, color=T.AXIS_TEXT).encode(text=alt.Text("Share:Q", format=".0%"), color=alt.value(T.AXIS_TEXT))
        T.show_chart(bars + txt, 300)
    with v2:
        T.card_title("Top 10 customers, FY%d" % fy)
        tseg = "INDUSTRY" if seg == "SIZE_TIER" else seg     # the top 10 are big by definition, so size would say nothing: color by industry
        top = by_c.nlargest(10, "rev").assign(Value=lambda x: x["rev"] / T.UNITS[f.unit])
        top["Segment"] = top["CUSTOMER_ID"].map(cur.groupby("CUSTOMER_ID")[tseg].first())
        tord = order if tseg == seg else sorted(top["Segment"].dropna().unique())
        tb = alt.Chart(top).mark_bar().encode(y=alt.Y("CUSTOMER:N", sort="-x", title=None), x=alt.X("Value:Q", title=f.unit),
                                              color=alt.Color("Segment:N", title=None if tseg == seg else "Industry", sort=tord, scale=alt.Scale(domain=tord, range=T.PALETTE * 2)),
                                              tooltip=[alt.Tooltip("CUSTOMER:N", title="Customer"), "Segment:N", alt.Tooltip("Value:Q", format=",.0f", title=f.unit)])
        T.show_chart(tb, 300)

    # clickable tree: segment -> customers -> one customer's detail
    T.card_title("Customers by %s, FY%d (click a ▸ segment to see its customers, then click a customer)" % (seg_label.lower(), fy))
    okey = "cust_open_%s" % seg
    ss.setdefault(okey, [])
    open_s = set(ss[okey])
    clickable = True   # triangles work on phones too (the line column is pinned and narrower there)
    ycol, pcol = "FY%d revenue" % fy, "FY%d revenue" % (fy - 1)
    rows = []
    for _, s in seg_tot.iterrows():
        name = s[seg]
        is_open = name in open_s
        arrow = ("▾ " if is_open else "▸ ") if clickable else ""
        rows.append({"Line": arrow + str(name), "_lvl": 0, "_style": "sub", "_fmt": "money", "_node": ("seg", name),
                     "Customers": s["n"], ycol: s["rev"], pcol: s["prev"], "Growth": s["Growth"], "Share": s["Share"]})
        if is_open or not clickable:
            cs = by_c[by_c[seg] == name].sort_values("rev", ascending=False)
            for _, c in cs.head(25).iterrows():
                rows.append({"Line": c["CUSTOMER"], "_lvl": 1, "_style": "", "_fmt": "money", "_node": ("cust", c["CUSTOMER_ID"]),
                             ycol: c["rev"], pcol: c["prev"], "Growth": (c["rev"] / c["prev"] - 1) if c["prev"] > 0 else None,
                             "Share": c["rev"] / total if total else None})
            rest = cs.iloc[25:]
            if len(rest):
                rows.append({"Line": "%d other customers" % len(rest), "_lvl": 1, "_style": "", "_fmt": "money", "_node": None,
                             "Customers": len(rest), ycol: rest["rev"].sum(), pcol: rest["prev"].sum(),
                             "Growth": rest["rev"].sum() / rest["prev"].sum() - 1 if rest["prev"].sum() > 0 else None,
                             "Share": rest["rev"].sum() / total if total else None})
    rows.append({"Line": "Total product revenue", "_lvl": 0, "_style": "tot", "_fmt": "money", "_node": None, "Customers": by_c["CUSTOMER_ID"].nunique(),
                 ycol: total, pcol: by_c["prev"].sum(), "Growth": total / by_c["prev"].sum() - 1 if by_c["prev"].sum() else None, "Share": 1.0})
    out = pd.DataFrame(rows)
    for col in ("Customers", ycol, pcol, "Growth", "Share"):
        out[col] = pd.to_numeric(out[col], errors="coerce").astype(float)   # blanks stay NaN (shown empty), not None

    def _on(nd):
        kind, val = nd
        if kind == "seg":
            cur_open = set(ss.get(okey, []))
            cur_open ^= {val}
            ss[okey] = sorted(cur_open)
        else:
            ss["cust_pick"] = val

    show = ["Customers", ycol, pcol, "Growth", "Share"]
    if clickable:
        click_grid(out, show, "cust_tree", _on, pct_cols=("Growth", "Share"), count_cols=("Customers",), max_height=900)
    else:
        T.render_grid(out, "Line", [ycol, pcol], unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt")
    T.note("Growth compares each customer's FY%d product revenue with FY%d. Segments list their top 25 customers; the rest are summed on one line. "
           "Customer names and industries are fictional and assigned in the app (the synthetic data has customer IDs only)." % (fy, fy - 1))
    pick = ss.get("cust_pick")
    if pick and pick in set(d["CUSTOMER_ID"]):
        customer_detail(d[d["CUSTOMER_ID"] == pick], fy, f)


def customer_detail(c: pd.DataFrame, fy: int, f) -> None:
    r = c.iloc[-1]
    h1, h2 = st.columns([5, 1])
    h1.markdown("#### %s" % r["CUSTOMER"])
    if h2.button("Close", key="cust_close"):
        st.session_state["cust_pick"] = None
        st.rerun()
    cur, prv = c[c["FY"] == fy]["PRODUCT_REV_USD"].sum(), c[c["FY"] == fy - 1]["PRODUCT_REV_USD"].sum()
    churn = r["CHURN_MONTH"]
    T.kpi_tiles([{"label": "FY%d product revenue" % fy, "value": T.fmt_num(cur, f.unit),
                  "delta": ("%+.1f%% vs FY%d" % ((cur / prv - 1) * 100, fy - 1)) if prv else "New this year", "good": (cur >= prv) if prv else None},
                 {"label": "Segment", "value": "%s · %s" % (r["SIZE_TIER"], r["INDUSTRY"]), "delta": "%s edition" % r["EDITION"]},
                 {"label": "Cloud and region", "value": "%s · %s" % (r["CLOUD"], r["REGION"]), "delta": r["BILLING_MODEL"] + " contract"},
                 {"label": "Customer since", "value": pd.Timestamp(r["FIRST_MONTH"]).strftime("%b %Y"),
                  "delta": ("Churned " + pd.Timestamp(churn).strftime("%b %Y")) if pd.notna(churn) else "Active", "good": False if pd.notna(churn) else None}])
    m = c[c["PERIOD"] > c["PERIOD"].max() - pd.DateOffset(months=24)]
    long = m.melt(id_vars=["PERIOD"], value_vars=["COMPUTE_REV_USD", "STORAGE_REV_USD", "TRANSFER_REV_USD", "AI_REV_USD"], var_name="Product", value_name="USD")
    long["Product"] = long["Product"].map({"COMPUTE_REV_USD": "Compute", "STORAGE_REV_USD": "Storage", "TRANSFER_REV_USD": "Data transfer", "AI_REV_USD": "AI services"})
    long["Value"] = long["USD"] / T.UNITS[f.unit]
    T.card_title("Monthly product revenue by product, last 24 months")
    ch = alt.Chart(long).mark_bar().encode(x=alt.X("yearmonth(PERIOD):T", title=None), y=alt.Y("Value:Q", title=f.unit, stack=True),
                                           color=alt.Color("Product:N", title=None, scale=alt.Scale(range=T.PALETTE)),
                                           tooltip=[alt.Tooltip("yearmonth(PERIOD):T", title="Month"), "Product:N", alt.Tooltip("Value:Q", format=",.1f")])
    T.show_chart(ch, 220)
    t = m.sort_values("PERIOD", ascending=False)[["PERIOD", "COMPUTE_CREDITS", "COMPUTE_REV_USD", "STORAGE_REV_USD", "TRANSFER_REV_USD", "AI_REV_USD", "PRODUCT_REV_USD"]].copy()
    t["PERIOD"] = t["PERIOD"].dt.strftime("%b %Y")
    t.columns = ["Month", "Compute credits", "Compute", "Storage", "Data transfer", "AI services", "Product revenue"]
    money = ["Compute", "Storage", "Data transfer", "AI services", "Product revenue"]
    st.dataframe(t.style.format({**{k: (lambda v: T.fmt_num(v, f.unit)) for k in money}, "Compute credits": lambda v: T.fmt_count(v, 0)}),
                 hide_index=True, use_container_width=True, height=min(38 + 35 * len(t), 460))


def page_opex():
    f = T.get_filters()
    T.page_header("Operating expense sheet", "Sheets", ctx(f))
    g = Q.gl()
    if not need(g):
        return
    ver = f.version if f.version in T.GL_VERSIONS else "ACTUAL"
    if ver != f.version:
        T.note("Opex is planned by account for Actual and Budget; showing Actual.")
    fy = min(f.fiscal_year, 2027)
    d = g[(g["VERSION"] == ver) & (g["DEPT_ID"] != "CORP")].copy()
    d = T.add_period_columns(d)
    d = d[d["FY"] == fy] if f.grain != "Year" else d
    if f.dept:
        d = d[d["DEPT_ID"] == f.dept]
    if f.basis == "NON_GAAP":
        d = d[d["ADJ_TYPE"].isna()]
    d["_c"] = col_label(d, f.grain)
    cols = ordered_cols(d, f.grain)
    if not need(d):
        return
    by = st.radio("Rows", ["Account tree", "Department"], horizontal=True, key="opex_rows",
                  help="Account tree groups accounts under categories such as Payroll; open a category to see its accounts. "
                       "It covers the department picked in the Department filter at the top (all departments by default). Department lists one row per department.")
    d = split_payroll(d)
    acc_ids = d.groupby("ACCOUNT_NAME")["ACCOUNT_ID"].first().astype(str).to_dict()
    acc_tot = d.groupby("ACCOUNT_NAME")["AMOUNT_USD"].sum().to_dict()
    p0, p1 = d["PERIOD"].min(), d["PERIOD"].max()
    if by == "Account tree":
        d["_cat"] = d["ACCOUNT_ID"].astype(str).map(lambda a: OPEX_CATEGORY.get(a[:4], "Other"))
        cats = [c for c in OPEX_CATEGORY_ORDER if c in set(d["_cat"])] + sorted(set(d["_cat"]) - set(OPEX_CATEGORY_ORDER))
        oc = st.columns([1, 3])
        ss = st.session_state
        if "opex_open" in ss:
            ss["opex_open"] = [c for c in ss["opex_open"] if c in cats]
        ss.setdefault("opex_open", [])
        ss.setdefault("opex_expand_all", False)
        expand_all = oc[0].toggle("Expand all", key="opex_expand_all")
        opened = cats if expand_all else oc[1].multiselect("Open categories", cats, key="opex_open",
                                                           placeholder="Pick categories, or click a ▸ row below")
        catpiv = d.pivot_table(index="_cat", columns="_c", values="AMOUNT_USD", aggfunc="sum", fill_value=0).reindex(columns=cols, fill_value=0)
        accpiv = d.pivot_table(index=["_cat", "ACCOUNT_NAME"], columns="_c", values="AMOUNT_USD", aggfunc="sum", fill_value=0).reindex(columns=cols, fill_value=0)
        order = d.groupby("ACCOUNT_NAME")["_sort"].min()
        rows = []
        for c in cats:
            rows.append(dict(Line=("▾ " if c in opened else "▸ ") + c, _key=("cat", c), _lvl=0, _style="sub", **catpiv.loc[c].to_dict()))
            if c in opened:
                for acc in sorted(accpiv.loc[c].index, key=lambda x: order.get(x, 0)):
                    rows.append(dict(Line=acc, _key=("acc", acc), _lvl=1, _style="", **accpiv.loc[(c, acc)].to_dict()))
        piv_total = catpiv.sum()
    else:
        piv = d.pivot_table(index="DEPT_ID", columns="_c", values="AMOUNT_USD", aggfunc="sum", fill_value=0).reindex(columns=cols, fill_value=0)
        rows = [dict(Line=T.DEPT_NAMES[k], _key=("dept", k), _lvl=0, _style="", **piv.loc[k].to_dict()) for k in T.DEPT_NAMES if k in piv.index]
        piv_total = piv.sum()
    rows.append(dict(Line="Total" if not f.dept else "Total, " + T.DEPT_NAMES.get(f.dept, f.dept), _key=None, _lvl=0, _style="tot", **piv_total.to_dict()))
    out = pd.DataFrame(rows)
    show = list(cols)
    if f.grain != "Year":
        fy_name = "Total FY%d" % fy
        out[fy_name] = out[cols].sum(axis=1)
        show = [fy_name] + show
        if ver == "ACTUAL" and fy == 2027:
            b = g[(g["VERSION"] == "BUDGET_FY2027") & (g["DEPT_ID"] != "CORP")]
            if f.dept:
                b = b[b["DEPT_ID"] == f.dept]
            if f.basis == "NON_GAAP":
                b = b[b["ADJ_TYPE"].isna()]
            b = split_payroll(b)
            # fav/(unfav) is the effect on income, signed by each account's favorable_when (ADM.ACCOUNT_TYPES)
            d, b = (fr.assign(_S=fr["AMOUNT_USD"] * fr["FAVORABLE_WHEN"].map(T.fav_sign),
                              _cat=fr["ACCOUNT_ID"].astype(str).map(lambda a: OPEX_CATEGORY.get(a[:4], "Other"))) for fr in (d, b))
            keycol = {"cat": "_cat", "acc": "ACCOUNT_NAME", "dept": "DEPT_ID"}
            bud, var = [], []
            for r in rows:
                if r["_style"] == "tot":
                    bud.append(b["AMOUNT_USD"].sum()); var.append(T.foot_var(d["_S"].sum(), b["_S"].sum()))
                else:
                    kind, k = r["_key"]
                    md, mb = d[keycol[kind]] == k, b[keycol[kind]] == k
                    bud.append(b.loc[mb, "AMOUNT_USD"].sum()); var.append(T.foot_var(d.loc[md, "_S"].sum(), b.loc[mb, "_S"].sum()))
            out["Budget FY2027"] = bud
            out["Var (fav/(unfav))"] = var
            show += ["Budget FY2027", "Var (fav/(unfav))"]
    if by == "Account tree":
        opex_click_grid(out, show, cats)
    else:
        T.render_grid(out.drop(columns="_key").assign(_fmt="money"), "Line", show, unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt",
                      total_cols=[c for c in show if c.startswith("Total") or c.startswith("Budget")], max_height=1600)
    split_note = ("Salaries, bonus and benefits split GL account 6000 by each department's roster pay mix (base salary, bonus target, benefits load); "
                  "the three lines add back to the account. ") if (d["ACCOUNT_NAME"] == "Salaries").any() else ""
    T.note("Showing %s. %sPick a department in the Department filter at the top, or switch Rows to Department to compare departments." % (
        T.DEPT_NAMES.get(f.dept, f.dept) if f.dept else "all departments", split_note))
    drill = st.session_state.get("opex_drill") if by == "Account tree" else None
    if drill and drill in acc_ids:
        aid = acc_ids[drill]
        T.card_title("Transactions: %s (account %s)" % (drill, aid))
        if ver != "ACTUAL":
            T.note("Transactions exist for Actual only; switch Version to Actual to see them.")
            return
        q = ("SELECT d.post_date, d.period, d.je_id, d.line_id, d.dept_id, d.cost_center, d.entity_id, d.source, d.counterparty_name, d.doc_type, d.doc_id, "
             "d.memo, d.amount_usd FROM FPA_LAB.ACCT.GL_DETAIL d WHERE d.account_id = ? AND d.period BETWEEN ? AND ? AND d.dept_id <> 'CORP'")
        qp = [aid, pd.Timestamp(p0).strftime("%Y-%m-%d"), pd.Timestamp(p1).strftime("%Y-%m-%d")]
        if f.dept:
            q += " AND d.dept_id = ?"; qp.append(f.dept)
        det = T.run_query(q + " ORDER BY d.post_date, d.line_id", qp)
        if det.empty:
            T.empty_state("No transactions for this account in the selected period.")
            return
        det["DEPT_ID"] = det["DEPT_ID"].map(lambda x: T.DEPT_NAMES.get(x, x))
        split = drill in ("Salaries", "Bonus", "Benefits and payroll taxes")
        c1, c2, c3 = st.columns([2, 2, 1])
        c1.metric("Transactions", "{:,}".format(len(det)))
        c2.metric("Total", T.fmt_num(det["AMOUNT_USD"].sum()))
        if c3.button("Close", key="opex_drill_close"):
            st.session_state["opex_drill"] = None
            st.rerun()
        if split:
            T.note("%s is an allocated share of GL account 6000, so these are all of account 6000's postings; the %s line is %s of them." % (
                drill, drill, T.fmt_num(acc_tot.get(drill, 0))))
        elif abs(det["AMOUNT_USD"].sum() - acc_tot.get(drill, 0)) < 1:
            st.caption("Ties to the table: the transactions add up to the account's total for the period.")
        st.dataframe(det, hide_index=True, use_container_width=True, height=min(60 + 35 * len(det), 460),
                     column_config={"AMOUNT_USD": st.column_config.NumberColumn("Amount ($)", format="localized"),
                                    "DEPT_ID": st.column_config.TextColumn("Department")})


def opex_click_grid(out: pd.DataFrame, show: list, cats: list) -> None:
    """Opex account tree as a clickable table: clicking a category row (▸/▾) opens or closes it."""
    ss = st.session_state
    keys = list(out["_key"])
    tkey = "opex_grid%d" % ss.get("opex_grid_n", 0)

    def _toggle():
        ev = ss.get(tkey)
        sel = ev["selection"] if ev else {}
        rows = list(sel.get("rows", [])) + [c[0] for c in sel.get("cells", [])]
        k = keys[rows[0]] if rows and rows[0] < len(keys) else None
        if k and k[0] == "acc":
            ss["opex_drill"] = k[1]   # an account row: show its GL transactions below the table
            ss["opex_grid_n"] = ss.get("opex_grid_n", 0) + 1
            return
        if not (k and k[0] == "cat"):
            return
        cur = list(cats) if ss.get("opex_expand_all") else list(ss.get("opex_open", []))
        cur = [c for c in cur if c != k[1]] if k[1] in cur else cur + [k[1]]
        ss["opex_expand_all"] = False
        ss["opex_open"] = [c for c in cats if c in cur]
        ss["opex_grid_n"] = ss.get("opex_grid_n", 0) + 1   # new table key: clears the row highlight so every click toggles

    disp = out[["Line"] + show].copy()
    disp["Line"] = [("\u00a0" * 6 + x) if lv else x for x, lv in zip(disp["Line"], out["_lvl"])]
    shade = {"sub": "background-color: #EEF3F8; font-weight: 600", "tot": "background-color: #DDE6F0; font-weight: 700"}
    sty = (disp.style.format({c: (lambda v: T.fmt_num(v)) for c in show})
           .apply(lambda r: [shade.get(out.loc[r.name, "_style"], "")] * len(r), axis=1))
    cfg = {"Line": st.column_config.TextColumn("Line", width="medium" if T.is_phone() else "large", pinned=True)}
    st.dataframe(sty, hide_index=True, use_container_width=True, column_config=cfg, on_select=_toggle, selection_mode=["single-row", "single-cell"],
                 key=tkey, height=min(38 + 35 * len(disp), 1200))
    st.caption("Click a ▸ category row to open it and ▾ to close it, or use Expand all. Click an account row to see its transactions.")


# Expense categories for the Opex account tree (by GL account number)
OPEX_CATEGORY = {"6000": "Payroll and benefits", "6600": "Payroll and benefits", "6050": "Payroll and benefits",
                 "5100": "Payroll and benefits", "5200": "Payroll and benefits",
                 "6100": "Technology and cloud", "6700": "Technology and cloud", "5000": "Technology and cloud", "5010": "Technology and cloud",
                 "5020": "Technology and cloud", "5030": "Technology and cloud",
                 "6200": "Marketing", "6300": "Travel and entertainment", "6400": "Facilities", "6500": "Professional fees",
                 "6800": "Non-cash and one-time", "5300": "Non-cash and one-time", "7100": "Non-cash and one-time", "7200": "Non-cash and one-time",
                 "7300": "Non-cash and one-time"}
OPEX_CATEGORY_ORDER = ["Payroll and benefits", "Technology and cloud", "Marketing", "Travel and entertainment", "Facilities", "Professional fees",
                       "Non-cash and one-time"]


def split_payroll(d: pd.DataFrame) -> pd.DataFrame:
    """Split GL account 6000 (salaries and benefits) into salaries, bonus and benefits by each department's roster pay mix.
    Leaves the rows as they are when pay is masked for the role. Adds _sort for ordering accounts."""
    d = d.copy()
    d["_sort"] = d["SORT_ORDER"] if "SORT_ORDER" in d else 0
    is_pay = d["ACCOUNT_ID"].astype(str) == "6000"
    ro = Q.roster()
    if not is_pay.any() or ro.empty or ro["BASE_SALARY_USD"].isna().all():
        return d
    ro = ro.dropna(subset=["BASE_SALARY_USD"])
    base = ro["BASE_SALARY_USD"].astype(float); bon = base * ro["BONUS_TARGET_PCT"].astype(float)
    ben = (base + bon) * ro["BENEFITS_LOAD_PCT"].astype(float)
    mix = pd.DataFrame({"DEPT_ID": ro["DEPT_ID"], "s": base, "b": bon, "n": ben}).groupby("DEPT_ID").sum()
    allmix = mix.sum()
    mix = mix.div(mix.sum(axis=1), axis=0); allmix = allmix / allmix.sum()
    pay = d[is_pay]
    parts = []
    for col, name, off in (("s", "Salaries", 0.0), ("b", "Bonus", 0.1), ("n", "Benefits and payroll taxes", 0.2)):
        w = pay["DEPT_ID"].map(mix[col]).fillna(allmix[col])
        parts.append(pay.assign(ACCOUNT_NAME=name, AMOUNT_USD=pay["AMOUNT_USD"] * w, _sort=pay["_sort"] + off))
    return pd.concat([d[~is_pay]] + parts, ignore_index=True)


def page_headcount():
    f = T.get_filters()
    T.page_header("Workforce planning", "Sheets", ctx(f))
    hc, reqs, ros = Q.hc_monthly(), Q.open_reqs(), Q.roster()
    if not need(hc, "Headcount data is not loaded yet. Run sql/09c_headcount.sql."):
        return
    depts = [f.dept] if f.dept else list(T.DEPT_NAMES)[:-1]
    hcd = hc[hc["DEPT_ID"].isin(depts)]
    rq = reqs[reqs["DEPT_ID"].isin(depts)].copy() if not reqs.empty else reqs
    rec = Q.hc_gl_recon()
    # ---------------- what-if (session only)
    with st.expander("What-if: hiring timing and freeze (session only, nothing is saved)", expanded=True):
        c1, c2, c3 = st.columns(3)
        months = list(pd.date_range("2027-02-01", "2028-01-01", freq="MS"))
        delay = c1.slider("Delay all open reqs (months)", 0, 6, 0, key="hc_delay")
        freeze = c2.selectbox("Hiring freeze from", ["No freeze"] + [m.strftime("%b %Y") for m in months], key="hc_freeze")
        fsel = c3.selectbox("Freeze applies to", ["All departments in view"] + [T.DEPT_NAMES[d] for d in depts], key="hc_fd")
        fdepts = [T.DEPT_NAMES[d] for d in depts] if fsel == "All departments in view" else [fsel]
    base_fc = Q.forecast()

    def plan(delay_m, freeze_lbl):
        if rq.empty:
            return pd.DataFrame()
        r = rq.copy()
        r["START"] = r["PLANNED_START_MONTH"] + pd.DateOffset(months=delay_m)
        if freeze_lbl != "No freeze":
            fz = pd.Timestamp(pd.to_datetime(freeze_lbl, format="%b %Y"))
            mask = r["DEPT_ID"].map(T.DEPT_NAMES).isin(fdepts) & (r["START"] >= fz)
            r.loc[mask, "START"] = pd.Timestamp("2099-01-01")
        out = []
        for m in months:
            a = r[r["START"] <= m]
            cost = (a["BASE_SALARY_USD"] * (1 + a["BONUS_TARGET_PCT"]) * (1 + a["BENEFITS_LOAD_PCT"]) / 12 * 1.035 ** (m.year - 2026)).sum()
            out.append(dict(PERIOD=m, reqs=len(a), cost=float(cost)))
        return pd.DataFrame(out)

    base_p, what_p = plan(0, "No freeze"), plan(delay, freeze)
    cur = hcd[hcd["PERIOD"] == "2027-01-01"]["ENDING_HEADCOUNT"].sum()
    save = (base_p["cost"].sum() - what_p["cost"].sum()) if not base_p.empty else 0.0
    fy28 = base_fc[base_fc["FISCAL_YEAR"] == 2028] if not base_fc.empty else base_fc
    rev28 = fy28["TOTAL_REV"].sum() if not fy28.empty else 0
    m_base = fy28["NONGAAP_OP_INCOME"].sum() / rev28 if rev28 else None
    m_new = (fy28["NONGAAP_OP_INCOME"].sum() + save) / rev28 if rev28 else None
    tie = rec[rec["FISCAL_YEAR"] == 2027] if not rec.empty else rec
    tie_pct = (tie["GL_PEOPLE_COST_USD"].sum() / tie["ROSTER_PEOPLE_COST_USD"].sum() - 1) if not tie.empty else None
    T.kpi_tiles([
        {"label": "Current headcount · Jan 2027", "value": T.fmt_count(cur)},
        {"label": "Open reqs (FY2028)", "value": T.fmt_count(len(rq))},
        {"label": "FY2028 ending HC · plan → what-if", "value": "%s → %s" % (T.fmt_count(cur + (base_p["reqs"].iloc[-1] if not base_p.empty else 0)),
                                                                              T.fmt_count(cur + (what_p["reqs"].iloc[-1] if not what_p.empty else 0)))},
        {"label": "FY2028 people-cost saving", "value": T.fmt_num(save, f.unit) if save else "$0K", "good": save > 0 if save else None,
         "delta": None if save else "No change yet: delay reqs or set a freeze above"},
        {"label": "FY2028 non-GAAP op margin", "value": "%s → %s" % (T.fmt_pct(m_base), T.fmt_pct(m_new)) if m_base is not None else "–"},
        {"label": "Calculated personnel cost vs. GL actuals, FY2027", "value": T.fmt_pct(tie_pct, 2) if tie_pct is not None else "–",
         "delta": "GL actuals minus calculated cost · accounts 6000, 5100, 5200"},
    ])
    t1, t2, t3, t4, t5 = st.tabs(["Workforce plan", "Roster", "Open requisitions", "Hires vs plan & attrition", "GL tie-out"])
    with t1:
        if not base_p.empty:
            ch_d = pd.concat([base_p.assign(Plan="Working forecast"), what_p.assign(Plan="What-if")])
            ch_d["Headcount"] = cur + ch_d["reqs"]
            c1, c2 = st.columns(2)
            with c1:
                T.card_title("FY2028 headcount: plan vs what-if")
                ch = alt.Chart(ch_d).mark_line(point=True).encode(
                    x=alt.X("PERIOD:T", title=None, axis=T.month_axis()),
                    y=alt.Y("Headcount:Q", title="Headcount", scale=alt.Scale(zero=False)),
                    color=alt.Color("Plan:N", scale=alt.Scale(range=[T.BLUE, T.AMBER])))
                T.show_chart(ch, 240, "stroke")
            with c2:
                T.card_title("New-hire people cost by month")
                ch_d["Value"] = ch_d["cost"] / T.UNITS[f.unit]
                ch = alt.Chart(ch_d).mark_bar(opacity=0.85).encode(
                    x=alt.X("yearmonth(PERIOD):T", title=None, axis=T.month_axis()), xOffset="Plan:N",
                    y=alt.Y("Value:Q", title=f.unit), color=alt.Color("Plan:N", scale=alt.Scale(range=[T.BLUE, T.AMBER])))
                T.show_chart(ch, 240)
        workforce_table(hcd, rq, f)
    with t2:
        if need(ros, "Roster is not available."):
            r = ros[ros["DEPT_ID"].isin(depts)].copy()
            r["Department"] = r["DEPT_ID"].map(T.DEPT_NAMES)
            masked = r["BASE_SALARY_USD"].isna().all()
            if masked:
                r["Compensation"] = "Restricted"
                st.dataframe(r[["EMPLOYEE_ID", "EMPLOYEE_NAME", "Department", "JOB_TITLE", "JOB_LEVEL", "LOCATION", "START_DATE", "Compensation", "STATUS"]],
                             hide_index=True, width="stretch", height=420,
                             column_config={"EMPLOYEE_ID": "ID", "EMPLOYEE_NAME": "Name", "JOB_TITLE": "Role", "JOB_LEVEL": "Level",
                                            "LOCATION": "Location", "START_DATE": st.column_config.DateColumn("Start date", format="MMM D, YYYY"),
                                            "STATUS": "Status"})
                T.note("Individual compensation is masked by policy for this app's read-only role; plans use department totals.")
            else:
                # Same compensation columns and units as the Open requisitions table: base salary, annual loaded cost, SBC grant (all $K).
                r["Annual loaded cost"] = r["BASE_SALARY_USD"] * (1 + r["BONUS_TARGET_PCT"]) * (1 + r["BENEFITS_LOAD_PCT"])
                cols_ = ["EMPLOYEE_ID", "EMPLOYEE_NAME", "Department", "JOB_TITLE", "BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD",
                         "JOB_LEVEL", "LOCATION", "START_DATE", "STATUS"]
                cfg = {"EMPLOYEE_ID": "ID", "EMPLOYEE_NAME": "Name", "JOB_TITLE": "Role", "JOB_LEVEL": "Level", "LOCATION": "Location",
                       "START_DATE": st.column_config.DateColumn("Start date", format="MMM D, YYYY"), "STATUS": "Status",
                       "BASE_SALARY_USD": T.money_column("Base salary"), "Annual loaded cost": T.money_column("Annual loaded cost"),
                       "SBC_GRANT_USD": T.money_column("SBC grant (4-yr)")}
                if T.is_phone():
                    ph = r[["EMPLOYEE_NAME", "BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]].copy()
                    for c_ in ("BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"):
                        ph[c_] = ph[c_].astype(float) / 1000.0
                    T.scroll_table(ph.rename(columns={"EMPLOYEE_NAME": "Name", "BASE_SALARY_USD": "Base salary ($K)",
                                                      "Annual loaded cost": "Loaded annual ($K)", "SBC_GRANT_USD": "SBC grant ($K)"}), height=460)
                    with st.expander("All roster columns"):
                        st.dataframe(T.to_k(r[cols_], ["BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]), hide_index=True, width="stretch", height=420, column_config=cfg)
                else:
                    st.dataframe(T.to_k(r[cols_], ["BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]), hide_index=True, width="stretch", height=420, column_config=cfg)
                T.note("Annual loaded cost = base salary x (1 + bonus target %) x (1 + benefits load %), the same formula the requisitions use and the one behind "
                       "people cost (salary, bonus, benefits). Amounts in $K, annual. Synthetic compensation.")
    with t3:
        if need(rq, "No open requisitions."):
            r = rq.copy()
            r["Department"] = r["DEPT_ID"].map(T.DEPT_NAMES)
            r["Annual loaded cost"] = r["BASE_SALARY_USD"] * (1 + r["BONUS_TARGET_PCT"]) * (1 + r["BENEFITS_LOAD_PCT"])
            st.dataframe(T.to_k(r[["REQ_ID", "Department", "JOB_TITLE", "JOB_LEVEL", "LOCATION", "STATUS", "PLANNED_START_MONTH", "BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]], ["BASE_SALARY_USD", "Annual loaded cost", "SBC_GRANT_USD"]),
                         hide_index=True, width="stretch", height=420,
                         column_config={"REQ_ID": "Req", "JOB_TITLE": "Role", "JOB_LEVEL": "Level", "LOCATION": "Location", "STATUS": "Status",
                                        "PLANNED_START_MONTH": st.column_config.DateColumn("Planned start", format="MMM YYYY"),
                                        "BASE_SALARY_USD": T.money_column("Base salary"), "Annual loaded cost": T.money_column("Annual loaded cost"),
                                        "SBC_GRANT_USD": T.money_column("SBC grant (4-yr)")})
    with t4:
        hv, at = Q.hires_vs_plan(), Q.attrition()
        c1, c2 = st.columns(2)
        with c1:
            T.card_title("FY2027 hires: actual vs plan")
            if need(hv):
                h = hv[(hv["FISCAL_YEAR"] == 2027) & hv["DEPT_ID"].isin(depts)].copy()
                h["PERIOD"] = pd.to_datetime(h["PERIOD"])
                m = h.groupby("PERIOD")[["ACTUAL_HIRES", "PLANNED_HIRES"]].sum().reset_index().rename(columns={"ACTUAL_HIRES": "ACTUAL", "PLANNED_HIRES": "PLAN"})
                T.hires_line_chart(m, "hc_hires_cum")
                bd = h.groupby("DEPT_ID")[["ACTUAL_HIRES", "PLANNED_HIRES"]].sum().reset_index()
                bd.insert(0, "Department", bd.pop("DEPT_ID").map(T.DEPT_NAMES))
                bd["Variance"] = bd["ACTUAL_HIRES"] - bd["PLANNED_HIRES"]
                st.dataframe(bd, hide_index=True, width="stretch",
                             column_config={"ACTUAL_HIRES": st.column_config.NumberColumn("Actual hires", format="%d"),
                                            "PLANNED_HIRES": st.column_config.NumberColumn("Planned hires", format="%d"),
                                            "Variance": st.column_config.NumberColumn("Variance", format="%+d")})
        with c2:
            T.card_title("Planned attrition, FY2028 (backfilled)")
            if need(at):
                a = at[(at["FISCAL_YEAR"] == 2028) & at["DEPT_ID"].isin(depts)].copy()
                a["Department"] = a["DEPT_ID"].map(T.DEPT_NAMES)
                st.dataframe(a[["Department", "ANNUAL_ATTRITION_PCT", "AVG_HEADCOUNT", "EXPECTED_DEPARTURES"]], hide_index=True, width="stretch",
                             column_config={"ANNUAL_ATTRITION_PCT": st.column_config.NumberColumn("Attrition rate", format="percent"),
                                            "AVG_HEADCOUNT": st.column_config.NumberColumn("Avg headcount", format="%.1f"),
                                            "EXPECTED_DEPARTURES": st.column_config.NumberColumn("Expected departures", format="%.1f")})
                T.note("The synthetic roster holds current employees only, so recorded attrition is zero; the plan uses these rates.")
    with t5:
        if need(rec, "Tie-out is not available."):
            r = rec[rec["DEPT_ID"].isin(depts)].groupby("FISCAL_YEAR")[["ROSTER_PEOPLE_COST_USD", "GL_PEOPLE_COST_USD", "DIFFERENCE_USD"]].sum().reset_index()
            r["Line"] = "FY" + r["FISCAL_YEAR"].astype(str)
            r["Difference %"] = r["DIFFERENCE_USD"] / r["ROSTER_PEOPLE_COST_USD"]
            T.card_title("Calculated personnel cost vs. GL actuals")
            out = r.rename(columns={"ROSTER_PEOPLE_COST_USD": "Calculated personnel cost", "GL_PEOPLE_COST_USD": "GL actuals", "DIFFERENCE_USD": "Difference"})
            T.render_grid(out.assign(_fmt="money"), "Line", ["Calculated personnel cost", "GL actuals", "Difference"], unit=f.unit, fmt_col="_fmt")
            T.note("Calculated personnel cost is the monthly cash cost of everyone employed at month end, summed for the year. GL actuals are accounts 6000 (sales, marketing, R&D, G&A), 5100 (support) and 5200 (professional services). "
                   "Difference = GL actuals minus calculated cost, a synthetic accrual true-up, within about ±0.6% of the calculated cost by department for the year.")


def _tbh_cost(rq: pd.DataFrame, periods) -> pd.DataFrame:
    """Monthly cash cost of open requisitions (to be hired) by department, from each req's planned start: base x (1 + bonus) x (1 + benefits) / 12,
    with the 3.5% January merit step used across the workforce plan."""
    out = []
    if rq is None or rq.empty:
        return pd.DataFrame(columns=["PERIOD", "DEPT_ID", "TBH_COST"])
    for m in periods:
        a = rq[rq["PLANNED_START_MONTH"] <= m]
        if a.empty:
            continue
        c = (a["BASE_SALARY_USD"] * (1 + a["BONUS_TARGET_PCT"]) * (1 + a["BENEFITS_LOAD_PCT"]) / 12 * 1.035 ** (m.year - 2026))
        for d_, v in c.groupby(a["DEPT_ID"]).sum().items():
            out.append(dict(PERIOD=m, DEPT_ID=d_, TBH_COST=float(v)))
    return pd.DataFrame(out, columns=["PERIOD", "DEPT_ID", "TBH_COST"])


def workforce_table(hcd: pd.DataFrame, rq: pd.DataFrame, f) -> None:
    """Workforce plan grid: headcount and people cost by department, by month, quarter or year, for employees (actuals),
    to-be-hired open requisitions (TBH), or both. Headcount is the period-end count; cost is the sum over the period."""
    c1, c2, c3 = st.columns([2, 2, 2])
    grain = c1.segmented_control("View by", ["Month", "Quarter", "Year"], default=f.grain if f.grain in ("Month", "Quarter", "Year") else "Quarter",
                                 key="hc_grain") or "Quarter"
    who = c2.segmented_control("Show", ["Actuals", "TBH", "Both"], default="Both", key="hc_who",
                               help="Actuals = employees on the roster. TBH = to be hired: open requisitions from their planned start month.") or "Both"
    fys = sorted(int(x) for x in hcd["FISCAL_YEAR"].unique())
    if grain == "Year":
        yrs = fys
        c3.caption("Every fiscal year, FY%d to FY%d. Headcount is the year-end count." % (fys[0], fys[-1]))
    else:
        dflt = fys[-1]   # the plan year, where open reqs (TBH) start
        yrs = [c3.selectbox("Fiscal year", fys[::-1], index=fys[::-1].index(dflt), key="hc_fy", format_func=lambda x: "FY%d" % x)]
    w = hcd[hcd["FISCAL_YEAR"].isin(yrs)].copy()
    w = T.add_period_columns(w)
    tc = _tbh_cost(rq, sorted(w["PERIOD"].unique()))
    w = w.merge(tc, on=["PERIOD", "DEPT_ID"], how="left")
    w["TBH_COST"] = w["TBH_COST"].fillna(0.0)
    w["TBH_HC"] = w["REQS_FILLED"].fillna(0)
    w["EMP_HC"] = w["ENDING_HEADCOUNT"] - w["TBH_HC"]
    w["EMP_COST"] = (w["PEOPLE_COST_USD"] - w["TBH_COST"]).clip(lower=0)
    w["_c"] = col_label(w, grain)
    cols = ordered_cols(w, grain)
    w = w.sort_values("PERIOD")
    hc_ = lambda col: w.groupby(["DEPT_ID", "_c"])[col].last().unstack().reindex(columns=cols)
    cs_ = lambda col: w.groupby(["DEPT_ID", "_c"])[col].sum().unstack().reindex(columns=cols)
    parts = {"Actuals": ("Employees (actuals)", "EMP_HC", "EMP_COST"), "TBH": ("To be hired (open reqs)", "TBH_HC", "TBH_COST")}
    pick = ["Actuals", "TBH"] if who == "Both" else [who]
    rows = []
    for title, fn, kind, fmt in (("Ending headcount", hc_, 1, "count"), ("People cost (salary, bonus, benefits)", cs_, 2, "money")):
        rows.append(dict(Line=title, _lvl=0, _style="hdr", _fmt=fmt))
        tot = None
        for k in pick:
            lab, hcol, ccol = parts[k]
            g = fn(hcol if kind == 1 else ccol)
            if who == "Both":
                rows.append(dict(Line=lab, _lvl=1, _style="hdr", _fmt=fmt))
            for dpt in g.index:
                if g.loc[dpt].abs().sum() == 0 and k == "TBH":
                    continue
                rows.append(dict(Line=T.DEPT_NAMES.get(dpt, dpt), _lvl=2 if who == "Both" else 1, _style="", _fmt=fmt, **g.loc[dpt].to_dict()))
            if who == "Both":
                rows.append(dict(Line="Total " + lab[0].lower() + lab[1:], _lvl=1, _style="sub", _fmt=fmt, **g.sum().to_dict()))
            tot = g.sum() if tot is None else tot + g.sum()
        rows.append(dict(Line="Total headcount" if kind == 1 else "Total people cost", _lvl=0, _style="tot", _fmt=fmt, **tot.to_dict()))
    T.card_title("Workforce plan, %s by %s%s" % ({"Both": "employees and TBH", "Actuals": "employees (actuals)", "TBH": "to be hired (open reqs)"}[who],
                                                 grain.lower(), "" if grain == "Year" else ", FY%d" % yrs[0]))
    T.render_grid(pd.DataFrame(rows), "Line", cols, unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt", max_height=1400)
    T.note("Actuals are employees on the roster; TBH (to be hired) are open requisitions from their planned start month, in FY2028 when the working forecast adds them. "
           "Headcount is the count at the end of each period; people cost is the cash cost for the period: base salary x (1 + bonus target) x (1 + benefits load) / 12, "
           "with a 3.5% merit step each January. Stock-based pay is not included (it posts to account 6050).")


def page_scenarios():
    f = T.get_filters()
    T.page_header("Scenario planning", "Planning", ctx(f))
    s = dict(st.session_state.get("scn", SCN_DEFAULT))
    with st.form("scn_form", border=True):
        c1, c2, c3 = st.columns(3)
        s["opt"] = c1.slider("Customer optimization (% of compute)", 0.0, 0.30, s["opt"], 0.01, format="%.2f")
        s["price"] = c1.slider("Price per credit change", -0.10, 0.10, s["price"], 0.01, format="%.2f")
        s["mix"] = c2.slider("Business Critical mix shift", 0.0, 0.40, s["mix"], 0.05, format="%.2f")
        s["host"] = c2.slider("Hyperscaler hosting cost change", -0.10, 0.20, s["host"], 0.01, format="%.2f")
        s["ai"] = c3.slider("AI (Cortex) adoption multiplier", 0.5, 3.0, s["ai"], 0.25)
        s["down"] = c3.slider("Top customer downsell", 0.0, 0.8, s["down"], 0.1, format="%.1f")
        a, b, _ = st.columns([1, 1, 4])
        run = a.form_submit_button("Run scenario", type="primary")
        reset = b.form_submit_button("Reset")
    if run:
        st.session_state["scn"] = s
    if reset:
        st.session_state["scn"] = dict(SCN_DEFAULT)
    base, scn = forecast_frame(None), forecast_frame(scenario_params())
    if not need(base, "The forecast is not available yet (sql/06)."):
        return

    def ann(d):
        g = d.groupby("FISCAL_YEAR").agg(prod=("PRODUCT_REV", "sum"), rev=("TOTAL_REV", "sum"), ng=("NONGAAP_OP_INCOME", "sum"),
                                         ga=("GAAP_OP_INCOME", "sum"), fcf=("FREE_CASH_FLOW", "sum"), nrr=("NRR", "max"), cash=("ENDING_CASH", "last"))
        g["ngm"], g["gam"] = g["ng"] / g["rev"], g["ga"] / g["rev"]
        return g

    A, B = ann(base), ann(scn if not scn.empty else base)
    y = 2028
    T.kpi_tiles([
        {"label": "FY2028 product revenue", "value": T.fmt_num(B.loc[y, "prod"], "$K"), "delta": "%s vs base" % T.fmt_num(T.foot_var(B.loc[y, "prod"], A.loc[y, "prod"]), "$K"),
         "good": B.loc[y, "prod"] >= A.loc[y, "prod"]},
        {"label": "FY2028 NRR", "value": T.fmt_pct(B.loc[y, "nrr"], 0), "delta": "base %s" % T.fmt_pct(A.loc[y, "nrr"], 0)},
        {"label": "FY2028 non-GAAP op margin", "value": T.fmt_pct(B.loc[y, "ngm"]), "delta": "base %s" % T.fmt_pct(A.loc[y, "ngm"]), "good": B.loc[y, "ngm"] >= A.loc[y, "ngm"]},
        {"label": "FY2028 GAAP op margin", "value": T.fmt_pct(B.loc[y, "gam"]), "delta": "base %s" % T.fmt_pct(A.loc[y, "gam"])},
        {"label": "FY2030 ending cash", "value": T.fmt_num(B.loc[2030, "cash"], "$K"), "delta": "base %s" % T.fmt_num(A.loc[2030, "cash"], "$K")},
    ])
    yrs = [int(x) for x in sorted(A.index)]
    T.card_title("Income statement: working forecast vs scenario")
    c1, c2 = st.columns([2, 3])
    fy = c1.segmented_control("Fiscal year", yrs, default=yrs[0], key="scn_fy", format_func=lambda x: "FY%d" % x) or yrs[0]
    sb = "NON_GAAP" if f.basis == "NON_GAAP" else "GAAP"
    c2.caption("Basis: %s (change it in the filter bar)." % ("non-GAAP" if sb == "NON_GAAP" else "GAAP"))

    def fy_long(fc, ver):
        d = long_from_forecast(fc, ver)
        if d.empty:
            return d
        d = T.add_period_columns(d)
        return with_accounts(apply_basis(d[d["FY"] == fy], sb))

    pnl_compare({"Working forecast": fy_long(base, "FORECAST_BASE"), "Scenario": fy_long(scn if not scn.empty else base, "SCENARIO")},
                "scn_pnl", diff=("Scenario", "Working forecast", "Scenario vs forecast"))
    T.note("The forecast is planned by P&L line. Accounts under each line are split by the FY2027 Base budget mix, so line totals are exact and accounts are indicative. "
           "Rows named for a non-GAAP adjustment (SBC-related, amortization and so on) are the GAAP-only amounts in that line.")
    T.card_title("Key metrics by year")
    rows = []
    for lbl, k, fmt in (("Product revenue", "prod", "money"), ("Total revenue", "rev", "money"), ("Non-GAAP operating income", "ng", "money"),
                        ("Non-GAAP operating margin", "ngm", "pct"), ("GAAP operating income", "ga", "money"), ("GAAP operating margin", "gam", "pct"),
                        ("Free cash flow", "fcf", "money"), ("Net revenue retention", "nrr", "pct")):
        r = dict(Line=lbl, _fmt=fmt, _style="pct" if fmt == "pct" else "", _lvl=0)
        for yy in A.index:
            r["FY%d base" % yy] = A.loc[yy, k]
            r["FY%d scenario" % yy] = B.loc[yy, k]
        rows.append(r)
    cols = [c for c in rows[0] if c.startswith("FY")]
    T.render_grid(pd.DataFrame(rows), "Line", cols, unit=f.unit, fmt_col="_fmt", style_col="_style", level_col="_lvl")
    d = pd.concat([base.assign(Version="Working Forecast"), scn.assign(Version="Scenario")])
    d["Value"] = d["PRODUCT_REV"] / T.UNITS[f.unit]
    ch = alt.Chart(d).mark_line(strokeWidth=2).encode(x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")),
        y=alt.Y("Value:Q", title="Product revenue " + f.unit), color=alt.Color("Version:N", scale=alt.Scale(domain=["Working Forecast", "Scenario"], range=[T.BLUE, T.AMBER])))
    T.show_chart(ch, 260, "stroke")
    T.note("The scenario runs the Snowpark forecast procedure with your inputs; nothing is saved. Pick Version → Scenario in the sidebar to see it in every report.")


def page_ml():
    f = T.get_filters()
    T.page_header("ML forecast & anomalies", "Planning", ctx(f))
    ml, an = Q.ml_vs_plan(), Q.anomalies()
    c1, c2 = st.columns(2)
    with c1:
        T.card_title("FY2028 product revenue: driver plan vs ML forecast (90% band)")
        if need(ml, "Run sql/08 to train the forecast model."):
            m = ml.copy()
            for c in ("PLAN_PRODUCT_REV", "ML_FORECAST", "ML_LOWER_90", "ML_UPPER_90"):
                m[c] = m[c] / T.UNITS[f.unit]
            band = alt.Chart(m).mark_area(color=T.SKY, opacity=0.18).encode(x=alt.X("PERIOD:T", title=None, axis=alt.Axis(format="%Y-%m-%d")),
                                                                            y=alt.Y("ML_LOWER_90:Q", title=f.unit), y2="ML_UPPER_90:Q")
            lines = alt.Chart(m.melt(id_vars="PERIOD", value_vars=["PLAN_PRODUCT_REV", "ML_FORECAST"], var_name="s", value_name="v").replace(
                {"PLAN_PRODUCT_REV": "Driver plan", "ML_FORECAST": "ML forecast"})).mark_line(strokeWidth=2).encode(
                x="PERIOD:T", y="v:Q", color=alt.Color("s:N", title=None, scale=alt.Scale(range=[T.NAVY, T.SKY])))
            T.show_chart(band + lines, 300, "stroke")
            inside = (ml["CHECK_FLAG"] == "WITHIN BAND").mean()
            T.note("%s of plan months fall inside the ML 90%% band." % T.fmt_pct(inside, 0))
    with c2:
        T.card_title("Daily hyperscaler hosting spend and flagged anomalies")
        if need(an, "Run sql/08 to score hosting spend."):
            a = an.copy()
            a["AMOUNT_USD"] = a["AMOUNT_USD"] / 1000.0; a["UPPER_BOUND"] = a["UPPER_BOUND"] / 1000.0
            base = alt.Chart(a).mark_line(strokeWidth=1).encode(x=alt.X("SPEND_DATE:T", title=None), y=alt.Y("AMOUNT_USD:Q", title="$K per day"),
                                                               color=alt.Color("CLOUD:N", title=None, scale=alt.Scale(range=[T.BLUE, T.TEAL, T.AMBER])))
            pts = alt.Chart(a[a["IS_ANOMALY"] & (a["AMOUNT_USD"] > a["UPPER_BOUND"])]).mark_point(color=T.RED, size=90, filled=True).encode(
                x="SPEND_DATE:T", y="AMOUNT_USD:Q", tooltip=["CLOUD", alt.Tooltip("SPEND_DATE:T"), alt.Tooltip("AMOUNT_USD:Q", format="$,.1f", title="$K")])
            T.show_chart(base + pts, 300)
            top = a[a["IS_ANOMALY"] & (a["AMOUNT_USD"] > a["UPPER_BOUND"])].sort_values("DISTANCE", ascending=False).head(5)
            st.dataframe(top[["CLOUD", "SPEND_DATE", "AMOUNT_USD", "UPPER_BOUND"]], hide_index=True, width="stretch",
                         column_config={"CLOUD": "Cloud", "SPEND_DATE": st.column_config.DateColumn("Date"),
                                        "AMOUNT_USD": T.money_column("Spend"), "UPPER_BOUND": T.money_column("Expected max")})


def _fy27(version: str, basis: str, dept) -> pd.DataFrame:
    d = long_pnl(version)
    if d is None or d.empty:
        return d
    d = d[d["FY"] == 2027]
    if dept:
        d = d[d["DEPT_ID"] == dept]
    return apply_basis(d, basis)


def _case_rows(t: dict) -> dict:
    rev = t["rev"]
    return {"Product revenue": t["prod"], "Total revenue": rev, "Gross profit": t["gp"], "Gross margin %": t["gp"] / rev if rev else None,
            "Total operating expenses": t["opx"], "Operating income (loss)": t["oi"], "Operating margin %": t["oi"] / rev if rev else None}


def _position(a: float, lo: float, base: float, hi: float) -> str:
    if a < lo:
        return "below Low"
    if a < base:
        return "between Low and Base"
    if a <= hi:
        return "between Base and High"
    return "above High"


def page_plan_compare():
    f = T.get_filters()
    basis = "NON_GAAP" if f.basis == "BOTH" else f.basis
    blabel = "non-GAAP" if basis == "NON_GAAP" else "GAAP"
    T.page_header("Budget cases & forecasts", "Reports", "FY2027  ·  %s  ·  %s  ·  %s" % (f.dept_label, blabel, f.unit))
    view = st.segmented_control("View", ["Budget cases", "Forecast vs prior forecast"], default="Budget cases", key="pc_view") or "Budget cases"
    act = _fy27("ACTUAL", basis, f.dept)
    if not need(act):
        return
    if view == "Budget cases":
        cols = {"Actual": "ACTUAL", "Low": "BUDGET_FY2027_LOW", "Base": "BUDGET_FY2027", "High": "BUDGET_FY2027_HIGH"}
        rows = {k: _case_rows(totals(_fy27(v, basis, f.dept))) for k, v in cols.items()}
        a, lo, b, hi = (rows[k]["Operating income (loss)"] for k in ("Actual", "Low", "Base", "High"))
        T.kpi_tiles([{"label": "Actual %s operating income" % blabel, "value": T.fmt_num(a, f.unit), "delta": _position(a, lo, b, hi)},
                     {"label": "Low · Base · High", "value": " · ".join(T.fmt_num(x, f.unit) for x in (lo, b, hi))},
                     {"label": "Actual vs Base", "value": T.fmt_num(T.foot_var(a, b), f.unit), "good": a >= b,
                      "delta": T.fmt_pct((a - b) / abs(b)) if b else ""},
                     {"label": "Actual revenue vs Base", "value": T.fmt_num(T.foot_var(rows["Actual"]["Total revenue"], rows["Base"]["Total revenue"]), f.unit),
                      "good": rows["Actual"]["Total revenue"] >= rows["Base"]["Total revenue"]}])
        T.card_title("FY2027 income statement by budget case")
        pnl_compare({k: _fy27(v, basis, f.dept) for k, v in cols.items()}, "pc_cases", diff=("Actual", "Base", "Actual vs Base"))
        T.note("Low and High flex the Base budget by account: product revenue and commissions -/+9%, professional services -/+5%, "
               "hosting -/+7%, salaries -/+3%, support staff -/+2%, marketing programs -/+10%, other opex -/+3%, SBC -/+3%; "
               "rent, amortization, acquisition costs, interest and taxes unchanged. Actual " + blabel + " operating income lands "
               + _position(a, lo, b, hi) + ".")
        return
    cols = {"Base budget": "BUDGET_FY2027", "Forecast at Q2 close": "FCST_Q2_FY2027", "Forecast at Q3 close": "FCST_Q3_FY2027", "Actual": "ACTUAL"}
    frames = {k: _fy27(v, basis, f.dept) for k, v in cols.items()}
    rows = {k: _case_rows(totals(v)) for k, v in frames.items()}
    q2, q3 = rows["Forecast at Q2 close"]["Operating income (loss)"], rows["Forecast at Q3 close"]["Operating income (loss)"]
    T.kpi_tiles([{"label": "FY2027 %s operating income · forecast at Q2 close" % blabel, "value": T.fmt_num(q2, f.unit), "delta": "actuals Feb–Jul 2026"},
                 {"label": "Forecast at Q3 close", "value": T.fmt_num(q3, f.unit), "delta": "actuals Feb–Oct 2026"},
                 {"label": "Change since last quarter", "value": T.fmt_num(T.foot_var(q3, q2), f.unit), "good": q3 >= q2},
                 {"label": "Final actual", "value": T.fmt_num(rows["Actual"]["Operating income (loss)"], f.unit)}])
    T.card_title("FY2027 income statement by forecast")
    pnl_compare(frames, "pc_fcst", diff=("Forecast at Q3 close", "Forecast at Q2 close", "Change Q3 vs Q2"))
    # Change bridge: operating-line effects on a non-GAAP view, then (GAAP only) the adjustment types
    ng2, ng3 = (apply_basis(_fy27(cols[k], "GAAP", f.dept), "NON_GAAP") for k in ("Forecast at Q2 close", "Forecast at Q3 close"))
    l2, l3 = totals(ng2)["lines"], totals(ng3)["lines"]
    steps = [("Forecast at Q2 close", q2, "start")]
    for line in LINE_ORDER[:7]:
        eff = T.foot_var(l3[line], l2[line]) * (1 if "revenue" in line and not line.startswith("Cost") else -1)
        if abs(eff) >= 0.5:
            steps.append((line, eff, "delta"))
    if basis == "GAAP":
        g2, g3 = (_fy27(cols[k], "GAAP", f.dept) for k in ("Forecast at Q2 close", "Forecast at Q3 close"))
        op = lambda d: d[d["PNL_LINE"].isin(LINE_ORDER[2:7]) & d["ADJ_TYPE"].notna()].groupby("ADJ_TYPE")["AMOUNT"].sum()
        a2, a3 = op(g2), op(g3)
        for t in ADJ_LABELS:
            eff = -T.foot_var(a3.get(t, 0.0), a2.get(t, 0.0))
            if abs(eff) >= 0.5:
                steps.append((ADJ_LABELS[t].replace("Stock-based compensation-related charges", "SBC-related charges"), eff, "delta"))
    steps.append(("Forecast at Q3 close", q3, "end"))
    T.card_title("FY2027 %s operating income: forecast-to-forecast change by driver" % blabel)
    T.show_chart(waterfall(steps, f.unit), 340)
    T.render_grid(pd.DataFrame([dict(Line=s[0], _lvl=0 if s[2] != "delta" else 1, _style="tot" if s[2] != "delta" else "", _fmt="money",
                                     Amount=s[1]) for s in steps]), "Line", ["Amount"], unit=f.unit, level_col="_lvl", style_col="_style", fmt_col="_fmt")
    T.note("Forecast at Q2 close = actuals Feb–Jul 2026 + Base budget for Aug–Jan, with product revenue and commissions at 99% of budget "
           "and SBC and amortization on budget. Forecast at Q3 close = actuals Feb–Oct 2026 + Base budget for Nov–Jan x each account's "
           "year-to-date actual/budget ratio, plus 1% holiday consumption uplift. Positive bars raise operating income.")


def page_agent():
    T.page_header("Ask the agent", "Assistant", "Cortex Agent · governed data and documents · read-only")
    if "chat" not in st.session_state:
        st.session_state.chat = []
    if not st.session_state.chat:
        T.note("Try: “What was the GAAP to non-GAAP operating income bridge in Q3 FY2027?” or "
               "“If customers optimize 15% of compute, what happens to FY2028 product revenue and non-GAAP operating margin?”")
    for m in st.session_state.chat:
        with st.chat_message(m["role"]):
            st.markdown(T.md_safe(m["content"]))
            if m.get("sql"):
                with st.expander("How this was calculated", expanded=False):
                    for s in m["sql"]:
                        st.code(s, language="sql")
    q = st.chat_input("Ask about the plan, actuals, the bridge, headcount or a scenario")
    if q:
        q = q[:2000]
        with st.chat_message("user"):
            st.markdown(T.md_safe(q))
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    hist = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat[-6:]]
                    a, sql_used = Q.ask_agent(q, hist)
                except Exception:
                    a, sql_used = "The agent could not answer that right now. Try rephrasing the question.", []
            st.markdown(T.md_safe(a))
            if sql_used:
                with st.expander("How this was calculated", expanded=False):
                    for s in sql_used:
                        st.code(s, language="sql")
        st.session_state.chat += [{"role": "user", "content": q}, {"role": "assistant", "content": a, "sql": sql_used}]
    if st.session_state.chat and st.button("Clear conversation"):
        st.session_state.chat = []
        st.rerun()


LIKELY_RANGE_HELP = ("Low to high value the ML forecast gives with 90% confidence: the actual should land inside it about 9 times out of 10. "
                     "Scaled to the working forecast. Shown for product revenue only.")


def _sp(f, title, icon, url):
    return st.Page(os.path.join("sys_pages", f), title=title, icon=icon, url_path=url)


def _op(f, title, icon):
    return st.Page(os.path.join("ops_pages", f), title=title, icon=icon)


nav = {
    "Reporting": [st.Page(page_dashboard, title="Executive dashboard", icon=":material/dashboard:", url_path="dashboard", default=True),
                  st.Page(page_pnl, title="Income statement", icon=":material/table_chart:", url_path="pnl"),
                  _sp("r_statements.py", "Statements explorer & drill", ":material/account_tree:", "statements"),
                  st.Page(page_gaap, title="GAAP vs non-GAAP", icon=":material/compare_arrows:", url_path="gaap"),
                  st.Page(page_bridge, title="Non-GAAP bridge", icon=":material/waterfall_chart:", url_path="bridge"),
                  st.Page(page_cash, title="Cash & balance sheet", icon=":material/account_balance:", url_path="cash"),
                  st.Page(page_revenue, title="Revenue", icon=":material/trending_up:", url_path="revenue")],
    "Finance": [st.Page(page_plan_compare, title="Budget cases & forecasts", icon=":material/stacked_line_chart:", url_path="plan_compare"),
                _sp("f_planning.py", "Line-item planning", ":material/edit_note:", "line_items"),
                st.Page(page_scenarios, title="Scenarios", icon=":material/tune:", url_path="scenarios"),
                st.Page(page_headcount, title="Headcount", icon=":material/groups:", url_path="headcount"),
                _sp("f_headcount.py", "Headcount detail", ":material/badge:", "headcount_detail"),
                st.Page(page_opex, title="Opex", icon=":material/receipt_long:", url_path="opex"),
                _sp("f_cloud.py", "Cloud spend", ":material/cloud:", "cloud"),
                _sp("f_assets.py", "Fixed assets", ":material/inventory_2:", "assets"),
                _sp("f_assumptions.py", "Assumptions", ":material/rule:", "assumptions"),
                st.Page(page_ml, title="ML forecast & anomalies", icon=":material/insights:", url_path="ml")],
    "Accounting": [_sp("a_journals.py", "Journal entries", ":material/menu_book:", "journals"),
                   _sp("a_revrec.py", "Revenue recognition", ":material/receipt:", "revrec"),
                   _sp("a_leases.py", "Leases & prepaids", ":material/apartment:", "leases"),
                   _sp("a_tax.py", "Tax", ":material/percent:", "tax"),
                   _sp("a_treasury.py", "Treasury", ":material/savings:", "treasury"),
                   _sp("a_consolidation.py", "Consolidation", ":material/account_tree:", "consolidation")],
    "Admin": [_sp("m_master.py", "Master data", ":material/schema:", "master_data"),
              _sp("m_versions.py", "Versions", ":material/lock:", "versions"),
              _sp("m_security.py", "Roles, users & SOX", ":material/admin_panel_settings:", "security"),
              _sp("m_inbox.py", "Comments & mentions", ":material/forum:", "mentions")],
    "Assistant": [st.Page(page_agent, title="Ask the agent", icon=":material/chat:", url_path="agent")],
}
_here = os.path.dirname(os.path.abspath(__file__))
ops = sorted(glob.glob(os.path.join(_here, "ops_pages", "*.py")))
if ops:
    _ops_icons = {"1_Close_and_controls.py": ":material/task_alt:", "2_Reconciliations.py": ":material/balance:",
                  "3_Payables_and_P2P.py": ":material/request_quote:", "4_Collections_and_revenue.py": ":material/payments:"}
    nav["Accounting"] = [st.Page(os.path.relpath(p, _here), icon=_ops_icons.get(os.path.basename(p), ":material/description:"))
                         for p in ops if not os.path.basename(p).startswith("_")] + nav["Accounting"]
_pg = st.navigation(nav, expanded=True)
T.page_nav(nav)
T.top_filters(extra_versions=["Scenario"], page=getattr(_pg, "url_path", None) or st.session_state.get("_page", ""))
_pg.run()
