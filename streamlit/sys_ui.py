"""Shared UI for the finance-system pages: global filter bar (session_state), acting user, hierarchy explorer with
drill-to-transaction and tie check, comments and write calls (FPA_LAB.ADM.SP_APP_WRITE)."""
import json
import re
from typing import Dict, List, Optional, Sequence

import pandas as pd
import streamlit as st

import theme as T

ALL = "All"
GRAINS = ["Month", "Quarter", "Year", "YTD", "QTD", "TTM"]
COMPARE = T.COMPARE


def dims() -> Dict[str, pd.DataFrame]:
    return {"dept": T.run_query("SELECT dept_id, dept_group, external_rollup, vp_owner FROM FPA_LAB.ADM.DEPARTMENTS ORDER BY sort_order"),
            "users": T.run_query("SELECT user_id FROM FPA_LAB.ADM.APP_USERS ORDER BY user_id"),
            "ver": T.run_query("SELECT version_id, version_type, status FROM FPA_LAB.ADM.VERSIONS ORDER BY version_id")}


def _periods() -> List[str]:
    return [p.strftime("%Y-%m-01") for p in pd.date_range("2023-02-01", "2027-01-01", freq="MS")]


def filter_bar(section: str, title: str, show_compare: bool = True) -> dict:
    """Page title for the new pages. The filters themselves live in the single top bar (T.top_filters); this returns their current values."""
    f = st.session_state.get("sys_f") or {"dept_group": ALL, "rollup": ALL, "vp": ALL, "region": ALL, "entity": ALL, "cc": ALL, "dept": ALL, "version": "ACTUAL",
                                         "grain": "Quarter", "start": "2026-02-01", "end": "2027-01-01", "compare": "vs budget"}
    T.page_header(title, section, "%s · %s · %s to %s" % (f["version"], f["grain"], f["start"][:7], f["end"][:7]))
    return f


def dept_ids(f) -> List[str]:
    dep = dims()["dept"]
    if dep.empty: return []
    m = pd.Series(True, index=dep.index)
    for k, col in (("dept_group", "DEPT_GROUP"), ("rollup", "EXTERNAL_ROLLUP"), ("vp", "VP_OWNER"), ("dept", "DEPT_ID")):
        if f[k] != ALL: m &= dep[col] == f[k]
    return dep.loc[m, "DEPT_ID"].tolist()


def gl_where(f, alias="d") -> (str, list):
    """WHERE clause on ACCT.GL_DETAIL for the filter bar (bind parameters)."""
    ids = dept_ids(f) or ["__none__"]
    w = [f"{alias}.period BETWEEN ? AND ?", f"{alias}.dept_id IN (%s)" % ",".join("?" * len(ids))]
    p = [f["start"], f["end"]] + ids
    for k, col in (("region", "region"), ("entity", "entity_id"), ("cc", "cost_center")):
        if f[k] != ALL: w.append(f"{alias}.{col} = ?"); p.append(f[k])
    return " AND ".join(w), p


def period_col(df: pd.DataFrame, f, col="PERIOD") -> pd.Series:
    p = pd.to_datetime(df[col])
    fy = p.dt.year + (p.dt.month >= 2).astype(int)
    fq = ((p.dt.month - 2) % 12) // 3 + 1
    g = f["grain"]
    if g == "Month": return p.dt.strftime("%Y-%m-%d")
    if g == "Quarter": return "FY" + fy.astype(str).str[2:] + " Q" + fq.astype(str)
    if g == "Year": return "FY" + fy.astype(str).str[2:]
    end = pd.Timestamp(f["end"]); efy = end.year + (end.month >= 2); efq = ((end.month - 2) % 12) // 3 + 1
    keep = {"YTD": fy == efy, "QTD": (fy == efy) & (fq == efq), "TTM": p > end - pd.DateOffset(months=12)}[g]
    return pd.Series(g, index=df.index).where(keep, None)


# ---------------------------------------------------------------- acting user and writes
def acting_user() -> str:
    u = dims()["users"]
    ids = u["USER_ID"].tolist() if not u.empty else ["maya.lindqvist"]
    with st.sidebar:
        cur = st.session_state.get("sys_user", "maya.lindqvist")
        st.session_state["sys_user"] = st.selectbox("Acting as (demo user)", ids, index=ids.index(cur) if cur in ids else 0, key="sys_user_sel",
                                                    help="Demo only: in production the app maps CURRENT_USER() to an app user.")
    return st.session_state["sys_user"]


