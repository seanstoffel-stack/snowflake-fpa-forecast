"""Admin > Master data: chart of accounts (account type, favorable direction and the non-GAAP tags are account attributes),
department and cost-center hierarchy, entities (attributes drive the filter bar)."""
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U


GROUPS = [("Assets", lambda r: r["ACCOUNT_TYPE"] == "ASSET"), ("Liabilities", lambda r: r["ACCOUNT_TYPE"] == "LIABILITY"),
          ("Equity", lambda r: r["ACCOUNT_TYPE"] == "EQUITY"), ("Revenue", lambda r: r["ACCOUNT_TYPE"] in ("REVENUE", "CONTRA_REVENUE")),
          ("Cost of revenue", lambda r: r["ACCOUNT_TYPE"] == "COGS"),
          ("Operating expenses", lambda r: r["ACCOUNT_TYPE"] in ("OPEX", "OTHER_EXPENSE") and r["STATEMENT"] != "MEMO"),
          ("Other income and income taxes", lambda r: r["ACCOUNT_TYPE"] in ("OTHER_INCOME", "TAX")), ("Memo accounts", lambda r: r["STATEMENT"] == "MEMO")]


def _nice(col, v) -> str:
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return ""
    v = str(v)
    if col in ("ACCOUNT_TYPE", "NORMAL_BALANCE", "FAVORABLE_WHEN"):
        v = {"COGS": "Cost of revenue", "OPEX": "Operating expense"}.get(v, v.replace("_", " ").capitalize())
    return {"Y": "Yes", "N": "No", "True": "Yes", "False": "No"}.get(v, v)


def coa_tree(df):
    """Chart of accounts as an expandable tree, like the statements: group (assets, liabilities, revenue ...) > statement line > account.
    Click a ▸ row to open it; click an account to load it in the editor below."""
    if df.empty:
        T.empty_state(); return
    ss = st.session_state
    ss.setdefault("coa_open", [])
    c1, c2 = st.columns([4, 1])
    c1.markdown('<div class="sj-card-title">Chart of accounts (click ▸ to open a group or line; click an account to edit it below)</div>', unsafe_allow_html=True)
    all_ = c2.toggle("Expand all", key="coa_all")
    d = df.copy()
    d["GROUP"] = [next((g for g, f in GROUPS if f(r)), "Other") for _, r in d.iterrows()]
    is_open = lambda k: all_ or k in ss["coa_open"]
    rows = []
    attrs = ["ACCOUNT_TYPE", "NORMAL_BALANCE", "FAVORABLE_WHEN", "NON_GAAP_ADJUSTMENT", "NON_GAAP_CATEGORY", "SOX_IN_SCOPE", "OWNER"]
    for g in [x for x, _ in GROUPS] + ["Other"]:
        gd = d[d["GROUP"] == g]
        if gd.empty:
            continue
        rows.append(dict(Line=("▾ " if is_open(g) else "▸ ") + "%s (%d)" % (g, len(gd)), _node=("g", g), _lv=0))
        if not is_open(g):
            continue
        for sl in list(dict.fromkeys(gd["STATEMENT_LINE"])):
            sd = gd[gd["STATEMENT_LINE"] == sl]
            k = g + "|" + str(sl)
            rows.append(dict(Line="\u00a0" * 4 + ("▾ " if is_open(k) else "▸ ") + "%s (%d)" % (sl, len(sd)), _node=("g", k), _lv=1))
            if is_open(k):
                for _, r in sd.iterrows():
                    rows.append(dict(Line="\u00a0" * 10 + "%s  %s" % (r["ACCOUNT_ID"], r["ACCOUNT_NAME"]), _node=("a", str(r["ACCOUNT_ID"])), _lv=2,
                                     **{a: _nice(a, r[a]) for a in attrs}))
    t = pd.DataFrame(rows)
    for a in attrs:
        t[a] = t[a].fillna("") if a in t else ""
    nodes = list(t["_node"])
    tkey = "coa_t%d" % ss.get("coa_n", 0)

    def _click():
        ev = ss.get(tkey)
        sel = ev["selection"] if ev else {}
        r_ = list(sel.get("rows", [])) + [c[0] for c in sel.get("cells", [])]
        if r_ and r_[0] < len(nodes):
            kind, key = nodes[r_[0]]
            if kind == "g":
                cur = set(ss.get("coa_open", []))
                cur ^= {key}
                ss["coa_open"] = sorted(cur)
            else:
                ss["md_acct"] = key
        ss["coa_n"] = ss.get("coa_n", 0) + 1

    css = {0: "background-color: #E8EEF6; font-weight: 700; color: #11365F", 1: "font-weight: 600; color: #11365F", 2: ""}
    lv = list(t["_lv"])
    show = t[["Line"] + attrs].rename(columns={"ACCOUNT_TYPE": "Type", "NORMAL_BALANCE": "Normal balance", "FAVORABLE_WHEN": "Favorable when",
                                               "NON_GAAP_ADJUSTMENT": "Non-GAAP adjustment", "NON_GAAP_CATEGORY": "Non-GAAP category",
                                               "SOX_IN_SCOPE": "SOX in scope", "OWNER": "Owner"})
    sty = show.style.apply(lambda r: [css[lv[r.name]]] * len(r), axis=1)
    st.dataframe(sty, hide_index=True, use_container_width=True, on_select=_click, selection_mode=["single-row", "single-cell"], key=tkey,
                 height=min(38 + 35 * len(show), 720), column_config={"Line": st.column_config.TextColumn("Account", width="medium" if T.is_phone() else "large", pinned=True)})


