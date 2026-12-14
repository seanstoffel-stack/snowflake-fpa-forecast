"""Finance > Line-item planning: plan below account x department (customer cohort, cloud vendor x category, position, vendor, program).
Edits go through FPA_LAB.ADM.SP_APP_WRITE, which rejects locked versions and users without planning rights, and writes the audit log."""
import pandas as pd
import streamlit as st
import theme as T
import sys_ui as U

f = U.filter_bar("Finance", "Line-item planning", show_compare=False)
user = U.acting_user()
vers = U.dims()["ver"]
plan_vers = vers[vers["VERSION_TYPE"].isin(["BUDGET", "FORECAST"])]["VERSION_ID"].tolist() if not vers.empty else []
c = st.columns(4)
v = c[0].selectbox("Plan version", plan_vers, index=plan_vers.index("FCST_Q4_FY2027_WIP") if "FCST_Q4_FY2027_WIP" in plan_vers else 0, key="pl_v")
status = vers.set_index("VERSION_ID").loc[v, "STATUS"] if not vers.empty and v in set(vers["VERSION_ID"]) else "?"
roll = T.run_query("SELECT r.period, a.sort_order, a.statement_line, a.account_id || ' ' || a.account_name AS account, r.account_id, r.dept_id AS dept, "
                   "SUM(r.amount_usd) AS amount_usd, SUM(r.line_items) AS line_items FROM FPA_LAB.FIN.V_PLAN_ROLLUP r "
                   "JOIN FPA_LAB.ADM.V_ACCOUNT_ATTR a ON a.account_id = r.account_id WHERE r.version_id = ? AND r.period BETWEEN ? AND ? GROUP BY 1, 2, 3, 4, 5, 6",
                   [v, f["start"], f["end"]])
ids = U.dept_ids(f)
roll = roll[roll["DEPT"].isin(ids)] if not roll.empty else roll
perm = T.run_query("SELECT can_edit, reason FROM FPA_LAB.ADM.V_EDIT_PERMISSION WHERE version_id = ? AND user_id = ?", [v, user])
can = bool(perm.iloc[0]["CAN_EDIT"]) if not perm.empty else False
T.kpi_tiles([{"label": "Version status", "value": status, "good": status == "OPEN"},
             {"label": "Acting user can edit", "value": "Yes" if can else "No", "delta": perm.iloc[0]["REASON"] if not perm.empty else "", "good": can},
             {"label": "Accounts x departments planned", "value": T.fmt_count(len(roll[["ACCOUNT_ID", "DEPT"]].drop_duplicates()) if not roll.empty else 0)},
             {"label": "Line items (range)", "value": T.fmt_count(roll["LINE_ITEMS"].sum() if not roll.empty else 0)}])
if roll.empty:
    T.empty_state("No plan lines for this version and range.")
    st.stop()
roll["STATEMENT_LINE"] = roll["SORT_ORDER"].map(U.line_prefix) + " " + roll["STATEMENT_LINE"]
roll["COL"] = U.period_col(roll, f)
T.card_title("%s plan by P&L line, account and department (click ▸ to open; click a department row to edit its splits)" % v)
node, col = U.explorer(roll, ["STATEMENT_LINE", "ACCOUNT", "DEPT"], "COL", "AMOUNT_USD", "pl", depth_default=0, subtotals=U.IS_SUBTOTALS)
if not node or "DEPT" not in node:
    T.note("Planning works like a planning sheet: P&L lines roll up from accounts, accounts from departments (cost centers), and each department cell "
           "from its line items (splits: positions, vendors, cloud vendor x category, programs, customer cohorts). Open a line, then an account, "
           "then click a department row to see and edit the splits behind it.")
    st.stop()
a = node["ACCOUNT"].split(" ")[0]
d = node["DEPT"]
pers = T.run_query("SELECT DISTINCT period FROM FPA_LAB.FIN.PLAN_LINE_ITEMS WHERE version_id = ? AND account_id = ? AND dept_id = ? ORDER BY 1", [v, a, d])
plist = [str(x)[:10] for x in pers["PERIOD"]] if not pers.empty else ["2027-01-01"]
dflt = col if col in plist else plist[-1]
pc = st.columns([2, 3])
per = pc[0].selectbox("Month to edit", plist, index=plist.index(dflt), key="pl_p_%s_%s" % (a, d), format_func=lambda x: pd.Timestamp(x).strftime("%b %Y"))
items = T.run_query("SELECT line_item_id, item_type, item_key, item_name, driver, qty, rate, amount_usd, updated_by FROM FPA_LAB.FIN.PLAN_LINE_ITEMS "
                    "WHERE version_id = ? AND period = ? AND account_id = ? AND dept_id = ? ORDER BY item_type, item_key", [v, per, a, d])
