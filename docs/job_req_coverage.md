# Job requirement coverage: Senior Manager, Finance Applications

Each responsibility and system in the posting, mapped to the part of the app that demonstrates it. Everything runs on Snowflake
(Streamlit in Snowflake, Cortex Agents and AI functions, Snowpark, governance). All data is synthetic.

| Posting requirement | Where it is in the app | Snowflake objects |
|---|---|---|
| Workday Financials ERP: subledgers, extracts | Accounting: journal entries, AP/P2P, AR/collections, subledgers (Workday-style extracts) | OPS.*, ACCT.GL_DETAIL, ACCT.JE_HEADER |
| AI/agentic products for close | Accounting > Close & controls (close calendar, AI review notes) | OPS.V_CLOSE_STATUS, CTRL.* |
| AI for reconciliations | Accounting > Reconciliations (auto-match + AI exception explanations); intercompany | OPS.RECON_EXCEPTIONS, OPS.V_INTERCOMPANY_RECON |
| AI for journal entries | Journal entries: manual JE approval queue, SoD-checked approval, auto-reversals; AI-proposed accrual JEs | ACCT.JE_*, OPS.JE_PROPOSED, ADM.SP_APP_WRITE |
| AI for AP | Payables & P2P: 3-way match, duplicates, GRNI accruals, document extraction tie-out | OPS.V_AP_* |
| AI for collections | Collections & revenue: aging, priority score, AI dunning drafts (draft only) | OPS.V_COLLECTIONS_PRIORITY, OPS.DUNNING_DRAFTS |
| Revenue | Rev rec: consumption revenue, deferred revenue and RPO rollforward tied to GL | ACCT.DEFERRED_REVENUE_ROLLFORWARD |
| Forecasting on Cortex | Budget cases & forecasts, Scenarios, ML forecast & anomalies, Ask the agent | ML.*, PLAN.*, Cortex Agent + semantic view |
| Snowflake on Snowflake (Streamlit) | The whole app: Reporting / Finance / Accounting / Admin | APP.FPA_COPILOT_APP |
| SOX, ITGCs, SoD | Admin > Users, roles & SOX: SoD matrix and conflict check, access review, ITGC evidence, audit log | ADM.V_SOD_CONFLICTS, ADM.ITGC_CONTROLS, ADM.AUDIT_LOG, CTRL.* |
| Security and access | Row access and masking policies, role mapping app role → Snowflake role | CORE.RAP_REGION, CORE.MP_COMPENSATION, ADM.APP_ROLES |
| O2C | Collections, billing, deferred revenue, indirect tax | OPS.AR_*, ACCT.INDIRECT_TAX |
| P2P | Payables & P2P, process mining bottlenecks | OPS.P2P_EVENT_LOG, OPS.V_P2P_BOTTLENECKS |
| R2R | GL detail drill-down, JEs, close, reconciliations, consolidation, leases, prepaids, fixed assets | ACCT.*, FIN.FIXED_ASSETS |
| FP&A | Statements explorer (expand/collapse + drill), line-item planning with writeback and version locks, headcount detail, cloud spend, assumptions library, comments with @mentions | FIN.*, ADM.VERSIONS, ADM.COMMENTS |
| Discovery with Accounting, FP&A, Treasury, Tax, Procurement | Treasury (cash by bank/entity, 13-week forecast, FX, investments); Tax (provision, indirect tax by jurisdiction); Procurement (POs, vendors) | ACCT.BANK_*, ACCT.CASH_FORECAST_13W, ACCT.INDIRECT_TAX |
| KPIs: cycle time, automation rate, adoption, accuracy, control effectiveness | Close KPIs (days to close), recon auto-match rate, P2P cycle time, control pass rate, agent accuracy test (live-test/checklist.md) | OPS.V_CLOSE_KPIS, OPS.V_P2P_KPIS, CTRL.V_CONTROL_STATUS |
| Vendor management | Vendors and POs in P2P; cloud vendor commitments | OPS.VENDORS, FIN.CLOUD_COMMITMENTS |
| Process mining and RPA (bonus) | P2P event log and bottleneck analysis | OPS.P2P_EVENT_LOG |
| Master data and change management | Admin > Master data (CoA, departments, cost centers, entities), version management with audit log, Git-deployed code with change log | ADM.*, CTRL.CHANGE_LOG, GIT.FPA_REPO |
