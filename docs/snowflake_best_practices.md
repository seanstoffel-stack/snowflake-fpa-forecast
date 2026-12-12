# Snowflake best-practice pass (file 37)

Each item below is checked against Snowflake's own published guidance. Figures are unchanged: the 15 verified queries, every metric and the budget-case view are the same as before.

| Area | Snowflake guidance | What this build does |
| --- | --- | --- |
| Descriptions | Every table and column gets a clear business description ([modeling best practices](https://docs.snowflake.com/en/user-guide/views-semantic/best-practices-modeling)) | Every fact now has a description, including credits, storage, active customers, NRR and $1M customers |
| Synonyms | Avoid them unless the term is industry-specific, an abbreviation or a legacy name (same page) | Generic synonyms removed (month, year, quarter, financials, metrics ...); finance terms kept (P&L, bridge, add-backs, RPO, NRR, FY) |
| Relationships | Analyst joins only along relationships you define (same page) | `avar (account_id) REFERENCES acct`: account variances can be filtered by the account's non-GAAP tags |
| Filters | Define reusable filters (`LABELS = (FILTER)`, GA May 2026) ([filters](https://docs.snowflake.com/en/user-guide/views-semantic/filters)) | is_actual, is_base_budget, is_latest_forecast, is_operating_line, is_non_gaap_adjustment |
| Sample values | Sample values on low-cardinality columns; `IS_ENUM` when the list is complete ([SQL guide](https://docs.snowflake.com/en/user-guide/views-semantic/sql)) | Coded dimensions carry their values; versions, basis, line group, adjustment type, reconciliation measure and cloud vendor are enums |
| Cortex Search | Search service on high-cardinality text columns (more than about 10 values) ([modeling best practices](https://docs.snowflake.com/en/user-guide/views-semantic/best-practices-modeling)) | `FPA_ACCOUNT_NAME_SEARCH` on the 43 account names (`sql/11b`), attached to both account_name dimensions |
| Custom instructions | Keep SQL generation rules apart from question categorization ([custom instructions](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst/custom-instructions)) | AI_SQL_GENERATION keeps the fiscal calendar and version rules; new AI_QUESTION_CATEGORIZATION sets scope, defaults that never need a clarifying question, and what to decline |
| Verified queries | Logical names, `__table` form, onboarding questions ([VQR](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst/verified-query-repository)) | 15 VQs on logical names; budget cases and cloud spend added as onboarding questions (4 in total) |
| Agent instructions | Orchestration = what to do and which tool; response = format and tone; don't mix them ([agent best practices](https://www.snowflake.com/en/developers/guides/best-practices-to-building-cortex-agents/)) | Orchestration opens with role, users, scope and tool selection, then the data and workflow rules; response holds style and format only |
| Tool descriptions | What it does + data + when to use + when not to use (same guide) | All three tools rewritten in that shape |
| SQL style | Avoid `SELECT *`; name the columns you need ([performance guide](https://www.snowflake.com/en/developers/guides/performance/)) | Removed from the semantic-view file; app pages still use it (next step) |
| Warehouse | Small warehouse, short auto-suspend ([warehouse considerations](https://docs.snowflake.com/en/user-guide/warehouses-considerations)) | XSMALL, AUTO_SUSPEND 60 s, statement timeout 600 s, resource monitor |

Next, run live in Snowsight: Cortex Analyst evaluations against the verified queries ([evaluations](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst-evaluations)), then review the generated suggestions and copy any you accept back into `sql/10` (a later SQL re-create overwrites edits made in the UI).
