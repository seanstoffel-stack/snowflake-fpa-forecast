"""Shared look and feel for the FP&A Copilot app (Streamlit in Snowflake, streamlit 1.50).

Every page imports this module:
    import theme as T
    T.page_header("Close calendar", "Operations")
    f = T.get_filters()                      # global filters (the top filter bar, set once in fpa_app.py)
    df = T.run_query("SELECT ... WHERE fiscal_year = ?", [f.fiscal_year])
    T.render_grid(df, label_col="line", value_cols=[...], unit=f.unit)

Rules kept here so every page follows them:
  * SQL text is never shown in the UI. run_query() returns an empty frame on error (no tracebacks).
  * All dynamic text placed in HTML goes through html.escape().
  * Numbers: thousands separators, negatives in parentheses, right-aligned.
"""
from __future__ import annotations

import datetime as _dt
import html
import math
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

import altair as alt
import pandas as pd
import streamlit as st

APP_TITLE = "Snowflake Jr. Finance & Accounting Suite"
APP_TITLE_SHORT = "Snowflake Jr. F&A Suite"   # phone header and browser tab
APP_TAGLINE = "Planning, close, reconciliations, AP/AR and reporting on Snowflake."
COMPANY = "Snowflake Jr. (Demo)"

# ---------------------------------------------------------------- colors (navy / blue on white and light grey)
NAVY = "#0B2545"
BLUE = "#1F6FB2"
SKY = "#29B5E8"
TEAL = "#2A9D8F"
AMBER = "#E9A23B"
RED = "#C0392B"
GREEN = "#2E8B57"
GREY = "#8A94A6"
LIGHT = "#F4F6F9"
BORDER = "#DDE3EA"
TEXT = "#1D2733"
# Snowflake brand-style categorical palette (Mid Blue, Snowflake Blue, Star Blue, Valencia Orange, Purple Moon, First Light, Windy City)
PALETTE = ["#11567F", "#29B5E8", "#71D3DC", "#FF9F36", "#7D44CF", "#D45B90", "#8A999E"]
FAV = "#2E9E5B"      # favorable (waterfall)
UNFAV = "#D64545"    # unfavorable (waterfall)
AXIS_TEXT = "#3B4757"
GRID = "#E6EAF0"
VERSION_COLORS = {"Actual": NAVY, "Budget FY2027": AMBER, "Working Forecast": SKY, "Scenario": "#7D44CF"}
VERSION_DASH = {"Actual": [1, 0], "Budget FY2027": [7, 4], "Working Forecast": [2, 3], "Scenario": [1, 0]}

# ---------------------------------------------------------------- versions, fiscal calendar, departments
VERSIONS = {                       # label -> version code in PLAN.FCT_PNL / CORE.V_GL_PNL
    "Actual": "ACTUAL",
    "Budget FY2027": "BUDGET_FY2027",
    "Budget FY2027 · Low": "BUDGET_FY2027_LOW",
    "Budget FY2027 · High": "BUDGET_FY2027_HIGH",
    "Forecast at Q2 close FY2027": "FCST_Q2_FY2027",
    "Forecast at Q3 close FY2027": "FCST_Q3_FY2027",
    "Working Forecast": "FORECAST_BASE",
}
# Versions stored at GL-account grain in CORE.V_GL_PNL (accounts and departments available)
GL_VERSIONS = ("ACTUAL", "BUDGET_FY2027", "BUDGET_FY2027_LOW", "BUDGET_FY2027_HIGH", "FCST_Q2_FY2027", "FCST_Q3_FY2027")
BUDGET_CASES = {"Low": "BUDGET_FY2027_LOW", "Base": "BUDGET_FY2027", "High": "BUDGET_FY2027_HIGH"}
FY2027_ONLY = tuple(k for k, v in VERSIONS.items() if v in GL_VERSIONS and v != "ACTUAL")
DEPARTMENTS = {
    "All departments": None,
    "Sales": "SALES", "Marketing": "MARKETING", "Research & Development": "RND",
    "General & Administrative": "GA", "Customer Support & SRE": "SUPPORT", "Professional Services": "PROSERV",
}
DEPT_NAMES = {v: k for k, v in DEPARTMENTS.items() if v}
DEPT_NAMES["CORP"] = "Corporate"
UNITS = {"$K": 1_000.0}          # $K is the only display unit app-wide (no $ / $M)
BASES = {"GAAP": "GAAP", "Non-GAAP": "NON_GAAP", "Side by side": "BOTH"}
GRAINS = ("Month", "Quarter", "Year")
FISCAL_YEARS = (2024, 2025, 2026, 2027, 2028, 2029, 2030)


def fiscal_year(d) -> int:
    """Fiscal year ends Jan 31: Feb 2026 - Jan 2027 is FY2027."""
    d = pd.Timestamp(d)
    return d.year + 1 if d.month >= 2 else d.year


def fiscal_quarter(d) -> int:
    d = pd.Timestamp(d)
    return ((d.month - 2) % 12) // 3 + 1


def period_label(d, grain: str = "Month") -> str:
    d = pd.Timestamp(d)
    fy = fiscal_year(d)
    if grain == "Year":
        return "FY%d" % fy
    if grain == "Quarter":
        return "FY%s Q%d" % (str(fy)[2:], fiscal_quarter(d))
    return d.strftime("%Y-%m-%d")


def add_period_columns(df: pd.DataFrame, date_col: str = "PERIOD") -> pd.DataFrame:
    """Adds FY, FQ, and sortable labels for the three time grains."""
    out = df.copy()
    p = pd.to_datetime(out[date_col])
    out[date_col] = p
    out["FY"] = p.map(fiscal_year)
    out["FQ"] = p.map(fiscal_quarter)
    out["LBL_MONTH"] = p.dt.strftime("%Y-%m-%d")
    out["LBL_QUARTER"] = "FY" + out["FY"].astype(str).str[2:] + " Q" + out["FQ"].astype(str)
    out["LBL_YEAR"] = "FY" + out["FY"].astype(str)
    return out


# ---------------------------------------------------------------- number formatting
def fmt_num(x, unit: str = "$K", decimals: Optional[int] = None, prefix: bool = True) -> str:
    """Dollars -> '$1,235K' (always thousands; the unit argument is kept only so old call sites keep working);
    negatives in parentheses; blanks for NaN."""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    try:
        v = float(x) / 1000.0
    except (TypeError, ValueError):
        return html.escape(str(x))
    if decimals is None:
        decimals = 0
    s = f"{abs(v):,.{decimals}f}"
    if s.strip("0.,") == "":
        return "–"
    s = ("$" if prefix else "") + s + "K"
    return f"({s})" if v < 0 else s


ACTUAL_ABOVE_PLAN, ACTUAL_BELOW_PLAN = "ACTUAL_ABOVE_PLAN", "ACTUAL_BELOW_PLAN"


def fav_sign(favorable_when) -> int:
    """+1 when higher actuals help income (REVENUE, OTHER_INCOME ...), -1 when lower actuals help (expenses). The attribute comes from
    ADM.ACCOUNT_TYPES via ADM.V_ACCOUNT_ATTR; this is the only place the app turns it into a sign."""
    return 1 if favorable_when == ACTUAL_ABOVE_PLAN else -1