T.page_header("Master data", "Admin", "Chart of accounts · departments · cost centers · entities")
user = U.acting_user()
t = st.tabs(["Chart of accounts", "Departments", "Cost centers", "Entities"])

with t[0]:
    T.note("Account type drives direction: it sets the normal balance and favorable_when (revenue above plan is favorable, expense above plan is unfavorable) "
           "for every variance in the app, the verified queries and the agent. Non-GAAP adjustment and category are tags on the account: they build the non-GAAP "
           "basis and the GAAP to non-GAAP bridge. Edits are made by FINANCE_ADMIN and are audited.")
    df = T.run_query("SELECT account_id, account_name, account_type, normal_balance, favorable_when AS favorable_when, statement, statement_line, "
                     "non_gaap_adjustment, non_gaap_category, sox_in_scope, owner FROM FPA_LAB.ADM.V_ACCOUNT_ATTR ORDER BY sort_order, account_id")
    coa_tree(df)
    with st.expander("Account types (the lookup that sets direction)"):
        ty = T.run_query("SELECT account_type, account_type_label, normal_balance, favorable_when, in_income_statement FROM FPA_LAB.ADM.ACCOUNT_TYPES ORDER BY sort_order")
        U.table(ty, hide_index=True, use_container_width=True)
    types = ty["ACCOUNT_TYPE"].tolist() if not ty.empty else []
    cats = T.run_query("SELECT non_gaap_category FROM FPA_LAB.ADM.NON_GAAP_CATEGORIES ORDER BY sort_order")["NON_GAAP_CATEGORY"].tolist()
    T.card_title("Edit account attributes")
    if df.empty:
        T.empty_state()
    else:
        ids = df["ACCOUNT_ID"].astype(str).tolist()
        acct = st.selectbox("Account", ids, format_func=lambda a: a + "  " + df.loc[df["ACCOUNT_ID"].astype(str) == a, "ACCOUNT_NAME"].iloc[0], key="md_acct")
        cur = df[df["ACCOUNT_ID"].astype(str) == acct].iloc[0]
        c1, c2, c3 = st.columns(3)
        typ = c1.selectbox("Account type", types, index=types.index(cur["ACCOUNT_TYPE"]) if cur["ACCOUNT_TYPE"] in types else 0, key="md_type_%s" % acct)
        adj = c2.selectbox("Non-GAAP adjustment", ["N", "Y"], index=1 if cur["NON_GAAP_ADJUSTMENT"] == "Y" else 0, key="md_adj_%s" % acct)
        cat = c3.selectbox("Non-GAAP category", ["(none)"] + cats, index=(cats.index(cur["NON_GAAP_CATEGORY"]) + 1) if cur["NON_GAAP_CATEGORY"] in cats else 0,
                           key="md_cat_%s" % acct, disabled=adj == "N")
        fw = ty.loc[ty["ACCOUNT_TYPE"] == typ, "FAVORABLE_WHEN"].iloc[0] if not ty.empty else ""
        st.caption("%s accounts are favorable when %s." % (typ, "actual is above plan" if fw == "ACTUAL_ABOVE_PLAN" else "actual is below plan"))
        if st.button("Save attributes", key="md_save", type="primary"):
            r = U.write("UPDATE_ACCOUNT_ATTRS", {"user": user, "account_id": acct, "account_type": typ, "non_gaap_adjustment": adj,
                                                 "non_gaap_category": None if (adj == "N" or cat == "(none)") else cat})
            (st.success if r.get("ok") else st.error)("Saved. The bridge and the non-GAAP basis pick the change up immediately." if r.get("ok") else r.get("reason"))

for tab, (sql, note) in zip(t[1:], [("SELECT dept_id, dept_name, dept_group, external_rollup, function, opex_cogs, vp_owner, parent_dept, sort_order FROM FPA_LAB.ADM.DEPARTMENTS ORDER BY sort_order", "Department group, external rollup (COGS / S&M / R&D / G&A) and VP owner feed the global filter bar."),
                                    ("SELECT cost_center, cost_center_name, dept_id, region, entity_id, owner FROM FPA_LAB.ADM.COST_CENTERS ORDER BY cost_center", "Cost center = department x region, mapped to a legal entity."),
                                    ("SELECT entity_id, entity_name, country, functional_ccy, parent_entity_id, consolidation, tax_jurisdiction, region FROM FPA_LAB.ADM.ENTITIES ORDER BY entity_id", "Legal entities, functional currency and consolidation parent.")]):
    with tab:
        df = T.run_query(sql)
        T.note(note + " Changes go through the change log; master data is maintained by FINANCE_ADMIN.")
        U.table(df, hide_index=True, use_container_width=True, height=520)
