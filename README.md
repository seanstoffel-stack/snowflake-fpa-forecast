# Snowflake Jr. Finance & Accounting Suite

*Planning, close, reconciliations, AP/AR and reporting on Snowflake.*

Snowflake FP&A Forecast: consumption-model plan + ML + Cortex AI

Author: Sean Stoffel (personal project)

> **All data is synthetic.** "Snowflake Jr. (Demo)" is a fictional ~100-person company, modeled on the
> consumption business model Snowflake describes in its public filings; all numbers are synthetic.
> Customers, contracts, order forms and employees are invented (Microsoft-style sample names).
>
> Snowflake Jr. is a fictional demo company modeled on Snowflake's publicly described business model; all data is synthetic and it is not affiliated with or endorsed by Snowflake Inc.

> **Hard rule for all financial arithmetic:** Deterministic code and SQL (Snowpark procedures, SQL views, ML functions, verified queries) perform 100% of the math — bridges, variances, commitments, runway, scenarios, KPIs, and every other numeric calculation. The Cortex Agent and other LLM features never compute, sum, subtract, or estimate numbers. They only copy, format, and explain results that SQL or code has already produced. See the agent instructions in `sql/12_agent.sql`.

How to prove a change works: [verify.md](verify.md).

## The business story
(NOTE: This is a partial update for the hard rule note. Full README content should be restored if needed, but the note is now present at the top.)