def variance_direction(favorable_when, actual, plan) -> str:
    """Python twin of FPA_LAB.PLAN.UDF_VARIANCE_DIRECTION (same rule, same labels)."""
    if round(float(actual) - float(plan), 2) == 0:
        return "ON PLAN"
    return "FAVORABLE" if (favorable_when == ACTUAL_ABOVE_PLAN) == (float(actual) > float(plan)) else "UNFAVORABLE"


def round_half_away(x, decimals: int = 0) -> float:
    """Round like Snowflake ROUND (half away from zero); pandas / Python round() would go half to even."""
    v = float(x)
    k = 10 ** decimals
    return math.copysign(math.floor(abs(v) * k + 0.5 + 1e-9) / k, v) if v else 0.0


def foot_var(actual, comparator, decimals: int = 0, scale: float = 1000.0) -> float:
    """THE FOOTING RULE for every variance shown on a page: rounded actual minus rounded comparator, in the same unit the page
    displays ($K to `decimals` places), so the numbers on the page always add up. Returns dollars (multiples of the display step) so
    fmt_num / render_grid show it unchanged. The exact difference stays available in the raw columns. scale=1 is for head counts.
    Python twin of the *_display variance columns of the semantic view (ROUND(ROUND(a/1000,1) - ROUND(c/1000,1),1))."""
    a, c = round_half_away(float(actual) / scale, decimals), round_half_away(float(comparator) / scale, decimals)
    return round(a - c, decimals) * scale


def to_k(df: pd.DataFrame, cols: Sequence[str]) -> pd.DataFrame:
    """Copy of df with the named dollar columns divided by 1,000 (the table shows $K; label the column with money_column)."""
    out = df.copy()
    for c in cols:
        if c in out:
            out[c] = pd.to_numeric(out[c], errors="coerce") / 1000.0
    return out


def fmt_count(x, decimals: int = 0) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    v = float(x)
    s = f"{abs(v):,.{decimals}f}"
    return f"({s})" if v < 0 else s


def fmt_pct(x, decimals: int = 1) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    v = float(x) * 100
    s = f"{abs(v):,.{decimals}f}%"
    return f"({s})" if v < 0 else s


def md_safe(text) -> str:
    """Escape text for st.markdown: dollar signs would otherwise render as LaTeX."""
    return str(text).replace("\\", "\\\\").replace("$", "\\$")