def write(action: str, payload: dict) -> dict:
    hook = getattr(T, "sys_write_hook", None)
    try:
        if hook: res = hook(action, json.dumps(payload))
        else: res = T.get_session().sql("CALL FPA_LAB.ADM.SP_APP_WRITE(?, ?)", params=[action, json.dumps(payload)]).collect()[0][0]
        st.cache_data.clear()
        return json.loads(res)
    except Exception as e:
        return {"ok": False, "reason": "Write failed: %s" % str(e)[:200]}


# ---------------------------------------------------------------- hierarchy explorer + drill
def explorer(df: pd.DataFrame, levels: Sequence[str], colcol: str, valcol: str, key: str, unit="$K", compare: Optional[pd.DataFrame] = None,
             depth_default: int = 1, comment_keys: Optional[set] = None, fav_col: Optional[str] = None, subtotals: Optional[list] = None,
             total_label: str = "Total"):
    """df: detail rows with the level columns, a column-label column and a value column. Returns (selected node dict, chosen column) or (None, None).
    Expand and collapse with the depth control; every row is a rollup subtotal of the rows under it.
    fav_col: name of the FAVORABLE_WHEN column (from ADM.V_ACCOUNT_ATTR) on df and compare. With it the variance is "Fav/(unfav)": the effect
    on income (+ = favorable) computed from the attribute, plus a Direction column; without it the variance is a plain Total - Compare.
    subtotals: computed rows (not drillable) placed among the top-level rows, each (after, label, style, kind, good, fn).
    after = 2-character prefix of the top-level key the row follows; style sub/tot/pct; kind money/pct; good = +1 when higher is
    better for income, -1 when lower is; fn(P) returns the row's values, where P(*prefixes) sums the top-level rows with those prefixes.
    total_label: header for the row-total column (for example Consolidated)."""
    if df.empty:
        T.empty_state(); return None, None
    names = {"STATEMENT_LINE": "Statement line", "ACCOUNT": "Account", "DEPT": "Department", "EXTERNAL_ROLLUP": "Rollup", "DEPT_GROUP": "Department group",
             "VENDOR": "Vendor", "CATEGORY": "Category", "LEVEL": "Level", "LOCATION": "Location", "COST_CENTER": "Cost center", "ASSET_CLASS": "Asset class", "DEPT_ID": "Department"}
    labels = [names.get(l, l.title()) for l in levels]
    D = len(levels)
    depth = st.radio("Expand all to", labels, index=min(depth_default, D - 1), horizontal=True, key=key + "_d",
                     help="Sets how far every row opens. Click a row with a triangle to open or close just that row.")
    d = labels.index(depth) + 1
    # Per-row open/closed overrides (clicking a ▸/▾ row toggles it). Changing "Expand all to" clears them.
    ss = st.session_state
    if ss.get(key + "_dprev") != depth:
        ss[key + "_open"] = {}
        ss[key + "_sel"] = None
        ss[key + "_n"] = ss.get(key + "_n", 0) + 1
        ss[key + "_dprev"] = depth
    ov: Dict[tuple, bool] = ss.setdefault(key + "_open", {})

    def is_open(path: tuple) -> bool:
        return ov.get(path, len(path) - 1 < d - 1)

    cols = [c for c in pd.unique(df[colcol].dropna())]
    cols = sorted(cols)
    parts = []
    for lv in range(1, D + 1):
        g = df.groupby(levels[:lv] + [colcol], dropna=False)[valcol].sum().unstack(colcol).reindex(columns=cols).fillna(0).reset_index()
        g["_lv"] = lv - 1
        for l in levels[lv:]: g[l] = ""
        parts.append(g)
    t = pd.concat(parts, ignore_index=True)
    t["_path"] = [tuple(r[l] for l in levels[:r["_lv"] + 1]) for _, r in t.iterrows()]
    t = t[[all(is_open(p[:i]) for i in range(1, len(p))) for p in t["_path"]]].reset_index(drop=True)
    t["Total"] = t[cols].sum(axis=1)
    fav = None
    if compare is not None and not compare.empty:
        cg = compare.copy()
        sg_df = df[fav_col].map(T.fav_sign) if fav_col else None
        sg_cg = cg[fav_col].map(T.fav_sign) if fav_col else None
        tot, eff = [], []
        for _, r in t.iterrows():
            m = pd.Series(True, index=cg.index)
            mf = pd.Series(True, index=df.index)
            for l in levels[:r["_lv"] + 1]:
                m &= cg[l] == r[l]; mf &= df[l] == r[l]
            tot.append(cg.loc[m, valcol].sum())
            if fav_col: eff.append(((df.loc[mf, valcol] * sg_df[mf]).sum(), (cg.loc[m, valcol] * sg_cg[m]).sum()))
        t["Compare"] = tot
        scale, dec = (1.0, 2) if unit == "count" else (1e3, 0)
        if fav_col:
            # footing: the shown variance is the rounded effect-on-income of the actual minus the rounded effect of the comparator
            t["Variance"] = [T.foot_var(a_, c_, dec, scale) for a_, c_ in eff]
            t["Direction"] = [T.variance_direction(T.ACTUAL_ABOVE_PLAN, a_, c_) for a_, c_ in eff]
            fav = True
        else:
            t["Variance"] = [T.foot_var(a_, c_, dec, scale) for a_, c_ in zip(t["Total"], t["Compare"])]
    t = t.sort_values(by=list(levels), key=lambda s: s.replace("", " ").astype(str)).reset_index(drop=True)
    t["Line"] = [("    " * r["_lv"]) + (("▾ " if is_open(r["_path"]) else "▸ ") if r["_lv"] < D - 1 else "") + re.sub(r"^\d\d ", "", str(r[levels[r["_lv"]]]))
                 for _, r in t.iterrows()]
    t["_style"], t["_kind"] = "", "money"
    if subtotals:
        L = t[t["_lv"] == 0].set_index(levels[0])
        numc = cols + ["Total"] + (["Compare"] if "Compare" in t else [])

        def P(*pfx):
            # a 2-character item matches the line prefix; a longer item matches part of the line name
            return L.loc[[any((str(k)[:2] == x) if len(x) == 2 else (x in str(k)) for x in pfx) for k in L.index], numc].sum()

        extra = []
        for after, label, style, kind, good, fn in subtotals:
            vals = fn(P)
            if vals is None:
                continue
            row = {c: vals.get(c) for c in numc}
            row.update(Line=label, _lv=0, _path=None, _style=style, _kind=kind, _after=after)
            if "Compare" in t and kind == "money":
                a_, c_ = float(vals["Total"]), float(vals["Compare"])
                row["Variance"] = T.foot_var(a_, c_, dec, scale) if good > 0 else T.foot_var(c_, a_, dec, scale)
                if fav:
                    row["Direction"] = T.variance_direction(T.ACTUAL_ABOVE_PLAN if good > 0 else T.ACTUAL_BELOW_PLAN, a_, c_)
            elif "Compare" in t and kind == "pct":
                a_, c_ = vals.get("Total"), vals.get("Compare")
                row["Variance"] = (float(a_) - float(c_)) * (1 if good > 0 else -1) if pd.notna(a_) and pd.notna(c_) else None   # margin points
            extra.append(row)
        recs, pending = [], list(extra)
        for rec in t.to_dict("records"):
            pf = str(rec[levels[0]])[:2]
            while pending and pending[0]["_after"] < pf:
                recs.append(pending.pop(0))
            recs.append(rec)
        recs += pending
        t = pd.DataFrame(recs)
    paths = list(t["_path"])
    if comment_keys is not None:
        t["💬"] = ["●" if any(k in comment_keys for k in [str(r[l]).split(" ")[0] for l in levels[:r["_lv"] + 1]]) else "" for _, r in t.iterrows()]
    div = 1 if unit == "count" else 1e3          # $K only (count = head counts)
    show = t[["Line"] + (["💬"] if comment_keys is not None else []) + cols + (["Total"] if len(cols) > 1 else []) + (["Compare", "Variance"] + (["Direction"] if fav else []) if "Compare" in t else [])].copy()
    money = (t["_kind"] == "money").values
    for c in cols + ["Total", "Compare", "Variance"]:
        if c in show:
            show[c] = [(T.round_half_away(x / div, 0 if div > 1 else 2) if m else x) if pd.notna(x) else float("nan") for x, m in zip(show[c], money)]
    cfg = {}   # numbers are formatted by the Styler (a column_config entry on a number column would override it)
    cfg["Line"] = st.column_config.TextColumn("Line (%s)" % ("heads" if unit == "count" else "$K"), width="medium" if T.is_phone() else "large", pinned=True)
    for c in cols:   # month columns are keyed 2026-02-01 (so they sort); show them as Feb 2026
        if isinstance(c, str) and len(c) == 10 and c[4] == "-" and c[7] == "-":
            cfg[c] = st.column_config.Column(pd.Timestamp(c).strftime("%b %Y"))
    if False:   # phones use the same clickable table (pinned, narrower line column), so the triangles work there too
        # Phone: the dataframe gave the wide "Line" column the whole screen, hiding every number. Show a wrapping HTML table instead and pick the drill row below.
        ph = show.copy()
        for c in cols + ["Total", "Compare", "Variance"]:
            if c in ph:
                ph[c] = [T.fmt_pct(x) if k == "pct" else x for x, k in zip(ph[c], t["_kind"])]
        T.scroll_table(ph, height=520)
        st.caption("Rows are rollup subtotals of the rows beneath them. Scroll sideways inside the table to see every column. Pick a row below to see its transactions and any stored comments.")
        opts = [str(x).strip() for x in show["Line"]]
        opts = [o if isinstance(pp, tuple) else o + " (subtotal)" for o, pp in zip(opts, paths)]

        def _on_pick_phone():
            v = ss.get(key + "_pick")
            if v in opts:
                pth = paths[opts.index(v)]
                if isinstance(pth, tuple) and len(pth) < D: ov[pth] = not is_open(pth)

        pick = st.selectbox("Open or drill into a row", ["(none)"] + list(dict.fromkeys(opts)), key=key + "_pick", on_change=_on_pick_phone)
        if pick == "(none)" or pick not in opts or not isinstance(paths[opts.index(pick)], tuple):
            return None, None
        r = t.iloc[opts.index(pick)]
        colpick = st.selectbox("Drill column", ["Total"] + cols, key=key + "_c") if len(cols) > 1 else "Total"
        cell = r["Total"] if colpick == "Total" else r[colpick]
        node = {l: r[l] for l in levels[:r["_lv"] + 1]}
        node["_cell"] = float(cell)
        return node, colpick
    tkey = key + "_t%d" % ss.get(key + "_n", 0)

    def _on_click():
        ev_ = ss.get(tkey)
        sel_ = ev_["selection"] if ev_ else {}
        rows_ = list(sel_.get("rows", [])) + [c[0] for c in sel_.get("cells", [])]
        if not rows_ or rows_[0] >= len(paths) or not isinstance(paths[rows_[0]], tuple):
            return
        pth = paths[rows_[0]]
        ss[key + "_sel"] = pth
        if len(pth) < D:
            ov[pth] = not is_open(pth)
        ss[key + "_n"] = ss.get(key + "_n", 0) + 1   # fresh table key: clears the highlight so the next click on any row registers

    show_d = show.rename(columns={"Variance": "Fav / (unfav)"}) if fav else show
    if total_label != "Total":
        show_d = show_d.rename(columns={"Total": total_label})
    st.dataframe(_style_rows(show_d, t, cols + ["Total", total_label, "Compare", "Variance", "Fav / (unfav)"], unit), hide_index=True, use_container_width=True, column_config=cfg, on_select=_on_click,
                 selection_mode=["single-row", "single-cell"], key=tkey, height=min(38 + 35 * len(show), 900))
    cur = ss.get(key + "_sel")
    if not isinstance(cur, tuple) or cur not in paths:
        st.caption("Click a row with a triangle to open or close it, or click any row to see its transactions and stored comments. "
                   "Rows are rollup subtotals of the rows beneath them. A dot means an open comment is already stored.")
        return None, None
    r = t.iloc[paths.index(cur)]
    cc = st.columns([5, 1])
    cc[0].caption("Drilling into **%s**. Click another row to change it." % esc(" › ".join(str(x) for x in cur)))
    if cc[1].button("Clear drill", key=key + "_clr"):
        ss[key + "_sel"] = None
        st.rerun()
    node = {l: r[l] for l in levels[:r["_lv"] + 1]}
    colpick = st.selectbox("Drill column", ["Total"] + cols, key=key + "_c") if len(cols) > 1 else "Total"
    cell = r["Total"] if colpick == "Total" else r[colpick]
    node["_cell"] = float(cell)
    return node, colpick


