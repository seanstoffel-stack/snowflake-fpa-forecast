/* =====================================================================
   11b_account_search.sql  --  run as FPA_ADMIN, before sql/10_semantic_view.sql
   Cortex Search service over the chart-of-accounts names (43 values). The semantic view
   attaches it to acct.account_name and avar.account_name (WITH CORTEX SEARCH SERVICE), so
   Cortex Analyst matches loose wording ("hosting", "stock comp") to the exact account name.
   Snowflake guidance: use a search service on high-cardinality text columns (more than about
   10 distinct values), sample values on low-cardinality ones.
   https://docs.snowflake.com/en/user-guide/views-semantic/best-practices-modeling
   https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst/cortex-analyst-search-integration
   Read-only for every consumer: FPA_VIEWER gets USAGE only.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.AI;

CREATE OR REPLACE CORTEX SEARCH SERVICE FPA_LAB.AI.FPA_ACCOUNT_NAME_SEARCH
  ON account_name
  ATTRIBUTES account_type
  WAREHOUSE = FPA_WH
  TARGET_LAG = '1 day'
  EMBEDDING_MODEL = 'snowflake-arctic-embed-l-v2.0'
  COMMENT = 'Account-name lookup for Cortex Analyst literal matching (fictional chart of accounts, synthetic)'
AS
  SELECT account_id, account_name, account_type FROM FPA_LAB.ADM.ACCOUNTS;

GRANT USAGE ON CORTEX SEARCH SERVICE FPA_LAB.AI.FPA_ACCOUNT_NAME_SEARCH TO ROLE FPA_VIEWER;

-- Smoke test (read only): expect account 6050 "Stock-based compensation-related charges" first
SELECT PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'FPA_LAB.AI.FPA_ACCOUNT_NAME_SEARCH',
  '{"query": "stock comp", "columns": ["account_id", "account_name"], "limit": 3}'
))['results'] AS results;