# ---------------------------------------------------------------- CSS
_CSS = """
<style>
html, body, [class*="css"], .stApp { font-family: "Inter", "Segoe UI", -apple-system, Helvetica, Arial, sans-serif; color: %(TEXT)s; }
.stApp { background: #FFFFFF; }
/* ---- force one light theme even when the host (Snowsight) or browser is in dark mode ---- */
:root, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stMainBlockContainer"] { color-scheme: light; }
[data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stBottom"], [data-testid="stBottomBlockContainer"] { background: #FFFFFF !important; color: %(TEXT)s; }
.stApp, .stApp p, .stApp li, .stApp label, [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p, [data-testid="stCaptionContainer"] { color: %(TEXT)s; }
[data-testid="stWidgetLabel"] p, label p { font-size: .8rem; font-weight: 600; color: %(AXIS)s !important; }
[data-testid="stSidebarContent"] { background: #F6F8FB !important; }
section[data-testid="stSidebar"] * { color: %(TEXT)s; }
/* sidebar navigation: readable labels, obvious active page */
[data-testid="stSidebarNav"] a, [data-testid="stSidebarNavLink"] { color: %(TEXT)s !important; border-radius: 6px; margin: 1px 0; border-left: 3px solid transparent; }
[data-testid="stSidebarNav"] a span, [data-testid="stSidebarNavLink"] span, [data-testid="stSidebarNavLink"] p { color: %(TEXT)s !important; font-weight: 500; opacity: 1 !important; }
[data-testid="stSidebarNavLink"]:hover { background: #E8F1F8 !important; }
[data-testid="stSidebarNavLink"][aria-current="page"], [data-testid="stSidebarNav"] a[aria-current="page"] { background: #DCEEFA !important; border-left: 3px solid %(SKY)s; }
[data-testid="stSidebarNavLink"][aria-current="page"] span, [data-testid="stSidebarNav"] a[aria-current="page"] span { color: %(NAVY)s !important; font-weight: 700; }
[data-testid="stSidebarNavLink"] svg, [data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"] { color: %(BLUE)s !important; }
/* inputs, selects, segmented controls and pills on a light surface */
div[data-baseweb="select"] > div, div[data-baseweb="input"] > div, div[data-baseweb="base-input"], textarea, input { background: #FFFFFF !important; border-color: #C9D2DD !important; color: %(TEXT)s !important; }
div[data-baseweb="select"] *, div[data-baseweb="input"] *, div[data-baseweb="select"] svg { color: %(TEXT)s !important; fill: %(TEXT)s !important; }
div[data-baseweb="popover"], div[data-baseweb="popover"] ul, div[data-baseweb="menu"], ul[role="listbox"] { background: #FFFFFF !important; }
div[data-baseweb="popover"] li, ul[role="listbox"] li, div[data-baseweb="popover"] li * { background: #FFFFFF; color: %(TEXT)s !important; }
div[data-baseweb="popover"] li:hover, ul[role="listbox"] li[aria-selected="true"] { background: #E8F1F8 !important; }
[data-testid="stBaseButton-segmented_control"], [data-testid="stBaseButton-pills"], button[kind="segmented_control"], button[kind="pills"],
[data-testid="stBaseButton-secondary"] { background: #FFFFFF !important; color: %(TEXT)s !important; border: 1px solid #C9D2DD !important; }
[data-testid="stBaseButton-segmented_controlActive"], [data-testid="stBaseButton-pillsActive"], button[kind="segmented_controlActive"], button[kind="pillsActive"] { background: #DCEEFA !important; color: %(NAVY)s !important; border: 1px solid %(SKY)s !important; font-weight: 700; }
[data-testid="stBaseButton-segmented_control"] p, [data-testid="stBaseButton-pills"] p, [data-testid="stBaseButton-secondary"] p { color: %(TEXT)s !important; }
[data-testid="stBaseButton-segmented_controlActive"] p, [data-testid="stBaseButton-pillsActive"] p { color: %(NAVY)s !important; }
[data-testid="stBaseButton-primary"] p { color: #FFFFFF !important; }
[data-testid="stSlider"] [data-testid="stTickBarMin"], [data-testid="stSlider"] [data-testid="stTickBarMax"] { color: %(AXIS)s !important; }
[data-testid="stToggle"] p, [data-testid="stCheckbox"] p { color: %(TEXT)s !important; font-weight: 500; font-size: .85rem; }
[data-testid="stChatMessage"] { background: #F6F8FB !important; color: %(TEXT)s; border: 1px solid %(BORDER)s; border-radius: 8px; }
[data-testid="stChatInput"], [data-testid="stChatInput"] > div, [data-testid="stChatInput"] div[data-baseweb], [data-testid="stChatInput"] textarea { background: #FFFFFF !important; color: %(TEXT)s !important; border-color: #C9D2DD !important; }
[data-testid="stChatInput"] > div { border: 1px solid #C9D2DD !important; border-radius: 22px; }
[data-testid="stChatInput"] textarea::placeholder, textarea::placeholder, input::placeholder { color: #6B7788 !important; opacity: 1 !important; }
[data-testid="stChatInput"] button { background: transparent !important; } [data-testid="stChatInput"] button svg { fill: %(BLUE)s !important; color: %(BLUE)s !important; }
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary * { color: %(TEXT)s !important; }
[data-testid="stExpander"] details { background: #FFFFFF; }
code, pre { background: #F1F4F8 !important; color: %(TEXT)s !important; }
[data-testid="stDataFrame"] { border: 1px solid %(BORDER)s; border-radius: 6px; }
[data-testid="stHeader"] { background: %(NAVY)s; height: 3rem; }
/* The sidebar starts below the 3rem app bar; paint that strip navy too, so the top-left corner is not a blank white box with the menu open. */
[data-testid="stApp"], [data-testid="stAppViewContainer"] { background-image: linear-gradient(%(NAVY)s, %(NAVY)s) !important; background-size: 100%% 3rem !important; background-repeat: no-repeat !important; }
[data-testid="stToolbar"] { right: 1rem; }
[data-testid="stToolbar"] * { color: #FFFFFF !important; }
.block-container { padding-top: 3.6rem !important; padding-bottom: 2rem; max-width: 1500px; }
section[data-testid="stSidebar"] { background: %(LIGHT)s; border-right: 1px solid %(BORDER)s; top: 3rem !important; }
span[data-baseweb="tag"] { background-color: %(BLUE)s !important; }
div[data-baseweb="slider"] div[role="slider"] { background-color: %(BLUE)s !important; border-color: %(BLUE)s !important; }
div[data-testid="stSliderThumbValue"] { color: %(BLUE)s !important; }
button[kind="segmented_controlActive"], button[kind="pillsActive"] { background: #E6F0FA !important; color: %(NAVY)s !important; border-color: %(BLUE)s !important; }
button[kind="primary"], button[kind="primaryFormSubmit"] { background: %(BLUE)s !important; border-color: %(BLUE)s !important; }
label[data-baseweb="checkbox"] div[role="checkbox"] { }

section[data-testid="stSidebar"] .stMarkdown p { font-size: 0.82rem; }
[data-testid="stSidebarNav"] a span, [data-testid="stSidebarNavLink"] span { font-size: 0.9rem; }
[data-testid="stSidebarNavSeparator"] { margin: 0.3rem 0; }
[data-testid="stSidebarNavLink"] span, [data-testid="stSidebarNavLink"] p { white-space: normal !important; overflow: visible !important; text-overflow: clip !important; line-height: 1.25; }
/* in-page menu: the same gap between every link, including where the columns stack on a phone */
.st-key-sj_menu [data-testid="stHorizontalBlock"] { row-gap: 0.75rem !important; gap: 0.75rem 1rem !important; }
.st-key-sj_menu [data-testid="stColumn"] > div { gap: 0.75rem !important; }
.st-key-sj_menu [data-testid="stPageLink"] { min-height: 2.25rem; }
[data-testid="stNavSectionHeader"] { color: %(NAVY)s; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; font-size: 0.72rem; }
h1, h2, h3 { color: %(NAVY)s; font-weight: 650; letter-spacing: -0.01em; }
h3 { font-size: 1.05rem; margin-top: .6rem; }
.sj-appbar { position: fixed; top: 0; left: 0; right: 0; height: 3rem; z-index: 1000100; display: flex; align-items: center;
  padding: 0 1.2rem 0 3.4rem; background: transparent; color: #FFFFFF; font-size: 0.95rem; pointer-events: none; white-space: nowrap; overflow: hidden; }
.sj-appbar b { font-weight: 700; letter-spacing: .02em; }
.sj-appbar .sj-name-short { display: none; }
/* Desktop with the page menu open: the menu starts below the app bar, so the product name can start at the left edge. */
@media (min-width: 641px) {
  body:has([data-testid="stSidebar"][aria-expanded="true"]) .sj-appbar { padding-left: 1.9rem; }
}
.sj-appbar .sj-dot { color: %(SKY)s; margin: 0 .55rem; }
.sj-appbar .sj-tag { margin-left: .8rem; font-size: .72rem; background: rgba(255,255,255,.14); padding: 2px 8px; border-radius: 10px; }
.sj-title { display: flex; align-items: baseline; gap: .8rem; border-bottom: 1px solid %(BORDER)s; padding-bottom: .4rem; margin-bottom: .8rem; }
.sj-title h1 { font-size: 1.45rem; margin: 0; padding: 0; color: %(NAVY)s; }
.sj-title .sj-crumb { color: %(AXIS)s; font-size: .8rem; text-transform: uppercase; letter-spacing: .05em; }
.sj-title .sj-ctx { margin-left: auto; color: %(AXIS)s; font-size: .8rem; }
.sj-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(138px, 1fr)); gap: .7rem; margin: .2rem 0 1rem 0; }
.sj-tile { background: #FFFFFF; border: 1px solid %(BORDER)s; border-top: 3px solid %(SKY)s; border-radius: 6px; padding: .65rem .8rem; box-shadow: 0 1px 2px rgba(11,37,69,.06); }
.sj-tile .l { font-size: .72rem; color: %(AXIS)s; text-transform: uppercase; letter-spacing: .04em; }
.sj-tile .v { font-size: 1.35rem; font-weight: 650; color: %(NAVY)s; margin-top: .15rem; font-variant-numeric: tabular-nums; }
.sj-tile .d { font-size: .75rem; margin-top: .1rem; color: %(GREY)s; }
.sj-tile .d.up { color: %(GREEN)s; } .sj-tile .d.down { color: %(RED)s; }
.sj-card { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 6px; padding: .6rem .8rem .3rem .8rem; margin-bottom: .8rem; }
.sj-card-title { font-weight: 650; color: %(NAVY)s; font-size: .95rem; margin: .4rem 0 .2rem 0; }
.sj-note { color: %(AXIS)s; font-size: .78rem; }
.sj-empty { border: 1px dashed %(BORDER)s; border-radius: 6px; padding: 1.2rem; color: %(GREY)s; text-align: center; background: %(LIGHT)s; }
.sj-grid-wrap { overflow: auto; border: 1px solid %(BORDER)s; border-radius: 6px; margin-bottom: .8rem; }
table.sj-grid { border-collapse: collapse; width: 100%%; font-size: .82rem; font-variant-numeric: tabular-nums; }
table.sj-grid th { position: sticky; top: 0; background: %(NAVY)s; color: #FFFFFF; font-weight: 600; text-align: right;
  padding: .45rem .6rem; white-space: nowrap; border-right: 1px solid rgba(255,255,255,.12); }
table.sj-grid th:first-child { text-align: left; min-width: 260px; }
table.sj-grid td { padding: .32rem .6rem; text-align: right; white-space: nowrap; border-bottom: 1px solid #EEF1F5; }
table.sj-grid td:first-child { text-align: left; }
table.sj-grid td.lvl-0 { padding-left: 0.6rem; }
table.sj-grid td.lvl-1 { padding-left: 1.7rem; }
table.sj-grid td.lvl-2 { padding-left: 2.8rem; }
table.sj-grid td.lvl-3 { padding-left: 3.9rem; }
table.sj-grid td.lvl-4 { padding-left: 5rem; }
table.sj-grid td.lvl-5 { padding-left: 6.1rem; }
table.sj-grid td.lvl-6 { padding-left: 7.2rem; }
table.sj-grid td:first-child, table.sj-grid th:first-child { position: sticky; left: 0; z-index: 1; }
table.sj-grid td:first-child { background: #FFFFFF; }
table.sj-grid th:first-child { z-index: 3; }
table.sj-grid.wrap td:first-child { position: static; }
table.sj-grid.scroll th, table.sj-grid.scroll td { text-align: left; white-space: nowrap; vertical-align: top; }
table.sj-grid.scroll td.num, table.sj-grid.scroll th.num { text-align: right; }
table.sj-grid.scroll td.long, table.sj-grid.scroll th.long { white-space: normal; min-width: 220px; max-width: 380px; }
table.sj-grid.scroll td:first-child { position: static; }
table.sj-grid.scroll th:first-child { left: auto; min-width: 0; z-index: 2; }
table.sj-grid tr:nth-child(even) td { background: #FAFBFC; }
table.sj-grid tr.sub td { font-weight: 700; background: #EEF3F9 !important; border-top: 1px solid #C9D6E5; }
table.sj-grid tr.tot td { font-weight: 700; background: #DCE8F5 !important; border-top: 2px solid %(NAVY)s; }
table.sj-grid tr.hdr td { font-weight: 700; color: %(NAVY)s; background: #FFFFFF !important; padding-top: .55rem; }
table.sj-grid tr.pct td { color: %(AXIS)s; font-style: italic; }
table.sj-grid.wrap th, table.sj-grid.wrap td { white-space: normal; text-align: left; }
table.sj-grid.wrap th:first-child { min-width: 0; }
table.sj-grid td.neg { color: %(RED)s; }
table.sj-grid td.col-tot, table.sj-grid th.col-tot { border-left: 2px solid %(BORDER)s; font-weight: 650; }
.stTabs [data-baseweb="tab-list"] { gap: 0; border-bottom: 1px solid %(BORDER)s; }
.stTabs [data-baseweb="tab"] { padding: .4rem 1rem; font-size: .88rem; }
.stTabs [aria-selected="true"] { color: %(BLUE)s !important; }
div[data-testid="stMetric"] { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 6px; padding: .5rem .7rem; }
.stButton button, .stDownloadButton button { border-radius: 4px; }
div[data-testid="stExpander"] details { border-color: %(BORDER)s; }
/* Page menu toggle: never covered or hidden. The app bar leaves room for it (3.4rem left padding) and the toggle is white on the navy header. */
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] { display: flex !important; visibility: visible !important; opacity: 1 !important; }
[data-testid="stExpandSidebarButton"] *, [data-testid="stSidebarCollapsedControl"] * { color: #FFFFFF !important; fill: #FFFFFF !important; }
[data-testid="stSidebarCollapseButton"] { visibility: visible !important; }
@media (max-width: 640px) {
  .block-container { padding-left: .8rem !important; padding-right: .8rem !important; padding-top: 4.1rem !important; }
  .sj-appbar { font-size: .85rem; padding-right: .6rem; height: 3.75rem; }
  .sj-appbar .sj-dot, .sj-appbar .sj-sub, .sj-appbar .sj-tag, .sj-appbar .sj-name-full { display: none; }
  .sj-appbar .sj-name-short { display: inline; }
  .sj-title { flex-wrap: wrap; gap: .1rem .6rem; }
  .sj-title h1 { font-size: 1.2rem; }
  .sj-title .sj-ctx { margin-left: 0; flex-basis: 100%%; }
  .sj-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .5rem; }
  .sj-tile { padding: .5rem .6rem; }
  .sj-tile .v { font-size: 1.1rem; }
  table.sj-grid { font-size: .75rem; }
  table.sj-grid td, table.sj-grid th { padding-left: .4rem; padding-right: .4rem; }
  table.sj-grid td:first-child, table.sj-grid th:first-child { position: sticky; left: 0; background: #FFFFFF; z-index: 1; }
  table.sj-grid th:first-child { background: %(NAVY)s; z-index: 2; }
  /* Tighter steps than desktop, still three clear levels, so a long account name can wrap inside the line column. */
  table.sj-grid td.lvl-0 { padding-left: 0.4rem; }
  table.sj-grid td.lvl-1 { padding-left: 1.15rem; }
  table.sj-grid td.lvl-2 { padding-left: 1.9rem; }
  table.sj-grid td.lvl-3 { padding-left: 2.65rem; }
  table.sj-grid td.lvl-4 { padding-left: 3.4rem; }
  table.sj-grid td.lvl-5 { padding-left: 4.15rem; }
  table.sj-grid td.lvl-6 { padding-left: 4.9rem; }
  table.sj-grid:not(.scroll) td:first-child { font-size: .78rem; }
  table.sj-grid:not(.scroll) td { padding-top: .42rem; padding-bottom: .42rem; vertical-align: middle; }
  /* Line names wrap on spaces. Hyphens and slashes are also break points (a <wbr> in the label). Words are never
     clipped, ellipsized, or split in the middle. overflow-wrap stays normal so a long word cannot break mid-word. */
  table.sj-grid:not(.scroll):not(.wrap) td.sj-label,
  table.sj-grid:not(.scroll):not(.wrap) th:first-child {
    white-space: normal; overflow-wrap: normal; word-break: normal; hyphens: none; line-height: 1.25;
  }
  table.sj-grid:not(.scroll):not(.wrap) td.sj-label span {
    display: block; white-space: normal; overflow-wrap: normal; word-break: normal; hyphens: none;
  }
  /* Many period columns: a fixed line width. max-width on a cell is ignored under automatic table layout
     (notably Safari), which lets the longest account name consume the phone. Fixed layout honors the column width. */
  table.sj-grid.sj-wide:not(.scroll):not(.wrap) {
    --sj-label: 128px;
    table-layout: fixed;
    width: calc(var(--sj-label) + var(--sj-sum, 0) * 1px);
  }
  table.sj-grid.sj-wide:not(.scroll):not(.wrap) col.sj-col-label { width: var(--sj-label); }
  table.sj-grid.sj-wide:not(.scroll):not(.wrap) col.sj-col-val { width: calc(var(--w, 76) * 1px); }
  table.sj-grid.sj-wide:not(.scroll):not(.wrap) th:first-child,
  table.sj-grid.sj-wide:not(.scroll):not(.wrap) td.sj-label {
    width: var(--sj-label); min-width: 0; max-width: var(--sj-label);
  }
  table.sj-grid.sj-wide:not(.scroll):not(.wrap) th:not(:first-child) { white-space: nowrap; }
  /* A handful of amount columns: fill the screen, keep the line column from crowding the amounts out, and let headers wrap. */
  table.sj-grid:not(.sj-wide):not(.scroll):not(.wrap) { table-layout: fixed; width: 100%%; }
  table.sj-grid:not(.sj-wide):not(.scroll):not(.wrap) col.sj-col-label { width: 128px; }
  table.sj-grid:not(.sj-wide):not(.scroll):not(.wrap) th:first-child,
  table.sj-grid:not(.sj-wide):not(.scroll):not(.wrap) td.sj-label {
    width: 128px; min-width: 0; max-width: 128px;
  }
  table.sj-grid:not(.sj-wide):not(.scroll):not(.wrap) th:not(:first-child) {
    white-space: normal; overflow-wrap: normal; word-break: normal; hyphens: none; line-height: 1.15;
  }
  /* Side-by-side columns shrink to a sliver on a phone and clip chart labels. Stack them so each chart uses the full width. */
  div[data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: .6rem !important; }
  div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
    flex: 1 1 100%% !important; width: 100%% !important; min-width: 100%% !important;
  }
  .stTabs [data-baseweb="tab"] { padding: .35rem .6rem; font-size: .8rem; }
  div[data-testid="stMetric"] { padding: .4rem .5rem; }
}
</style>
""" % dict(NAVY=NAVY, BLUE=BLUE, SKY=SKY, LIGHT=LIGHT, BORDER=BORDER, TEXT=TEXT, GREY=GREY, GREEN=GREEN, RED=RED, AXIS=AXIS_TEXT)


