"""Finance > Assumptions: the planning assumptions library (category, value, owner, source, effective date)."""
import streamlit as st
import theme as T
import sys_ui as U

U.filter_bar("Finance", "Assumptions", show_compare=False)
a = T.run_query("SELECT a.assumption_id, a.category, a.name, a.value, a.unit, a.owner, a.source, a.version_id, a.effective_from, a.last_reviewed, u.display_name AS owner_name FROM FPA_LAB.FIN.ASSUMPTIONS a LEFT JOIN FPA_LAB.ADM.APP_USERS u ON u.user_id = a.owner ORDER BY category, name")
cat = st.multiselect("Category", sorted(a["CATEGORY"].unique()) if not a.empty else [], key="as_cat")
U.table(a[a["CATEGORY"].isin(cat)] if cat else a, hide_index=True, use_container_width=True, height=480)
T.note("Planning assumptions used by the forecast and the workforce plan: merit, benefits load, hiring, and the other drivers. Filter by category. This list is separate from the fixed-asset register.")