T.card_title("Account splits: %s · %s · %s (amount = quantity x rate)" % (node["ACCOUNT"], T.DEPT_NAMES.get(d, d) if hasattr(T, "DEPT_NAMES") else d, pd.Timestamp(per).strftime("%b %Y")))
items_k = T.to_k(items, ["RATE", "AMOUNT_USD"])      # the editor works in $K: rate is $K per unit, amount is $K
TYPE_NAMES = {"POSITION": "Position", "VENDOR": "Vendor", "CLOUD": "Cloud vendor x category", "PROGRAM": "Program", "CUSTOMER_COHORT": "Customer cohort", "OTHER": "Other"}
TYPE_CODES = {v_: k_ for k_, v_ in TYPE_NAMES.items()}
items_k["ITEM_TYPE"] = items_k["ITEM_TYPE"].map(lambda t: TYPE_NAMES.get(t, t))
ss = st.session_state
ck = "pl_%s_%s_%s" % (a, d, per)                       # this cell's working copy: Add split / Copy split change it before Save
if ss.get(ck + "_src") is None:
    ss[ck + "_src"] = items_k
    ss[ck + "_n"] = 0
work = ss[ck + "_src"]
ekey = "%s_ed%d" % (ck, ss[ck + "_n"])


def _new_id() -> str:
    import uuid
    return "PLI-N" + uuid.uuid4().hex[:10].upper()


def _calc(df: pd.DataFrame) -> pd.DataFrame:
    df = df.reset_index(drop=True).copy()
    df["AMOUNT_USD"] = (pd.to_numeric(df["QTY"], errors="coerce").fillna(0) * pd.to_numeric(df["RATE"], errors="coerce").fillna(0)).round(3)
    return df


types = list(TYPE_NAMES.values())
bc = st.columns([1.2, 1.2, 3, 1.2, 1.2])
present = [TYPE_NAMES.get(t, t) for t in items["ITEM_TYPE"].dropna().unique()]
new_type = bc[0].selectbox("New split type", present + [t for t in types if t not in present], key=ck + "_nt", disabled=not can)
if bc[1].button("➕ Add split", key=ck + "_add", disabled=not can, use_container_width=True, help="Adds a blank split of this type; fill in the name, quantity and rate, then Save."):
    cur = ss.get(ekey + "_out", work)
    drv = items.loc[items["ITEM_TYPE"] == TYPE_CODES.get(new_type, new_type), "DRIVER"]
    row = {"LINE_ITEM_ID": _new_id(), "ITEM_TYPE": new_type, "ITEM_KEY": "", "ITEM_NAME": "New %s" % new_type.lower(),
           "DRIVER": drv.iloc[0] if len(drv) else "qty x rate", "QTY": 1.0, "RATE": 0.0, "AMOUNT_USD": 0.0, "UPDATED_BY": user}
    ss[ck + "_src"] = _calc(pd.concat([cur, pd.DataFrame([row])], ignore_index=True)); ss[ck + "_n"] += 1
    st.rerun()
opts = list(range(len(work)))
pick = bc[2].selectbox("Split to copy", opts, key=ck + "_cp", disabled=not can or not opts,
                       format_func=lambda i: "%s · %s ($%sK)" % (work.iloc[i]["ITEM_NAME"], str(work.iloc[i]["ITEM_TYPE"]).lower(),
                                                                 "{:,.1f}".format(float(work.iloc[i]["AMOUNT_USD"] or 0))))
if bc[3].button("⧉ Copy split", key=ck + "_copy", disabled=not can or not opts, use_container_width=True,
                help="Duplicates the chosen split as a new line (e.g. a second hire like an existing position); edit it, then Save."):
    cur = ss.get(ekey + "_out", work)
    row = cur.iloc[[pick]].copy() if pick < len(cur) else work.iloc[[pick]].copy()
    row["LINE_ITEM_ID"] = _new_id(); row["ITEM_NAME"] = row["ITEM_NAME"].astype(str) + " (copy)"; row["UPDATED_BY"] = user
    ss[ck + "_src"] = _calc(pd.concat([cur, row], ignore_index=True)); ss[ck + "_n"] += 1
    st.rerun()
