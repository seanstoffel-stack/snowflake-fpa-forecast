"""Accounting > Consolidation: legal-entity structure and a consolidating income statement (each entity, eliminations, consolidated)."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Consolidation", show_compare=False)
T.note("Each legal entity keeps its own books in its functional currency. For group reporting, each entity's results are translated to US dollars and added together, "
       "and intercompany activity between entities is eliminated so the group does not count sales to itself. Read the table left to right: "
       "each entity, then the consolidated total that ties to the income statement.")
ent = T.run_query("SELECT entity_id, entity_name, country, functional_ccy, parent_entity_id, consolidation, region FROM FPA_LAB.ADM.ENTITIES ORDER BY entity_id")
fx = T.run_query("SELECT currency, usd_per_unit FROM FPA_LAB.ACCT.FX_RATES WHERE period = ?", [f["end"]])
w, p = U.gl_where(f)
df = T.run_query(f"SELECT d.entity_id, a.sort_order, a.statement_line, a.account_id || ' ' || a.account_name AS account, a.favorable_when, d.dept_id AS dept, "
                 f"SUM(d.amount_usd) AS amount_usd FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = d.account_id "
                 f"WHERE {w} AND a.statement = 'IS' GROUP BY 1, 2, 3, 4, 5, 6", p)
if df.empty:
    T.empty_state()
else:
    names = ent.set_index("ENTITY_ID")["ENTITY_NAME"].to_dict() if not ent.empty else {}
    ents = [e for e in (ent["ENTITY_ID"].tolist() if not ent.empty else sorted(df["ENTITY_ID"].unique())) if e in set(df["ENTITY_ID"])]
    df["COL"] = df["ENTITY_ID"].str.replace("SFJR-", "", regex=False)
    df["PFX"] = df["SORT_ORDER"].map(U.line_prefix)
    df["STATEMENT_LINE"] = df["PFX"] + " " + df["STATEMENT_LINE"]
    ecols = [e.replace("SFJR-", "") for e in ents]
    by = lambda pf: df[df["PFX"].isin(pf)].groupby("COL")["AMOUNT_USD"].sum().reindex(ecols).fillna(0.0)
    rev = by(U.REV)
    ebitda = rev - by(U.COR) - by(U.OPX)
    op = ebitda - by(U.BELOW)
    cost = rev - op
    T.kpi_tiles([{"label": "Entities consolidated", "value": T.fmt_count(len(ents)), "delta": "of %d legal entities" % len(ent) if not ent.empty else ""},
                 {"label": "Consolidated revenue", "value": T.fmt_num(rev.sum(), "$K")},
                 {"label": "Consolidated EBITDA", "value": T.fmt_num(ebitda.sum(), "$K"), "good": ebitda.sum() >= 0},
                 {"label": "Costs outside the US", "value": T.fmt_pct(1 - cost.get("US", 0) / cost.sum(), 0) if cost.sum() else "–", "delta": "foreign subsidiaries"},
                 {"label": "Consolidated operating income", "value": T.fmt_num(op.sum(), "$K"), "good": op.sum() >= 0}])
    T.card_title("Consolidating income statement, $K (%s to %s)" % (f["start"][:7], f["end"][:7]))
    node, col = U.explorer(df, ["STATEMENT_LINE", "ACCOUNT", "DEPT"], "COL", "AMOUNT_USD", "cons", depth_default=0,
                           subtotals=U.IS_SUBTOTALS, total_label="Consolidated")
    T.note("Same layout as the Financial statements explorer: click a ▸ line to open its accounts, then departments, or use Expand all. Each entity is a column and "
           "Consolidated is their sum. Column key: %s. Customer contracts are booked by the US parent, so the foreign subsidiaries act as sales and support cost centers and show costs and an "
           "operating loss, a common setup for a US software company. In a full close each subsidiary would charge the parent a cost-plus service fee, which nets to zero "
           "on consolidation; those intercompany balances are matched on Accounting > Reconciliations, so eliminations are zero here and no column is shown. "
           "Entities with no activity in the period are left out." % "; ".join("%s = %s" % (e.replace("SFJR-", ""), names.get(e, e)) for e in ents))
    if node:
        T.card_title("Transactions behind the selected cell")
        q, qp = ("SELECT d.line_id, d.je_id, d.post_date, d.period, d.entity_id, d.account_id, d.dept_id, d.cost_center, d.source, d.counterparty_name, d.memo, d.amount_usd "
                 "FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = d.account_id WHERE " + w + " AND a.statement = 'IS'"), list(p)
        if "STATEMENT_LINE" in node: q += " AND a.statement_line = ?"; qp.append(node["STATEMENT_LINE"][3:])
        if "ACCOUNT" in node: q += " AND d.account_id = ?"; qp.append(node["ACCOUNT"].split(" ")[0])
        if "DEPT" in node: q += " AND d.dept_id = ?"; qp.append(node["DEPT"])
        if col not in ("Total", None): q += " AND d.entity_id = ?"; qp.append("SFJR-" + col)
        det = T.run_query(q + " ORDER BY d.post_date, d.line_id", qp)
        U.tie_badge(float(det["AMOUNT_USD"].sum()) if not det.empty else 0.0, node["_cell"])
        U.table(det, hide_index=True, use_container_width=True, height=320, column_config=U.fmt_df(det, ["AMOUNT_USD"]))
    rev, op = rev.to_dict(), op.to_dict()
    cols = ecols + ["", ""]
    ch = pd.DataFrame([{"Entity": k, "Measure": "Revenue", "Value": rev[k] / 1e3} for k in cols[:-2]] + [{"Entity": k, "Measure": "Operating income", "Value": op[k] / 1e3} for k in cols[:-2]])
    c1, c2 = st.columns(2)
    with c1:
        T.card_title("Revenue and operating income by entity, $K")
        T.show_chart(alt.Chart(ch).mark_bar().encode(x=alt.X("Entity:N", title=None, axis=alt.Axis(labelAngle=0)), xOffset="Measure:N", y=alt.Y("Value:Q", title="$K", axis=alt.Axis(format="$,.0f")),
                                                     color=alt.Color("Measure:N", title=None, scale=alt.Scale(range=[T.PALETTE[0], T.PALETTE[3]])),
                                                     tooltip=["Entity", "Measure", alt.Tooltip("Value:Q", format="$,.0f")]), 260)
    with c2:
        T.card_title("Legal entity structure")
        if not ent.empty:
            rate = fx.set_index("CURRENCY")["USD_PER_UNIT"].to_dict() if not fx.empty else {}
            depth = {}
            par = ent.set_index("ENTITY_ID")["PARENT_ENTITY_ID"].to_dict()
            def lvl(e):
                n, x = 0, e
                while isinstance(par.get(x), str) and par.get(x) and n < 6:
                    x, n = par[x], n + 1
                return n
            st_ = ent.assign(Entity=[("\u00a0\u00a0\u00a0\u00a0" * lvl(e)) + ("└ " if lvl(e) else "") + n for e, n in zip(ent["ENTITY_ID"], ent["ENTITY_NAME"])],
                             FX=[rate.get(ccy) for ccy in ent["FUNCTIONAL_CCY"]])
            st_["order"] = [("%s/%s" % (par.get(e) or "", e)) if lvl(e) == 1 else ("%s/%s/%s" % (par.get(par.get(e)) or "", par.get(e), e) if lvl(e) == 2 else e) for e in ent["ENTITY_ID"]]
            st_ = st_.sort_values("order")
            U.table(st_[["Entity", "FUNCTIONAL_CCY", "FX", "CONSOLIDATION"]].rename(columns={"FUNCTIONAL_CCY": "Currency",
                    "FX": "USD per unit", "CONSOLIDATION": "Method"}), hide_index=True, use_container_width=True)
