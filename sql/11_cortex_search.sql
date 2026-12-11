/* =====================================================================
   11_cortex_search.sql  --  run as FPA_ADMIN
   Cortex Search over synthetic pricing policies, capacity contract terms,
   consumption-optimization notes and FP&A policies,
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
  COMMENT = 'Pricing, contract-term, consumption and FP&A documents (fictional company, synthetic)'
AS
  SELECT doc_id, doc_type, title, published_date, body FROM FPA_LAB.AI.FPA_DOCUMENTS;

-- -> CAP-001 (rollover only on renewal of equal or larger commitment)
SELECT PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'FPA_LAB.AI.FPA_DOC_SEARCH',
  '{"query": "what happens to unused prepaid capacity at the end of the contract", "columns": ["doc_id","title"], "limit": 3}'
))['results'] AS results;

-- -> CON-OPT-001 / CON-OPT-002 (optimization), consumption notes only
SELECT PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'FPA_LAB.AI.FPA_DOC_SEARCH',
  '{"query": "why did compute consumption drop in the second half", "columns": ["doc_id","title"], "filter": {"@eq": {"doc_type": "CONSUMPTION_NOTE"}}, "limit": 3}'
))['results'] AS results;

GRANT USAGE ON CORTEX SEARCH SERVICE FPA_LAB.AI.FPA_DOC_SEARCH TO ROLE FPA_VIEWER;