def is_phone() -> bool:
    """True when the browser user agent looks like a phone. Safe fallback: False (desktop layout) if headers are unavailable."""
    try:
        ua = (st.context.headers.get("User-Agent") or "").lower()
    except Exception:
        return False
    return any(k in ua for k in ("iphone", "android", "mobile", "ipod"))


_ACRONYMS = {"id", "je", "gl", "ap", "ar", "po", "sox", "fy", "sku", "rou", "sbc", "rpo", "nrr", "grr", "itgc", "vp", "sso", "mfa", "kpi",
             "arr", "url", "api", "hr", "it", "ai", "gpu", "npv", "ibr", "cta", "fx", "us", "ebitda", "dso", "dpo", "ytd", "qtd", "mtd",
             "sla", "csv", "pdf", "ein", "vat", "gst", "irr", "pk", "fk", "aws", "gcp", "ml", "sql", "uuid", "eur", "gbp", "jpy", "usd"}
_WHOLE = {"DEPT_ID": "Department", "DEPT": "Department", "ACCOUNT_ID": "Account", "ENTITY_ID": "Entity", "AMOUNT_USD": "Amount ($)",
          "DEPT_NAME": "Department", "ACCOUNT_NAME": "Account name", "CC": "Cost center", "QTY": "Quantity", "PCT": "%"}
