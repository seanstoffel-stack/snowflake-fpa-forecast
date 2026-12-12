"""Admin > Master data: chart of accounts, department and cost-center hierarchy, entities (attributes drive the filter bar)."""
import streamlit as st
import theme as T
import sys_ui as U

T.page_header("Master data", "Admin", "Chart of accounts · departments · cost centers · entities")
t = st.tabs(["Chart of accounts", "Departments", "Cost centers", "Entities"])
for tab, (sql, note) in zip(t, [("SELECT * FROM FPA_LAB.ADM.ACCOUNTS ORDER BY sort_order, account_id", "Type, normal balance, statement mapping, non-GAAP exclusion and SOX scope per account."),
                                ("SELECT * FROM FPA_LAB.ADM.DEPARTMENTS ORDER BY sort_order", "Department group, external rollup (COGS / S&M / R&D / G&A) and VP owner feed the global filter bar."),
                                ("SELECT * FROM FPA_LAB.ADM.COST_CENTERS ORDER BY cost_center", "Cost center = department x region, mapped to a legal entity."),
                                ("SELECT * FROM FPA_LAB.ADM.ENTITIES ORDER BY entity_id", "Legal entities, functional currency and consolidation parent.")]):
    with tab:
        df = T.run_query(sql)
        T.note(note + " Changes go through the change log; master data is maintained by FINANCE_ADMIN.")
        st.dataframe(df, hide_index=True, use_container_width=True, height=520)