if bc[4].button("↺ Reset", key=ck + "_reset", use_container_width=True, help="Drops unsaved changes and reloads the saved splits."):
    ss[ck + "_src"] = None
    st.rerun()
ed = st.data_editor(work, hide_index=True, use_container_width=True, num_rows="dynamic" if can else "fixed",
                    disabled=not can and True or ["LINE_ITEM_ID", "AMOUNT_USD", "UPDATED_BY"],
                    column_config={"LINE_ITEM_ID": "Split ID", "ITEM_TYPE": st.column_config.SelectboxColumn("Split type", options=types),
                                   "ITEM_KEY": "Key", "ITEM_NAME": "Split", "DRIVER": "Driver",
                                   "QTY": st.column_config.NumberColumn("Quantity", format="localized"),
                                   "AMOUNT_USD": st.column_config.NumberColumn("Amount ($K)", format="localized"),
                                   "RATE": st.column_config.NumberColumn("Rate ($K per unit)", format="%.3f", step=0.001), "UPDATED_BY": "Updated by"}, key=ekey)
ss[ekey + "_out"] = ed
new_total = float((pd.to_numeric(ed["QTY"], errors="coerce").fillna(0) * pd.to_numeric(ed["RATE"], errors="coerce").fillna(0) * 1000).round(2).sum()) if not ed.empty else 0.0
cell = T.run_query("SELECT amount_usd FROM FPA_LAB.FIN.V_PLAN_ROLLUP WHERE version_id = ? AND period = ? AND account_id = ? AND dept_id = ?", [v, per, a, d])
st.caption(U.esc("Saved account x department cell: %s · splits after your edits: %s. %s" % (
    T.fmt_num(cell.iloc[0]["AMOUNT_USD"] if not cell.empty else 0, "$K", 3), T.fmt_num(new_total, "$K", 3),
    "Add a split, copy one, or edit the table, then Save." if can else "")))


def _lines(df: pd.DataFrame, fresh_ids: bool = False) -> list:
    out = df.drop(columns=["AMOUNT_USD", "UPDATED_BY"]).assign(RATE=lambda x: pd.to_numeric(x["RATE"], errors="coerce") * 1000.0,
                                                               ITEM_TYPE=lambda x: x["ITEM_TYPE"].map(lambda t: TYPE_CODES.get(t, t)))
    if fresh_ids:
        out["LINE_ITEM_ID"] = [_new_id() for _ in range(len(out))]
    return out.to_dict("records")


sc = st.columns([1, 3, 1.4])
if sc[0].button("Save splits", type="primary", key="pl_save", disabled=not can):
    r = U.write("SAVE_PLAN_LINES", {"user": user, "version": v, "period": per, "account_id": a, "dept_id": d, "lines": _lines(ed)})
    (st.success if r.get("ok") else st.error)(U.esc("Saved. New cell total %s." % T.fmt_num(r.get("total"), "$K", 3)) if r.get("ok") else r.get("reason"))
    if r.get("ok"):
        ss[ck + "_src"] = None
others = [x for x in plist if x != per]
targets = sc[1].multiselect("Copy these splits to other months", others, key=ck + "_tg", disabled=not can or not others,
                            format_func=lambda x: pd.Timestamp(x).strftime("%b %Y"), placeholder="Choose months")
if sc[2].button("Copy to months", key=ck + "_tgo", disabled=not can or not targets, use_container_width=True,
                help="Replaces the splits in each chosen month with the ones above (each gets new split IDs). Every save is logged."):
    res = [U.write("SAVE_PLAN_LINES", {"user": user, "version": v, "period": t, "account_id": a, "dept_id": d, "lines": _lines(ed, True)}) for t in targets]
    bad = [r.get("reason") for r in res if not r.get("ok")]
    if bad:
        st.error(U.esc(bad[0]))
    else:
        st.success(U.esc("Copied %d splits to %s." % (len(ed), ", ".join(pd.Timestamp(t).strftime("%b %Y") for t in targets))))
if not can:
    T.note("Read only: %s. Locked versions reject edits in the database too (the procedure checks the lock and the role, and logs the attempt)." % (perm.iloc[0]["REASON"] if not perm.empty else "no permission"))
U.comments_panel(user, v, per, a, d, "pl_cm")