_WORDS = {"dept": "department", "acct": "account", "amt": "amount", "qty": "quantity", "pct": "%", "num": "number", "desc": "description",
          "cc": "cost center", "fte": "FTE", "hc": "headcount", "yr": "year", "mo": "month", "avg": "average", "addl": "additional"}


def nice_col(c) -> str:
    """Column header for people: AMOUNT_USD -> 'Amount ($)', JE_ID -> 'JE ID', post_date -> 'Post date'. Leaves headers that are
    already written for people (spaces, mixed case) unchanged; keeps a trailing unit such as ' ($K)'."""
    c = str(c)
    base, unit = (c.split(" (", 1)[0], " (" + c.split(" (", 1)[1]) if " (" in c else (c, "")
    if not base.replace("_", "").isalnum() or not ("_" in base or base.isupper()):
        return c
    if base.upper() in _WHOLE:
        out = _WHOLE[base.upper()]
        return out.replace(" ($)", "") + unit if unit and out.endswith("($)") else out + unit
    toks = [t for t in base.lower().split("_") if t]
    if unit and toks and toks[-1] == "usd":
        toks = toks[:-1]
    words = [(_WORDS.get(t, t).upper() if t in _ACRONYMS else _WORDS.get(t, t)) for t in toks]
    if words and words[-1] == "USD":
        words[-1] = "($)"
    out = " ".join(words)
    return (out[:1].upper() + out[1:]) + unit


def nice_cols(df: pd.DataFrame) -> pd.DataFrame:
    return df.rename(columns={c: nice_col(c) for c in df.columns})


_st_dataframe = st.dataframe


def _dept_names(df: pd.DataFrame) -> pd.DataFrame:
    """Department codes (RND, GA ...) shown as names in tables."""
    cols = [c for c in df.columns if str(c).upper() in ("DEPT_ID", "DEPT")]
    if not cols:
        return df
    df = df.copy()
    for c in cols:
        df[c] = df[c].map(lambda v: DEPT_NAMES.get(v, v) if isinstance(v, str) else v)
    return df


def _dataframe_people_headers(data=None, *a, **k):
    """Every st.dataframe shows people-readable headers (see nice_col). Column_config keys are renamed to match."""
    if isinstance(data, pd.DataFrame):
        data = _dept_names(data)
        ren = {c: nice_col(c) for c in data.columns if nice_col(c) != str(c)}
        if ren:
            data = data.rename(columns=ren)
            if isinstance(k.get("column_config"), dict):
                k["column_config"] = {ren.get(c, c): v for c, v in k["column_config"].items()}
            if k.get("column_order"):
                k["column_order"] = [ren.get(c, c) for c in k["column_order"]]
    _pin_first_column(data, k)
    return _st_dataframe(data, *a, **k)


def _pin_first_column(data, k: dict) -> None:
    """Freeze the label column of wide tables: when the first shown column is text and the table has 5+ columns,
    pin it so it stays in place while the numbers scroll sideways (like a frozen column in a spreadsheet)."""
    try:
        frame = data.data if hasattr(data, "data") and isinstance(getattr(data, "data"), pd.DataFrame) else data
        if not isinstance(frame, pd.DataFrame) or not k.get("hide_index", False):
            return
        cols = [c for c in (k.get("column_order") or list(frame.columns)) if c in frame.columns]
        if len(cols) < 5 or pd.api.types.is_numeric_dtype(frame[cols[0]]):
            return
        cfg = dict(k.get("column_config") or {})
        cur = cfg.get(cols[0])
        if cur is None:
            cfg[cols[0]] = st.column_config.Column(pinned=True)
        elif isinstance(cur, str):
            cfg[cols[0]] = st.column_config.Column(cur, pinned=True)
        elif isinstance(cur, dict) and "pinned" not in cur:
            cfg[cols[0]] = dict(cur, pinned=True)
        k["column_config"] = cfg
    except Exception:
        pass


