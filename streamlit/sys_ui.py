"""Shared UI for the finance-system pages: global filter bar (session_state), acting user, hierarchy explorer with
drill-to-transaction and tie check, comments and write calls (FPA_LAB.ADM.SP_APP_WRITE)."""
import json
from typing import Dict, List, Optional, Sequence

import pandas as pd
import streamlit as st

import theme as T

ALL = "All"
GRAINS = ["Month", "Quarter", "Year", "YTD", "QTD", "TTM"]
COMPARE = {"vs budget": "BUDGET_FY2027", "vs prior forecast": "FCST_Q3_FY2027", "vs prior year": "PRIOR_YEAR", "none": None}


def dims() -> Dict[str, pd.DataFrame]:
    return {"dept": T.run_query("SELECT * FROM FPA_LAB.ADM.DEPARTMENTS ORDER BY sort_order"),
            "cc": T.run_query("SELECT * FROM FPA_LAB.ADM.COST_CENTERS ORDER BY cost_center"),
            "ent": T.run_query("SELECT * FROM FPA_LAB.ADM.ENTITIES ORDER BY entity_id"),
            "users": T.run_query("SELECT * FROM FPA_LAB.ADM.APP_USERS ORDER BY user_id"),
            "ver": T.run_query("SELECT * FROM FPA_LAB.ADM.VERSIONS ORDER BY version_id")}


def _periods() -> List[str]:
    return [p.strftime("%Y-%m-01") for p in pd.date_range("2023-02-01", "2027-01-01", freq="MS")]


def filter_bar(section: str, title: str, show_compare: bool = True) -> dict:
    """Renders the page title plus the global filter bar. Values persist in st.session_state['sys_f']."""
    d = dims()
    f = st.session_state.setdefault("sys_f", {"dept_group": ALL, "rollup": ALL, "vp": ALL, "region": ALL, "entity": ALL, "cc": ALL, "dept": ALL,
                                              "version": "ACTUAL", "grain": "Quarter", "start": "2026-02-01", "end": "2027-01-01", "compare": "vs budget"})
    T.page_header(title, section, "%s · %s · %s to %s" % (f["version"], f["grain"], f["start"][:7], f["end"][:7]))
    dep = d["dept"]
    def opts(col, df=dep): return [ALL] + (sorted(df[col].dropna().unique().tolist()) if not df.empty and col in df else [])
    with st.container(border=True):
        c = st.columns(7)
        f["dept_group"] = c[0].selectbox("Department group", opts("DEPT_GROUP"), index=opts("DEPT_GROUP").index(f["dept_group"]) if f["dept_group"] in opts("DEPT_GROUP") else 0, key="fb_dg")
        f["rollup"] = c[1].selectbox("External rollup", opts("EXTERNAL_ROLLUP"), index=opts("EXTERNAL_ROLLUP").index(f["rollup"]) if f["rollup"] in opts("EXTERNAL_ROLLUP") else 0, key="fb_ro")
        f["vp"] = c[2].selectbox("VP owner", opts("VP_OWNER"), index=opts("VP_OWNER").index(f["vp"]) if f["vp"] in opts("VP_OWNER") else 0, key="fb_vp")
        f["dept"] = c[3].selectbox("Department", opts("DEPT_ID"), index=opts("DEPT_ID").index(f["dept"]) if f["dept"] in opts("DEPT_ID") else 0, key="fb_dp")
        regs = [ALL, "AMER", "EMEA", "APAC"]
        f["region"] = c[4].selectbox("Region", regs, index=regs.index(f["region"]), key="fb_rg")
        ents = opts("ENTITY_ID", d["ent"])
        f["entity"] = c[5].selectbox("Entity", ents, index=ents.index(f["entity"]) if f["entity"] in ents else 0, key="fb_en")
        ccs = opts("COST_CENTER", d["cc"])
        f["cc"] = c[6].selectbox("Cost center", ccs, index=ccs.index(f["cc"]) if f["cc"] in ccs else 0, key="fb_cc")
        c = st.columns([2, 2, 3, 2])
        vers = d["ver"]["VERSION_ID"].tolist() if not d["ver"].empty else ["ACTUAL"]
        f["version"] = c[0].selectbox("Version / scenario", vers, index=vers.index(f["version"]) if f["version"] in vers else 0, key="fb_ve")
        f["grain"] = c[1].selectbox("Grain", GRAINS, index=GRAINS.index(f["grain"]), key="fb_gr")
        ps = _periods()
        f["start"], f["end"] = c[2].select_slider("Period range", ps, value=(f["start"], f["end"]), format_func=lambda s: pd.Timestamp(s).strftime("%b %Y"), key="fb_pr")
        if show_compare:
            ks = list(COMPARE)
            f["compare"] = c[3].selectbox("Comparison", ks, index=ks.index(f["compare"]), key="fb_cp")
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
    if g == "Month": return p.dt.strftime("%Y-%m")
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
             depth_default: int = 1, comment_keys: Optional[set] = None):
    """df: detail rows with the level columns, a column-label column and a value column. Returns (selected node dict, chosen column) or (None, None).
    Expand and collapse with the depth control; every row is a rollup subtotal of the rows under it."""
    if df.empty:
        T.empty_state(); return None, None
    names = {"STATEMENT_LINE": "Statement line", "ACCOUNT": "Account", "DEPT": "Department", "EXTERNAL_ROLLUP": "Rollup", "DEPT_GROUP": "Department group",
             "VENDOR": "Vendor", "CATEGORY": "Category", "LEVEL": "Level", "LOCATION": "Location", "COST_CENTER": "Cost center", "ASSET_CLASS": "Asset class"}
    depth = st.radio("Expand to", [names.get(l, l.title()) for l in levels], index=min(depth_default, len(levels) - 1), horizontal=True, key=key + "_d")
    d = [names.get(l, l.title()) for l in levels].index(depth) + 1
    cols = [c for c in pd.unique(df[colcol].dropna())]
    cols = sorted(cols)
    parts = []
    for lv in range(1, d + 1):
        g = df.groupby(levels[:lv] + [colcol], dropna=False)[valcol].sum().unstack(colcol).reindex(columns=cols).fillna(0).reset_index()
        g["_lv"] = lv - 1
        for l in levels[lv:]: g[l] = ""
        parts.append(g)
    t = pd.concat(parts, ignore_index=True)
    t["Total"] = t[cols].sum(axis=1)
    if compare is not None and not compare.empty:
        cg = compare.copy()
        for lv in range(1, d + 1):
            pass
        tot = []
        for _, r in t.iterrows():
            m = pd.Series(True, index=cg.index)
            for l in levels[:r["_lv"] + 1]: m &= cg[l] == r[l]
            tot.append(cg.loc[m, valcol].sum())
        t["Compare"] = tot
        t["Variance"] = t["Total"] - t["Compare"]
    t = t.sort_values(levels[:d] if d > 1 else levels[:1], key=lambda s: s.astype(str)).reset_index(drop=True)
    t = t.sort_values(by=levels[:d], key=lambda s: s.replace("", " ").astype(str)).reset_index(drop=True)
    t["Line"] = [("    " * r["_lv"]) + ("▸ " if r["_lv"] < d - 1 else "") + str(r[levels[r["_lv"]]]) for _, r in t.iterrows()]
    if comment_keys is not None:
        t["💬"] = ["●" if any(k in comment_keys for k in [str(r[l]).split(" ")[0] for l in levels[:r["_lv"] + 1]]) else "" for _, r in t.iterrows()]
    div = {"$K": 1e3, "$M": 1e6}.get(unit, 1)
    show = t[["Line"] + (["💬"] if comment_keys is not None else []) + cols + ["Total"] + (["Compare", "Variance"] if "Compare" in t else [])].copy()
    for c in cols + ["Total", "Compare", "Variance"]:
        if c in show: show[c] = show[c] / div
    for c in cols + ["Total", "Compare", "Variance"]:
        if c in show: show[c] = show[c].round(0 if div > 1 else 2)
    cfg = {c: st.column_config.NumberColumn(c, format="localized") for c in cols + ["Total", "Compare", "Variance"] if c in show}
    cfg["Line"] = st.column_config.TextColumn("Line (%s)" % unit, width="large")
    ev = st.dataframe(show, hide_index=True, use_container_width=True, column_config=cfg, on_select="rerun", selection_mode="single-row",
                      key=key + "_t", height=min(38 + 35 * len(show), 560))
    sel = ev.selection.rows if ev and hasattr(ev, "selection") else []
    if not sel:
        st.caption("Select a row to drill to transactions. Rows are rollup subtotals of the rows beneath them.")
        return None, None
    r = t.iloc[sel[0]]
    node = {l: r[l] for l in levels[:r["_lv"] + 1]}
    colpick = st.selectbox("Drill column", ["Total"] + cols, key=key + "_c")
    cell = r["Total"] if colpick == "Total" else r[colpick]
    node["_cell"] = float(cell)
    return node, colpick


