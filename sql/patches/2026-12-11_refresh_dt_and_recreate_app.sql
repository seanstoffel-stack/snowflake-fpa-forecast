/* =====================================================================
   Live fix for an account that was already built from commits before this one.
   (a) CORE.DT_PNL_MONTHLY was refreshed before the January 2027 MERGE finished, so it lacked Jan 2027;
       AI.VARIANCE_FY2027 / AI.VARIANCE_COMMENTARY were built from that stale table.
   (b) The Streamlit app is recreated on the warehouse runtime.
   Run the blocks in order, each with the role shown.
   ===================================================================== */

-- Block 1 (FPA_ADMIN): refresh the dynamic table and confirm
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;
SELECT COUNT(DISTINCT period) AS periods FROM CORE.FCT_GL_ACTUALS;          -- 48
ALTER DYNAMIC TABLE CORE.DT_PNL_MONTHLY REFRESH;
SELECT ROUND(SUM(actual_usd), 2) AS fy2027_actual_revenue                   -- 48329344.52
FROM CORE.DT_PNL_MONTHLY WHERE fiscal_year = 2027 AND account_type = 'REVENUE';

-- Block 2 (FPA_ADMIN): rebuild the variance table that was materialized from the stale dynamic table
CREATE OR REPLACE TABLE AI.VARIANCE_FY2027 AS
SELECT pnl_line, account_type,
       ROUND(SUM(actual_usd), 2) AS actual_usd,
       ROUND(SUM(budget_usd), 2) AS budget_usd,
       ROUND(SUM(actual_usd) - SUM(budget_usd), 2) AS variance_usd,
       ROUND((SUM(actual_usd) - SUM(budget_usd)) / NULLIF(SUM(budget_usd), 0), 4) AS variance_pct
FROM FPA_LAB.CORE.DT_PNL_MONTHLY
WHERE fiscal_year = 2027
GROUP BY pnl_line, account_type;
GRANT SELECT ON TABLE AI.VARIANCE_FY2027 TO ROLE FPA_VIEWER;
SELECT * FROM AI.VARIANCE_FY2027 ORDER BY ABS(variance_usd) DESC;
-- Then re-run section "2) AI_COMPLETE" of sql/09 (CREATE OR REPLACE TABLE AI.VARIANCE_COMMENTARY ...; SET llm_model first)
-- so the commentary reflects the corrected variances. Re-run its GRANT if sql/09 has one.

-- Block 3 (FPA_ADMIN): re-run the verify. Expected: every row PASS
-- Run the whole of sql/14_verify.sql (its first statement is now the dynamic-table refresh).

-- Block 4 (FPA_ADMIN): pull the new commit into the Git repository object
USE ROLE FPA_ADMIN;
ALTER GIT REPOSITORY FPA_LAB.GIT.FPA_REPO FETCH;

-- Block 5 (FPA_APP): recreate the app on the warehouse runtime
USE ROLE FPA_APP;
USE WAREHOUSE FPA_WH;
DROP STREAMLIT IF EXISTS FPA_LAB.APP.FPA_COPILOT_APP;
CREATE STREAMLIT FPA_LAB.APP.FPA_COPILOT_APP
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/streamlit/
  MAIN_FILE = 'fpa_app.py'
  QUERY_WAREHOUSE = FPA_WH
  RUNTIME_NAME = 'SYSTEM$WAREHOUSE_RUNTIME'
  TITLE = 'FP&A Copilot'
  COMMENT = 'Synthetic FP&A demo app (read-only)';
ALTER STREAMLIT FPA_LAB.APP.FPA_COPILOT_APP ADD LIVE VERSION FROM LAST;
GRANT USAGE ON STREAMLIT FPA_LAB.APP.FPA_COPILOT_APP TO ROLE FPA_VIEWER;
SHOW STREAMLITS IN SCHEMA FPA_LAB.APP;
USE ROLE FPA_ADMIN;