if getattr(st.dataframe, "__name__", "") != "_dataframe_people_headers":
    st.dataframe = _dataframe_people_headers


def scroll_table(df: pd.DataFrame, height: int = 420, **_ignored) -> None:
    """wide tables render as an HTML table inside a container that scrolls sideways and up/down (scrollbars stay on screen),
    long text wraps, numbers are right-aligned and True/False show as check marks. Replaces st.dataframe on the wide admin and ops tables."""
    if df is None or df.empty:
        empty_state()
        return
    def cell(v):
        if v is None or (not isinstance(v, (str, bool)) and pd.isna(v)):
            return "–"
        if isinstance(v, bool) or type(v).__name__ == "bool_":
            return "✓" if v else "✗"
        if isinstance(v, (int, float)) or type(v).__name__.startswith(("int", "float")):
            f = float(v)
            if f == int(f):
                return "{:,.0f}".format(f)
            return "{:,.1f}".format(f) if abs(f) >= 100 else "{:,.3f}".format(f).rstrip("0").rstrip(".")
        if hasattr(v, "isoformat"):
            return v.isoformat()[:19].replace("T", " ").replace(" 00:00:00", "")
        return str(v)
    df = _dept_names(df)
    cols = list(df.columns)
    num = {c: pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c]) for c in cols}
    cells = [[cell(v) for v in r] for r in df.itertuples(index=False, name=None)]
    cls = {c: "num" if num[c] else ("long" if max((len(r[i]) for r in cells), default=0) > 44 else "") for i, c in enumerate(cols)}
    head = "".join('<th class="%s">%s</th>' % (cls[c], html.escape(nice_col(c))) for c in cols)
    body = "".join("<tr>%s</tr>" % "".join('<td class="%s">%s</td>' % (cls[c], html.escape(v)) for c, v in zip(cols, r)) for r in cells)
    st.markdown('<div class="sj-grid-wrap" style="max-height:%dpx"><table class="sj-grid scroll"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
                % (height, head, body), unsafe_allow_html=True)



def wrapped_table(df: pd.DataFrame) -> None:
    """Small text table whose cells wrap, for phone widths (st.dataframe would scroll sideways)."""
    head = "".join("<th>%s</th>" % html.escape(str(c)) for c in df.columns)
    rows = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % html.escape(str(v)) for v in r) for r in df.itertuples(index=False))
    st.markdown('<div class="sj-grid-wrap"><table class="sj-grid wrap"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (head, rows),
                unsafe_allow_html=True)