def tie_badge(detail_total: float, cell: float):
    ok = abs(detail_total - cell) < 0.01
    (st.success if ok else st.error)(esc("Tie check %s: transactions %s vs report cell %s" % ("PASS" if ok else "FAIL", T.fmt_num(detail_total, "$", 2), T.fmt_num(cell, "$", 2))))


def comments_panel(user: str, version: str, period: Optional[str], account: Optional[str], dept: Optional[str], key: str):
    users = dims()["users"]
    q = "SELECT * FROM FPA_LAB.ADM.COMMENTS WHERE 1=1"
    p = []
    for col, v in (("version_id", version), ("account_id", account), ("dept_id", dept)):
        if v: q += f" AND {col} = ?"; p.append(v)
    cm = T.run_query(q + " ORDER BY created_at DESC", p)
    with st.expander("Comments (%d)" % len(cm), expanded=False):
        if not cm.empty:
            st.dataframe(cm[["CREATED_AT", "AUTHOR", "NOTE_TEXT", "MENTIONS", "STATUS", "PERIOD"]], hide_index=True, use_container_width=True)
        txt = st.text_input("Add a comment", key=key + "_txt")
        tags = st.multiselect("Tag people (@)", users["USER_ID"].tolist() if not users.empty else [], key=key + "_tags")
        if st.button("Post comment", key=key + "_btn", disabled=not txt):
            r = write("ADD_COMMENT", {"user": user, "version": version, "period": period, "account_id": account, "dept_id": dept, "text": txt, "mentions": tags})
            (st.success if r.get("ok") else st.error)("Comment saved." if r.get("ok") else r.get("reason"))


def fmt_df(df: pd.DataFrame, money: Sequence[str] = (), unit="$") -> dict:
    return {c: st.column_config.NumberColumn(c, format="dollar") for c in money if c in df}


def esc(text: str) -> str:
    """Escape $ so Streamlit markdown does not render it as LaTeX."""
    return str(text).replace("$", "\\$")