# ---------------------------------------------------------------- management (EBITDA) income statement layout, shared by the explorer pages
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


ROW_STYLE = {"sub": "background-color: #E8EEF6; font-weight: 700; color: #11365F",
             "tot": "background-color: #D5E0EE; font-weight: 700; color: #11365F",
             "pct": "font-style: italic; color: #5B6B7F",
             0: "background-color: #F7F9FC; font-weight: 600; color: #11365F", 1: "", 2: "color: #4A5868"}


def _style_rows(show: pd.DataFrame, t: pd.DataFrame, numcols: list, unit: str):
    """Explorer table styling: shaded statement lines, plain accounts, grey departments, bold blue subtotals, italic ratios.
    Numbers are shown in $K with parentheses for negatives (heads for unit='count'); ratio rows as percents."""
    def num(v):
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return ""
        v = float(v)
        s_ = ("{:,.0f}" if unit != "count" or v == int(v) else "{:,.2f}").format(abs(v))
        return "(%s)" % s_ if v < 0 else s_
    show = show.reset_index(drop=True)
    kinds, styles, lvls = list(t["_kind"]), list(t["_style"]), list(t["_lv"])
    nc = [c for c in numcols if c in show]
    for c in show.columns:   # blanks show empty, never "None": numbers as float NaN, text as ""
        if c in nc:
            show[c] = pd.to_numeric(show[c], errors="coerce").astype(float)
        elif show[c].dtype == object:
            show[c] = show[c].where(show[c].notna(), "")
    sty = show.style
    money_rows = [i for i, k in enumerate(kinds) if k != "pct"]
    pct_rows = [i for i, k in enumerate(kinds) if k == "pct"]
    if money_rows and nc:
        sty = sty.format(num, subset=pd.IndexSlice[money_rows, nc], na_rep="")
    if pct_rows and nc:
        sty = sty.format(lambda v: T.fmt_pct(v), subset=pd.IndexSlice[pct_rows, nc], na_rep="")
    css = [ROW_STYLE.get(st_ if st_ else int(lv), "") for st_, lv in zip(styles, lvls)]
    return sty.apply(lambda r: [css[r.name]] * len(r), axis=1)