def page_nav(nav: dict) -> None:
    """Shared top-of-page navigation, rendered on every page: an st.page_link to every page, grouped by section.
    The sidebar page menu stays as well; this is the fallback so no page is ever a dead end (phone or desktop)."""
    with st.expander(":material/menu: Menu: jump to any page", expanded=False), st.container(key="sj_menu"):
        for section, pages in nav.items():
            st.caption(section.upper())
            # Fill each column top to bottom, so the pages keep their menu order when the columns stack on a phone.
            per = -(-len(pages) // 3)
            cols = st.columns(3)
            for i, p in enumerate(pages):
                cols[i // per].page_link(p)


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown('<div class="sj-appbar"><b class="sj-name-full">%s</b><b class="sj-name-short">%s</b><span class="sj-dot">|</span><span class="sj-sub">%s</span>'
                '<span class="sj-tag">synthetic data</span></div>' % (html.escape(APP_TITLE), html.escape(APP_TITLE_SHORT), html.escape(APP_TAGLINE)), unsafe_allow_html=True)


def page_header(title: str, section: str = "", context: str = "") -> None:
    """Page title bar: section crumb, title, and a right-aligned context string (e.g. version and year)."""
    st.markdown(
        '<div class="sj-title"><span class="sj-crumb">%s</span><h1>%s</h1><span class="sj-ctx">%s</span></div>'
        % (html.escape(section), html.escape(title), html.escape(context)), unsafe_allow_html=True)


def note(text: str) -> None:
    st.markdown('<div class="sj-note">%s</div>' % html.escape(text), unsafe_allow_html=True)


def empty_state(message: str = "No data for the selected filters.") -> None:
    st.markdown('<div class="sj-empty">%s</div>' % html.escape(message), unsafe_allow_html=True)


def card_title(text: str) -> None:
    st.markdown('<div class="sj-card-title">%s</div>' % html.escape(text), unsafe_allow_html=True)


# ---------------------------------------------------------------- KPI tiles
def kpi_tiles(tiles: Sequence[dict]) -> None:
    """tiles: [{"label": "Revenue", "value": "$48.3M", "delta": "+35% YoY", "good": True}, ...]"""
    parts = []
    for t in tiles:
        cls = "" if t.get("good") is None else ("up" if t["good"] else "down")
        parts.append('<div class="sj-tile"><div class="l">%s</div><div class="v">%s</div><div class="d %s">%s</div></div>'
                     % (html.escape(str(t.get("label", ""))), html.escape(str(t.get("value", ""))), cls,
                        html.escape(str(t.get("delta", "") or "&nbsp;")).replace("&amp;nbsp;", "&nbsp;")))
    st.markdown('<div class="sj-tiles">%s</div>' % "".join(parts), unsafe_allow_html=True)


# ---------------------------------------------------------------- report grid (accounts as rows, periods as columns)
def _phone_val_px(name: str) -> int:
    """Phone width for one amount column: YYYY-MM-DD and ($00,000K) fit; a longer header gets more, up to a cap."""
    return max(76, min(14 + len(str(name)) * 6, 136))


def _label_html(text: str) -> str:
    """Escape a line label. Break opportunities after a hyphen or slash, so those compounds wrap at the boundary."""
    out, chunk = [], []
    for ch in str(text):
        if ch in "-/":
            if chunk:
                out.append(html.escape("".join(chunk)))
                chunk = []
            out.append(html.escape(ch) + "<wbr>")
        else:
            chunk.append(ch)
    if chunk:
        out.append(html.escape("".join(chunk)))
    return "<span>%s</span>" % "".join(out)


def grid_html(df: pd.DataFrame, label_col: str, value_cols: Sequence[str], unit: str = "$",
              level_col: Optional[str] = None, style_col: Optional[str] = None,
              fmt_col: Optional[str] = None, total_cols: Iterable[str] = (), max_height: int = 620) -> str:
    """Render a finance grid.

    level_col: indent level (0, 1, 2) for the account hierarchy.
    style_col: row style: '' (detail), 'hdr' (section header), 'sub' (bold subtotal), 'tot' (grand total), 'pct' (ratio row).
    fmt_col:   per-row format: 'money' (default), 'pct', 'count'.
    total_cols: columns to separate with a left border (e.g. the full-year total).
    """
    value_cols = list(value_cols)
    total_cols = set(total_cols)
    widths = [_phone_val_px(c) for c in value_cols]
    # Four or more amount columns (a month or quarter per column) scroll sideways. Fewer fill the screen.
    wide = len(value_cols) >= 4
    colgroup = "<colgroup><col class='sj-col-label'>" + "".join(
        "<col class='sj-col-val%s' style='--w:%d'>" % (" sj-col-tot" if c in total_cols else "", w)
        for c, w in zip(value_cols, widths)) + "</colgroup>"
    head = "".join('<th class="%s">%s</th>' % ("col-tot" if c in total_cols else "", html.escape(nice_col(c)))
                   for c in [label_col] + value_cols)
    body = []
    for _, r in df.iterrows():
        style = str(r[style_col]) if style_col and pd.notna(r.get(style_col)) else ""
        fmt = str(r[fmt_col]) if fmt_col and pd.notna(r.get(fmt_col)) else "money"
        lvl = int(r[level_col]) if level_col and pd.notna(r.get(level_col)) else 0
        lvl = max(0, min(lvl, 6))
        cells = ['<td class="sj-label lvl-%d">%s</td>' % (lvl, _label_html(r[label_col]))]
        for c in value_cols:
            v = r[c]
            if style == "hdr":
                txt = ""
            elif fmt == "pct":
                txt = fmt_pct(v)
            elif fmt == "count":
                txt = fmt_count(v, 1 if (pd.notna(v) and float(v) % 1 and abs(float(v)) < 100) else 0)
            else:
                txt = fmt_num(v, unit)
            neg = pd.notna(v) and style != "hdr" and isinstance(v, (int, float)) and float(v) < 0
            cls = " ".join(x for x in ("neg" if neg else "", "col-tot" if c in total_cols else "") if x)
            cells.append('<td class="%s">%s</td>' % (cls, html.escape(txt)))
        body.append('<tr class="%s">%s</tr>' % (html.escape(style), "".join(cells)))
    klass = "sj-grid sj-wide" if wide else "sj-grid"
    style_attr = "--sj-n:%d;--sj-sum:%d" % (len(widths), sum(widths))
    return ('<div class="sj-grid-wrap" style="max-height:min(%dpx, 74vh)"><table class="%s" style="%s">%s<thead><tr>%s</tr></thead>'
            '<tbody>%s</tbody></table></div>' % (max_height, klass, style_attr, colgroup, head, "".join(body)))


def render_grid(df: pd.DataFrame, label_col: str, value_cols: Sequence[str], **kw) -> None:
    if df is None or df.empty:
        empty_state()
        return
    st.markdown(grid_html(df, label_col, value_cols, **kw), unsafe_allow_html=True)


def money_column(label: str, unit: str = "$K"):
    """st.column_config money column for st.dataframe. Values must already be in $K (use to_k); the header says so."""
    return st.column_config.NumberColumn("%s ($K)" % label, format="localized")


# ---------------------------------------------------------------- charts
def style_chart(chart, height: int = 280, legend_symbol: str = "square"):
    """One light Altair template for every chart: white background, dark readable labels, light gridlines, brand palette.
    The Streamlit theme is bypassed (see show_chart) so a dark Snowsight / browser theme cannot turn charts black."""
    return (chart.properties(height=height, padding={"left": 4, "right": 8, "top": 4, "bottom": 4})
            .configure(background="#FFFFFF", font="Inter, Segoe UI, Helvetica, Arial, sans-serif")
            .configure_view(fill="#FFFFFF", strokeWidth=0)
            .configure_axis(labelColor=AXIS_TEXT, titleColor=AXIS_TEXT, labelFontSize=11, titleFontSize=11, titleFontWeight="normal",
                            gridColor=GRID, domainColor="#B8C2CE", tickColor="#B8C2CE", labelPadding=4, titlePadding=8, labelLimit=0)
            .configure_axisTemporal(labelOverlap="greedy", tickCount=6, labelAngle=-35, labelAlign="right", labelBaseline="middle")
            .configure_axisX(labelOverlap="greedy", labelSeparation=6)
            .configure_axisQuantitative(tickCount=6)
            .configure_legend(orient="top", title=None, labelFontSize=11, labelColor=TEXT, symbolType=legend_symbol, symbolStrokeWidth=3,
                              columns=1, labelLimit=0, padding=2, rowPadding=2, columnPadding=10, direction="vertical")
            .configure_title(fontSize=13, color=NAVY, anchor="start", fontWeight=600)
            .configure_range(category=PALETTE)
            .configure_mark(color=PALETTE[0]))


def show_chart(chart, height: Optional[int] = None, legend_symbol: str = "square") -> None:
    """Render an Altair chart with the light template. theme=None stops Streamlit from applying its own (possibly dark) theme."""
    st.altair_chart(style_chart(chart, height, legend_symbol) if height else chart, use_container_width=True, theme=None)


def axis_format(unit: str) -> str:
    return "$,.0f"


def month_axis():
    """Month labels that stay whole on a phone: 'Feb 2027', tilted, extras dropped instead of clipped."""
    return alt.Axis(format="%b %Y", labelAngle=-35, labelAlign="right", labelBaseline="middle",
                    labelOverlap="greedy", labelSeparation=4, labelPadding=2, title=None, labelFontSize=11, labelLimit=0)


# ---------------------------------------------------------------- session and data access
def get_session():
    """Warehouse runtime: the active Snowpark session. Container runtime: st.connection('snowflake')."""
    if "_sj_session" not in st.session_state:
        try:
            from snowflake.snowpark.context import get_active_session
            st.session_state["_sj_session"] = get_active_session()
        except Exception:
            st.session_state["_sj_session"] = st.connection("snowflake").session()
    return st.session_state["_sj_session"]


@st.cache_data(ttl=600, show_spinner=False)
def _cached_query(sql: str, params: tuple) -> pd.DataFrame:
    return get_session().sql(sql, params=list(params) if params else None).to_pandas()


def run_query(sql: str, params: Optional[Sequence] = None) -> pd.DataFrame:
    """Cached, bind-parameter query. Never raises to the UI: returns an empty frame on any error."""
    try:
        df = _cached_query(sql, tuple(params) if params else ())
        df.columns = [str(c).upper() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame()


# ---------------------------------------------------------------- global filters (one bar at the top of the page)
@dataclass
class Filters:
    version_label: str = "Actual"
    version: str = "ACTUAL"
    fiscal_year: int = 2027
    grain: str = "Month"
    dept_label: str = "All departments"
    dept: Optional[str] = None
    basis_label: str = "GAAP"
    basis: str = "GAAP"
    unit: str = "$K"

    @property
    def context(self) -> str:
        return "%s  ·  FY%d  ·  %s  ·  %s" % (self.version_label, self.fiscal_year, self.dept_label, self.basis_label)


PERSIST_KEYS = ("g_version", "g_fy", "g_grain", "g_dept", "g_basis", "fb_dg", "fb_ro", "fb_vp", "fb_rg", "fb_en", "fb_cc", "fb_win", "fb_cp")
DIM_PAGES = ("statements", "line_items", "headcount_detail", "cloud", "assets", "assumptions", "journals", "revrec", "leases", "tax", "treasury", "consolidation")   # pages that also use the dimension filters
BARE_PAGES = ("about", "agent", "master_data", "versions", "security", "mentions")                                                  # no filter bar
COMPARE = {"vs budget": "BUDGET_FY2027", "vs prior forecast": "FCST_Q3_FY2027", "vs prior year": "PRIOR_YEAR", "none": None}


def _restore_state() -> None:
    """Widgets that are not rendered on a page lose their value; keep a copy and restore it before they are created again."""
    # Re-assign every filter key through the Session State API on each run. After st.page_link / sidebar navigation the browser mounts the
    # widgets afresh and, without this, shows their first option (FY2024) while the server keeps the real value (FY2027). An API-set value is
    # sent to the browser, so what is shown always equals what the page uses. Defaults are seeded here, never passed to the widgets.
    for k, dflt in (("g_grain", "Month"), ("g_basis", "GAAP")):
        if k not in st.session_state and ("_p_" + k) not in st.session_state:
            st.session_state[k] = dflt
    for k in PERSIST_KEYS:
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]
        elif ("_p_" + k) in st.session_state:
            st.session_state[k] = st.session_state["_p_" + k]


def _save_state() -> None:
    for k in PERSIST_KEYS:
        if k in st.session_state:
            st.session_state["_p_" + k] = st.session_state[k]


def top_filters(extra_versions: Sequence[str] = (), page: str = "") -> Filters:
    """The single filter bar, rendered at the top of the main area (the sidebar only has navigation and the demo-user picker).

    Row 1 is the original global filter set (version, fiscal year, time grain, department, basis, currency; same widget keys,
    so every existing page reads it through get_filters()). Row 2 (dimension filters, window, comparison) is shown only on the pages
    that use them. Values persist across pages in st.session_state.
    """
    _restore_state()
    versions = list(VERSIONS) + [v for v in extra_versions if v not in VERSIONS]
    bare = page in BARE_PAGES
    if bare:
        f = st.session_state.get("sj_filters") or Filters()
        return f
    box = st.expander("Filters: version, year, time, department, basis", expanded=False) if is_phone() else st.container(border=True)
    c = box.columns([1.9, 1.35, 2.55, 2.0, 3.1])
    ver = c[0].selectbox("Version", versions, key="g_version")
    fy_default = 2028 if ver in ("Working Forecast",) or ver not in VERSIONS else 2027
    years = [2027] if ver in FY2027_ONLY else [y for y in FISCAL_YEARS if (y >= 2028) == (ver != "Actual")]
    if st.session_state.get("g_fy") not in years:
        st.session_state["g_fy"] = fy_default if fy_default in years else years[-1]
    fy = c[1].selectbox("Fiscal year", years, key="g_fy", format_func=lambda y: "FY%d" % y)
    grain = c[2].segmented_control("Time", GRAINS, key="g_grain") or "Month"
    dept_label = c[3].selectbox("Department", list(DEPARTMENTS), key="g_dept")
    basis_label = c[4].segmented_control("Basis", list(BASES), key="g_basis") or "GAAP"
    unit = "$K"          # all amounts in the app are shown in thousands of US dollars
    f = Filters(ver, VERSIONS.get(ver, "SCENARIO"), int(fy), grain, dept_label, DEPARTMENTS[dept_label], basis_label, BASES[basis_label], unit)
    st.session_state["sj_filters"] = f
    if page in DIM_PAGES:
        dep = run_query("SELECT dept_group, external_rollup, vp_owner FROM FPA_LAB.ADM.DEPARTMENTS ORDER BY sort_order")
        ent = run_query("SELECT entity_id FROM FPA_LAB.ADM.ENTITIES ORDER BY 1")
        ccs = run_query("SELECT cost_center FROM FPA_LAB.ADM.COST_CENTERS ORDER BY 1")
        def opts(df, col): return ["All"] + (sorted(df[col].dropna().unique().tolist()) if not df.empty and col in df else [])
        d = box.columns([1.5, 1.4, 1.5, 1.1, 1.4, 1.5, 1.3, 1.5])
        dg = d[0].selectbox("Department group", opts(dep, "DEPT_GROUP"), key="fb_dg")
        ro = d[1].selectbox("External rollup", opts(dep, "EXTERNAL_ROLLUP"), key="fb_ro")
        vp = d[2].selectbox("VP owner", opts(dep, "VP_OWNER"), key="fb_vp")
        rg = d[3].selectbox("Region", ["All", "AMER", "EMEA", "APAC"], key="fb_rg")
        en = d[4].selectbox("Entity", opts(ent, "ENTITY_ID"), key="fb_en")
        cc = d[5].selectbox("Cost center", opts(ccs, "COST_CENTER"), key="fb_cc")
        win = d[6].selectbox("Window", ["Per grain", "YTD", "QTD", "TTM"], key="fb_win")
        cp = d[7].selectbox("Comparison", list(COMPARE), key="fb_cp")
        st.session_state["sys_f"] = {"dept_group": dg, "rollup": ro, "vp": vp, "region": rg, "entity": en, "cc": cc, "dept": f.dept or "All", "version": f.version,
                                     "grain": grain if win == "Per grain" else win, "start": "%d-02-01" % (fy - 1), "end": "%d-01-01" % fy, "compare": cp}
    _save_state()
    return f


def get_filters() -> Filters:
    """Current global filters (defaults if the bar has not been rendered yet)."""
    return st.session_state.get("sj_filters") or Filters()


def as_of() -> str:
    return "Actuals through Jan 2027 · FY ends Jan 31 · %s" % _dt.date.today().strftime("%b %d, %Y")


def hires_line_chart(m: pd.DataFrame, key: str, height: int = 260):
    """Hires vs plan as lines over the months: actual solid navy, plan dashed grey. m has PERIOD, ACTUAL, PLAN (one row per month).
    A Cumulative switch shows the running totals, the usual way to read hiring pace against plan."""
    m = m.sort_values("PERIOD").copy()
    cum = st.toggle("Cumulative", value=True, key=key, help="On: running total of hires since the start of the year. Off: hires in each month.")
    if cum:
        m[["ACTUAL", "PLAN"]] = m[["ACTUAL", "PLAN"]].cumsum()
    lg = m.melt("PERIOD", value_vars=["ACTUAL", "PLAN"], var_name="k", value_name="Hires")
    lg["k"] = lg["k"].map({"ACTUAL": "Actual", "PLAN": "Plan"})
    ch = alt.Chart(lg).mark_line(point=True, strokeWidth=2.5).encode(
        x=alt.X("PERIOD:T", title=None, axis=month_axis()),
        y=alt.Y("Hires:Q", title="Cumulative hires" if cum else "Hires per month"),
        color=alt.Color("k:N", title=None, scale=alt.Scale(domain=["Actual", "Plan"], range=[NAVY, GREY])),
        strokeDash=alt.StrokeDash("k:N", legend=None, scale=alt.Scale(domain=["Actual", "Plan"], range=[[1, 0], [6, 4]])),
        tooltip=[alt.Tooltip("PERIOD:T", title="Month", format="%b %Y"), alt.Tooltip("k:N", title="Series"), alt.Tooltip("Hires:Q", format=",.0f")])
    show_chart(ch, height)
