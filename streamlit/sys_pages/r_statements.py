"""Reporting > Financial statements explorer: P&L / opex by statement line > account > department with rollup subtotals,
comparison, comment indicators and drill to GL transaction detail that ties to the selected cell."""
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U



def line_prefix(sort_order) -> str:
    """Two-digit statement order for a management (EBITDA) layout: 01-02 revenue, 03-04 cost of revenue, 05-06 operating expenses,
    07 amortization of acquired intangibles plus acquisition, restructuring and impairment (below EBITDA), 08 interest income
    (other income), 09 income taxes."""
    s_ = int(sort_order)
    if s_ in (45, 67) or 91 <= s_ <= 93:
        return "07"
    return "08" if s_ == 90 else "09" if s_ == 95 else "%02d" % (s_ // 10)


def _ratio(n, d):
    return (n / d.where(d != 0)).astype(float)


# Computed rows for the explorer: (after prefix, label, style, kind, good, fn(P)). P(*prefixes) sums the statement lines.
# Management layout: EBITDA before amortization and one-time items; other income and taxes below operating income.
REV, COR, OPX, BELOW = ("01", "02"), ("03", "04"), ("05", "06"), ("07",)
EBITDA = lambda P: P(*REV) - P(*COR) - P(*OPX)
OPINC = lambda P: EBITDA(P) - P(*BELOW)
NI = lambda P: OPINC(P) + P("08") - P("09")
IS_SUBTOTALS = [
    ("02", "Total revenue", "sub", "money", 1, lambda P: P(*REV)),
    ("04", "Total cost of revenue (excl. amortization)", "sub", "money", -1, lambda P: P(*COR)),
    ("04", "Gross profit", "tot", "money", 1, lambda P: P(*REV) - P(*COR)),
    ("04", "Gross margin %", "pct", "pct", 1, lambda P: _ratio(P(*REV) - P(*COR), P(*REV))),
    ("06", "Total operating expenses (excl. amortization and one-time items)", "sub", "money", -1, lambda P: P(*OPX)),
    ("06", "EBITDA", "tot", "money", 1, EBITDA),
    ("06", "EBITDA margin %", "pct", "pct", 1, lambda P: _ratio(EBITDA(P), P(*REV))),
    ("07", "Total amortization and one-time items", "sub", "money", -1, lambda P: P(*BELOW)),
    ("07", "Operating income (loss)", "tot", "money", 1, OPINC),
    ("07", "Operating margin %", "pct", "pct", 1, lambda P: _ratio(OPINC(P), P(*REV))),
    ("08", "Income before income taxes", "sub", "money", 1, lambda P: OPINC(P) + P("08")),
    ("09", "Net income (loss)", "tot", "money", 1, NI),
    ("09", "Net margin %", "pct", "pct", 1, lambda P: _ratio(NI(P), P(*REV))),
]
OPEX_SUBTOTALS = [("99", "Total operating expenses", "tot", "money", -1, lambda P: P(*OPX, *BELOW))]
COR_SUBTOTALS = [("99", "Total cost of revenue", "tot", "money", -1, lambda P: P(*COR, *BELOW))]

f = U.filter_bar("Reporting", "Financial statements explorer")
user = U.acting_user()
stmt = st.segmented_control("Statement", ["Income statement", "Opex by department", "Cost of revenue"], default="Income statement", key="rs_stmt") or "Income statement"
w, p = U.gl_where(f)
extra = {"Income statement": "", "Opex by department": " AND a.account_type = 'OPEX'", "Cost of revenue": " AND a.account_type = 'COGS'"}[stmt]
df = T.run_query("SELECT d.period, a.sort_order, a.statement_line, a.account_id || ' ' || a.account_name AS account, a.account_id, a.favorable_when, d.dept_id AS dept, "
                 "SUM(d.amount_usd) AS amount_usd FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = d.account_id "
                 f"WHERE {w}{extra} GROUP BY 1, 2, 3, 4, 5, 6, 7", p)
df["STATEMENT_LINE"] = df["SORT_ORDER"].map(line_prefix) + " " + df["STATEMENT_LINE"] if not df.empty else df.get("STATEMENT_LINE")
df["COL"] = U.period_col(df, f) if not df.empty else None
cmp_df = None
tgt = U.COMPARE.get(f["compare"])
if tgt and not df.empty:
    ids = U.dept_ids(f) or ["__none__"]
    mixf, mixp = "", []
    for k, col in (("region", "m.region"), ("entity", "m.entity_id"), ("cc", "m.cost_center")):
        if f[k] != U.ALL: mixf += f" AND {col} = ?"; mixp.append(f[k])
    if tgt == "PRIOR_YEAR":
        sh = lambda x: (pd.Timestamp(x) - pd.DateOffset(years=1)).strftime("%Y-%m-%d")
        f2 = dict(f, start=sh(f["start"]), end=sh(f["end"]))
        w2, p2 = U.gl_where(f2, "x")
        q = ("SELECT a.sort_order, a.statement_line, a.account_id || ' ' || a.account_name AS account, a.favorable_when, x.dept_id AS dept, SUM(x.amount_usd) AS amount_usd "
             f"FROM FPA_LAB.ACCT.GL_DETAIL x JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = x.account_id WHERE {w2}{extra} GROUP BY 1, 2, 3, 4, 5")
        c = T.run_query(q, p2)
    else:
        if tgt == "BUDGET_FY2027": src, pp = "SELECT period, account_id, dept_id, amount_usd FROM FPA_LAB.CORE.FCT_BUDGET WHERE period BETWEEN ? AND ?", [f["start"], f["end"]]
        else: src, pp = "SELECT period, account_id, dept_id, amount_usd FROM FPA_LAB.CORE.FCT_PLAN_VERSIONS WHERE version = ? AND period BETWEEN ? AND ?", [tgt, f["start"], f["end"]]
        c = T.run_query("SELECT a.sort_order, a.statement_line, a.account_id || ' ' || a.account_name AS account, a.favorable_when, x.dept_id AS dept, SUM(x.amount_usd * m.share) AS amount_usd "
                        f"FROM ({src}) x JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = x.account_id JOIN FPA_LAB.FIN.V_PLAN_ALLOC_MIX m ON m.account_id = x.account_id AND m.dept_id = x.dept_id "
                        f"WHERE x.dept_id IN ({','.join('?' * len(ids))}){mixf}{extra} GROUP BY 1, 2, 3, 4, 5", pp + ids + mixp)
    if not c.empty:
        c["STATEMENT_LINE"] = c["SORT_ORDER"].map(line_prefix) + " " + c["STATEMENT_LINE"]
        cmp_df = c
cm = T.run_query("SELECT account_id, dept_id FROM FPA_LAB.ADM.COMMENTS WHERE status = 'OPEN'")
ck = set(cm["ACCOUNT_ID"].dropna().astype(str)) | set(cm["DEPT_ID"].dropna().astype(str)) if not cm.empty else set()
st.caption("Sign convention: amounts as booked (revenue and costs positive). Fav / (unfav) = effect on income, signed by each account's type (revenue above plan is favorable, expense above plan is unfavorable; ADM.ACCOUNT_TYPES). Comparison: %s. Budget and forecasts are planned at account x department and allocated to region, entity and cost center by the FY2027 actuals mix (FIN.V_PLAN_ALLOC_MIX), so those filters apply to them too; the allocated cells always add back to the plan total." % f["compare"])
st.caption("Comments: expand to Account or Department, select a row, then open Comments. A dot means an open comment is already stored. Post a new comment there; it is saved to the comments table.")
subs = {"Income statement": IS_SUBTOTALS, "Opex by department": OPEX_SUBTOTALS, "Cost of revenue": COR_SUBTOTALS}[stmt]
node, col = U.explorer(df.dropna(subset=["COL"]) if not df.empty else df, ["STATEMENT_LINE", "ACCOUNT", "DEPT"], "COL", "AMOUNT_USD", "rs", compare=cmp_df,
                       depth_default=0, comment_keys=ck, fav_col="FAVORABLE_WHEN", subtotals=subs)
st.caption("Blue rows are computed subtotals and ratios (not drillable). Management layout: EBITDA comes before amortization of acquired intangibles and one-time items (acquisition, restructuring, impairment), which sit below it with operating income after them; interest income (other income) and income taxes follow. Depreciation is not posted in this GL extract. The Income statement page keeps the GAAP layout, where amortization sits inside cost of revenue and operating expenses.")
if node:
    T.card_title("Transactions behind the selected cell")
    q, qp = "SELECT d.line_id, d.je_id, d.post_date, d.period, d.account_id, d.dept_id, d.cost_center, d.entity_id, d.source, d.counterparty_type, d.counterparty_name, d.doc_type, d.doc_id, d.memo, d.amount_usd " \
            "FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = d.account_id WHERE " + w, list(p)
    if "STATEMENT_LINE" in node: q += " AND a.statement_line = ?"; qp.append(node["STATEMENT_LINE"][3:])
    if "ACCOUNT" in node: q += " AND d.account_id = ?"; qp.append(node["ACCOUNT"].split(" ")[0])
    if "DEPT" in node: q += " AND d.dept_id = ?"; qp.append(node["DEPT"])
    det = T.run_query(q + extra.replace("a.", "a.") + " ORDER BY d.post_date, d.line_id", qp)
    if col != "Total" and not det.empty:
        det = det[U.period_col(det, f) == col]
    U.tie_badge(float(det["AMOUNT_USD"].sum()) if not det.empty else 0.0, node["_cell"])
    U.table(det, hide_index=True, use_container_width=True, height=320, column_config=U.fmt_df(det, ["AMOUNT_USD"]))
    U.comments_panel(user, f["version"], None, node.get("ACCOUNT", " ").split(" ")[0] or None, node.get("DEPT"), "rs_cm")
