"""Admin > Master data: chart of accounts (account type, favorable direction and the non-GAAP tags are account attributes),
department and cost-center hierarchy, entities (attributes drive the filter bar)."""
import streamlit as st
import theme as T
import sys_ui as U

T.page_header("Master data", "Admin", "Chart of accounts · departments · cost centers · entities")
user = U.acting_user()
t = st.tabs(["Chart of accounts", "Departments", "Cost centers", "Entities"])

with t[0]:
    T.note("Account type drives direction: it sets the normal balance and favorable_when (revenue above plan is favorable, expense above plan is unfavorable) "
           "for every variance in the app, the verified queries and the agent. Non-GAAP adjustment and category are tags on the account: they build the non-GAAP "
           "basis and the GAAP to non-GAAP bridge. Edits are made by FINANCE_ADMIN and are audited.")
    df = T.run_query("SELECT account_id, account_name, account_type, normal_balance, favorable_when AS favorable_when, statement, statement_line, "
                     "non_gaap_adjustment, non_gaap_category, sox_in_scope, owner FROM FPA_LAB.ADM.V_ACCOUNT_ATTR ORDER BY sort_order, account_id")
    U.table(df, hide_index=True, use_container_width=True, height=520)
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
        typ = c1.selectbox("Account type", types, index=types.index(cur["ACCOUNT_TYPE"]) if cur["ACCOUNT_TYPE"] in types else 0, key="md_type")
        adj = c2.selectbox("Non-GAAP adjustment", ["N", "Y"], index=1 if cur["NON_GAAP_ADJUSTMENT"] == "Y" else 0, key="md_adj")
        cat = c3.selectbox("Non-GAAP category", ["(none)"] + cats, index=(cats.index(cur["NON_GAAP_CATEGORY"]) + 1) if cur["NON_GAAP_CATEGORY"] in cats else 0,
                           key="md_cat", disabled=adj == "N")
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
