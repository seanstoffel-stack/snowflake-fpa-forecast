/* =====================================================================
   13_streamlit.sql  --  run as FPA_ADMIN, app created as FPA_APP
   The app is OWNED by FPA_APP (read-only role), so it runs with read-only
   rights even though Streamlit in Snowflake uses owner's rights.
   ===================================================================== */
USE ROLE FPA_ADMIN;
GRANT USAGE ON AGENT FPA_LAB.AI.FPA_AGENT TO ROLE FPA_APP;   -- already inherited via FPA_VIEWER; explicit for clarity
-- FPA_APP needs read on the app's source location
GRANT USAGE ON SCHEMA FPA_LAB.GIT TO ROLE FPA_APP;
GRANT READ ON GIT REPOSITORY FPA_LAB.GIT.FPA_REPO TO ROLE FPA_APP;

USE ROLE FPA_APP;
USE WAREHOUSE FPA_WH;

-- Option A (public repo): deploy straight from Git
CREATE OR REPLACE STREAMLIT FPA_LAB.APP.FPA_COPILOT_APP
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/streamlit/
  MAIN_FILE = 'fpa_app.py'
  QUERY_WAREHOUSE = FPA_WH
  TITLE = 'FP&A Copilot'
  COMMENT = 'Synthetic FP&A demo app (read-only)';

-- Option B: Snowsight > Projects > Streamlit > + Streamlit App, role FPA_APP,
--           location FPA_LAB.APP, warehouse FPA_WH; paste streamlit/fpa_app.py and environment.yml.

GRANT USAGE ON STREAMLIT FPA_LAB.APP.FPA_COPILOT_APP TO ROLE FPA_VIEWER;
USE ROLE FPA_ADMIN;
