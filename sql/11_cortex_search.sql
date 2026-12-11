/* =====================================================================
   11_cortex_search.sql  --  run as FPA_ADMIN
   Cortex Search over synthetic tariff notices and pricing / FP&A policies,
   so the agent cites a document instead of guessing.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.AI;

CREATE OR REPLACE CORTEX SEARCH SERVICE FPA_LAB.AI.FPA_DOC_SEARCH
  ON body
  ATTRIBUTES doc_type, title
  WAREHOUSE = FPA_WH
  TARGET_LAG = '7 days'
  EMBEDDING_MODEL = 'snowflake-arctic-embed-l-v2.0'
  COMMENT = 'Tariff notices (synthetic) and pricing / FP&A policies (fictional company)'
AS
  SELECT doc_id, doc_type, title, published_date, body FROM FPA_LAB.AI.FPA_DOCUMENTS;

-- -> TN-2026-031 (35% from July 2026)
SELECT PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'FPA_LAB.AI.FPA_DOC_SEARCH',
  '{"query": "current duty rate on edge computing units and how long it lasts", "columns": ["doc_id","title"], "limit": 3}'
))['results'] AS results;

-- -> POL-PRC-003 (tariff surcharge), policies only
SELECT PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'FPA_LAB.AI.FPA_DOC_SEARCH',
  '{"query": "can sales pass the tariff on to customers", "columns": ["doc_id","title"], "filter": {"@eq": {"doc_type": "POLICY"}}, "limit": 3}'
))['results'] AS results;

GRANT USAGE ON CORTEX SEARCH SERVICE FPA_LAB.AI.FPA_DOC_SEARCH TO ROLE FPA_VIEWER;
