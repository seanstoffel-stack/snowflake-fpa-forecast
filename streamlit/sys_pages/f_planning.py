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
per = pc[0].selectbox("Month to edit", plist, index=plist.index(dflt), key="pl_p_%s_%s" % (a, d))
items = T.run_query("SELECT line_item_id, item_type, item_key, item_name, driver, qty, rate, amount_usd, updated_by FROM FPA_LAB.FIN.PLAN_LINE_ITEMS "
                    "WHERE version_id = ? AND period = ? AND account_id = ? AND dept_id = ? ORDER BY item_type, item_key", [v, per, a, d])
T.card_title("Account splits: %s · %s · %s (amount = quantity x rate)" % (node["ACCOUNT"], T.DEPT_NAMES.get(d, d) if hasattr(T, "DEPT_NAMES") else d, per[:7]))
items_k = T.to_k(items, ["RATE", "AMOUNT_USD"])      # the editor works in $K: rate is $K per unit, amount is $K
ed = st.data_editor(items_k, hide_index=True, use_container_width=True, num_rows="dynamic" if can else "fixed",
                    disabled=not can and True or ["LINE_ITEM_ID", "AMOUNT_USD", "UPDATED_BY"],
                    column_config={"LINE_ITEM_ID": "Split ID", "ITEM_TYPE": "Split type", "ITEM_KEY": "Key", "ITEM_NAME": "Split", "DRIVER": "Driver",
                                   "QTY": st.column_config.NumberColumn("Quantity", format="localized"),
                                   "AMOUNT_USD": st.column_config.NumberColumn("Amount ($K)", format="localized"),
                                   "RATE": st.column_config.NumberColumn("Rate ($K per unit)", format="%.3f", step=0.001), "UPDATED_BY": "Updated by"}, key="pl_ed_%s_%s_%s" % (a, d, per))
new_total = float((pd.to_numeric(ed["QTY"], errors="coerce").fillna(0) * pd.to_numeric(ed["RATE"], errors="coerce").fillna(0) * 1000).round(2).sum()) if not ed.empty else 0.0
cell = T.run_query("SELECT amount_usd FROM FPA_LAB.FIN.V_PLAN_ROLLUP WHERE version_id = ? AND period = ? AND account_id = ? AND dept_id = ?", [v, per, a, d])
st.caption(U.esc("Saved account x department cell: %s · splits after your edits: %s. %s" % (
    T.fmt_num(cell.iloc[0]["AMOUNT_USD"] if not cell.empty else 0, "$K", 3), T.fmt_num(new_total, "$K", 3),
    "Add a row to add a split." if can else "")))
if st.button("Save splits", type="primary", key="pl_save", disabled=not can):
    r = U.write("SAVE_PLAN_LINES", {"user": user, "version": v, "period": per, "account_id": a, "dept_id": d, "lines": ed.drop(columns=["AMOUNT_USD", "UPDATED_BY"]).assign(RATE=lambda d: pd.to_numeric(d["RATE"], errors="coerce") * 1000.0).to_dict("records")})
    (st.success if r.get("ok") else st.error)(U.esc("Saved. New cell total %s." % T.fmt_num(r.get("total"), "$K", 3)) if r.get("ok") else r.get("reason"))
if not can:
    T.note("Read only: %s. Locked versions reject edits in the database too (the procedure checks the lock and the role, and logs the attempt)." % (perm.iloc[0]["REASON"] if not perm.empty else "no permission"))
U.comments_panel(user, v, per, a, d, "pl_cm")
