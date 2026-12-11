# Security

This is a public demo built on **synthetic data**. The company ("Snowflake Jr. (Demo)"), its customers,
contracts, order forms, employees and salaries are all fictional. Names follow Microsoft-style sample
names (Contoso, Fabrikam, Northwind, ...). The business model is modeled on the consumption model
Snowflake describes in its public filings; no Snowflake or customer data is used, and all numbers are synthetic.

Snowflake Jr. is a fictional demo company modeled on Snowflake's publicly described business model; all data is synthetic and it is not affiliated with or endorsed by Snowflake Inc.

## What is never in this repo
- Account identifiers, account URLs, usernames, emails, phone numbers, addresses.
- Passwords, tokens, keys, PATs or connection files (`.gitignore` blocks the common ones).
- Real company, customer or employee data.

Checks run before every push: `gitleaks detect --no-banner` (clean) and a grep for identifier patterns.

## Snowflake controls in the build
| Control | Where |
|---|---|
| ACCOUNTADMIN used in **one** file only (`sql/00_bootstrap_accountadmin.sql`) | 00 |
| Dedicated builder role `FPA_ADMIN`; read-only `FPA_VIEWER`; app owner `FPA_APP` (read-only) | 00, 01 |
| Managed-access schemas; RAW layer not visible to viewers | 01 |
| Viewer has SELECT/USAGE only, no INSERT/UPDATE/DELETE anywhere | 01–13 |
| Masking policy on compensation, row access policy by region, secure views | 05 |
| Snowpark procedures are read-only and `EXECUTE AS CALLER`; inputs are numeric and clamped | 06 |
| AI outputs stored separately with model + timestamp + `PENDING_REVIEW`; facts never overwritten | 09 |
| Agent tools are read-only (Analyst, Search, a read-only procedure) | 12 |
| Streamlit app owned by read-only `FPA_APP`; bind parameters only; no `unsafe_allow_html`; `$` escaped; guest sees no internal error text | 13, `streamlit/fpa_app.py` |
| X-Small warehouse, 60 s auto-suspend, 10-minute statement timeout, resource monitor with a 10-credit monthly hard stop | 00 |
| Tasks left suspended; teardown script stops every serverless feature | 04, 99 |

**Known limits.** Resource monitors cap warehouse credits only. Cortex AI functions, Cortex Search
serving, Cortex Agents and ML functions bill separately; watch them in Snowsight (Admin › Cost management)
or with a Snowflake Budget. `SNOWFLAKE.CORTEX_USER` is granted to `PUBLIC` by default; `00` shows the
optional revoke.

**Guest access.** Prefer a screen-share demo. If a login is needed, use the commented time-boxed
`FPA_GUEST` template in `00` (viewer role only, expires in 7 days, password set in Snowsight, MFA).

## Reporting
Open a GitHub issue without sensitive details, or contact the repository owner through GitHub.