def tie_badge(detail_total: float, cell: float):
    ok = abs(detail_total - cell) < 0.01
    (st.success if ok else st.error)(esc("Tie check %s: transactions %s vs report cell %s" % ("PASS" if ok else "FAIL", T.fmt_num(detail_total, "$K", 3), T.fmt_num(cell, "$K", 3))))


def comments_panel(user: str, version: str, period: Optional[str], account: Optional[str], dept: Optional[str], key: str):
    q = "SELECT created_at, author, note_text, mentions, status, period FROM FPA_LAB.ADM.COMMENTS WHERE 1=1"
    p = []
    for col, v in (("version_id", version), ("account_id", account), ("dept_id", dept)):
        if v: q += f" AND {col} = ?"; p.append(v)
    cm = T.run_query(q + " ORDER BY created_at DESC", p)
    with st.expander("Comments (%d stored)" % len(cm), expanded=not cm.empty):
        st.caption("Stored comments for this account and department are listed here. A dot on a statement row means an open comment is already on file. "
                   "Posting writes the note to the comments table, so it is still there after a reload.")
        if cm.empty:
            st.caption("No comments are stored for this selection.")
        else:
            show = cm.rename(columns={"CREATED_AT": "When", "AUTHOR": "Author", "NOTE_TEXT": "Comment", "MENTIONS": "Tagged people", "STATUS": "Status", "PERIOD": "Period"})
            st.dataframe(show[["When", "Author", "Comment", "Tagged people", "Status", "Period"]], hide_index=True, use_container_width=True)
        users = dims()["users"]
        txt = st.text_input("Add a comment", key=key + "_txt")
        tags = st.multiselect("Tag people (@)", users["USER_ID"].tolist() if not users.empty else [], key=key + "_tags")
        if st.button("Post comment", key=key + "_btn", disabled=not txt):
            r = write("ADD_COMMENT", {"user": user, "version": version, "period": period, "account_id": account, "dept_id": dept, "text": txt, "mentions": tags})
            (st.success if r.get("ok") else st.error)("Comment saved." if r.get("ok") else r.get("reason"))


_PENDING_K: set = set()


def fmt_df(df: pd.DataFrame, money: Sequence[str] = (), unit="$K") -> dict:
    """Column config for dollar columns shown in $K. The named columns are scaled by table() (call fmt_df in the same statement)."""
    _PENDING_K.update(c for c in money if c in df)
    return {c: st.column_config.NumberColumn("%s ($K)" % c, format="localized") for c in money if c in df}


def esc(text: str) -> str:
    """Escape $ so Streamlit markdown does not render it as LaTeX."""
    return str(text).replace("$", "\\$")


def table(df, *a, **k):
    """st.dataframe with date columns shown as YYYY-MM-DD (no midnight timestamps)."""
    if isinstance(df, pd.DataFrame):
        df = T.to_k(df, [c for c in df.columns if c in _PENDING_K])
        _PENDING_K.clear()
        for c in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime("%Y-%m-%d")
            elif df[c].dtype == object and len(df) and hasattr(df[c].iloc[0], "isoformat") and not isinstance(df[c].iloc[0], str):
                df[c] = df[c].map(lambda v: v.isoformat()[:10] if hasattr(v, "isoformat") else v)
    return st.dataframe(df, *a, **k)
