"""Accounting > Consolidation: legal-entity structure and a consolidating income statement (each entity, eliminations, consolidated)."""
import altair as alt
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Accounting", "Consolidation", show_compare=False)
T.note("Each legal entity keeps its own books in its functional currency. For group reporting, each entity's results are translated to US dollars and added together, "
       "and intercompany activity between entities is eliminated so the group does not count sales to itself. Read the table left to right: "
       "each entity, then eliminations, then the consolidated total that ties to the income statement.")
ent = T.run_query("SELECT entity_id, entity_name, country, functional_ccy, parent_entity_id, consolidation, region FROM FPA_LAB.ADM.ENTITIES ORDER BY entity_id")
fx = T.run_query("SELECT currency, usd_per_unit FROM FPA_LAB.ACCT.FX_RATES WHERE period = ?", [f["end"]])
w, p = U.gl_where(f)
c = T.run_query(f"SELECT d.entity_id, a.account_type, a.statement_line, MIN(a.sort_order) AS sort_order, SUM(d.amount_usd) AS amount_usd "
                f"FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id WHERE {w} AND a.statement = 'IS' GROUP BY 1, 2, 3", p)
if c.empty:
    T.empty_state()
else:
    names = ent.set_index("ENTITY_ID")["ENTITY_NAME"].to_dict() if not ent.empty else {}
    ents = [e for e in (ent["ENTITY_ID"].tolist() if not ent.empty else sorted(c["ENTITY_ID"].unique())) if e in set(c["ENTITY_ID"])]
    cols = [e.replace("SFJR-", "") for e in ents] + ["Eliminations", "Consolidated"]
    c["COL"] = c["ENTITY_ID"].str.replace("SFJR-", "", regex=False)
    sign = {"REVENUE": 1, "OTHER_INCOME": 1, "COGS": -1, "OPEX": -1, "TAX": -1}

    def line(mask):
        v = c[mask].groupby("COL")["AMOUNT_USD"].sum().reindex(cols[:-2]).fillna(0.0)
        out = v.to_dict(); out["Eliminations"] = 0.0; out["Consolidated"] = float(v.sum())
        return out

    def total(types):
        v = (c[c["ACCOUNT_TYPE"].isin(types)].assign(S=lambda x: x["AMOUNT_USD"] * x["ACCOUNT_TYPE"].map(sign))).groupby("COL")["S"].sum().reindex(cols[:-2]).fillna(0.0)
        out = v.to_dict(); out["Eliminations"] = 0.0; out["Consolidated"] = float(v.sum())
        return out

    rows = []
    for title, typ in (("Revenue", "REVENUE"), ("Cost of revenue", "COGS"), ("Operating expenses", "OPEX")):
        rows.append(dict(Line=title, _lvl=0, _style="hdr", _fmt="money"))
        sub = c[c["ACCOUNT_TYPE"] == typ].groupby("STATEMENT_LINE")["SORT_ORDER"].min().sort_values()
        for sl in sub.index:
            rows.append(dict(Line=sl, _lvl=1, _style="", _fmt="money", **line((c["ACCOUNT_TYPE"] == typ) & (c["STATEMENT_LINE"] == sl))))
        rows.append(dict(Line="Total " + title.lower(), _lvl=0, _style="sub", _fmt="money", **line(c["ACCOUNT_TYPE"] == typ)))
        if typ == "COGS":
            rows.append(dict(Line="Gross profit", _lvl=0, _style="sub", _fmt="money", **total(["REVENUE", "COGS"])))
    rows.append(dict(Line="Operating income (loss)", _lvl=0, _style="sub", _fmt="money", **total(["REVENUE", "COGS", "OPEX"])))
    rows.append(dict(Line="Interest income", _lvl=1, _style="", _fmt="money", **line(c["ACCOUNT_TYPE"] == "OTHER_INCOME")))
    rows.append(dict(Line="Provision for income taxes", _lvl=1, _style="", _fmt="money", **line(c["ACCOUNT_TYPE"] == "TAX")))
    rows.append(dict(Line="Net income (loss)", _lvl=0, _style="sub", _fmt="money", **total(["REVENUE", "COGS", "OPEX", "OTHER_INCOME", "TAX"])))
    grid = pd.DataFrame(rows)
    rev = grid[grid["Line"] == "Total revenue"].iloc[0]; op = grid[grid["Line"] == "Operating income (loss)"].iloc[0]
    cost = rev[cols] - op[cols]
    T.kpi_tiles([{"label": "Entities consolidated", "value": T.fmt_count(len(ents)), "delta": "of %d legal entities" % len(ent) if not ent.empty else ""},
                 {"label": "Consolidated revenue", "value": T.fmt_num(rev["Consolidated"], "$K")},
                 {"label": "Costs outside the US", "value": T.fmt_pct(1 - cost.get("US", 0) / cost["Consolidated"], 0) if cost["Consolidated"] else "–", "delta": "foreign subsidiaries"},
                 {"label": "Consolidated operating income", "value": T.fmt_num(op["Consolidated"], "$K"), "good": op["Consolidated"] >= 0}])
    T.card_title("Consolidating income statement, $K (%s to %s)" % (f["start"][:7], f["end"][:7]))
    T.render_grid(grid, "Line", cols, unit="$K", level_col="_lvl", style_col="_style", fmt_col="_fmt", max_height=1100)
    T.note("Column key: %s Customer contracts are booked by the US parent, so the foreign subsidiaries act as sales and support cost centers and show costs and an "
           "operating loss, a common setup for a US software company. In a full close each subsidiary would charge the parent a cost-plus service fee, which nets to zero "
           "on consolidation; those intercompany balances are matched on Accounting > Reconciliations, so the Eliminations column is zero here. "
           "Entities with no activity in the period are left out." % "; ".join("%s = %s" % (e.replace("SFJR-", ""), names.get(e, e)) for e in ents))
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
