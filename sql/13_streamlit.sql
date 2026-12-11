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
  RUNTIME_NAME = 'SYSTEM$WAREHOUSE_RUNTIME'   -- pinned: the container runtime needs a compute pool and a
                                              -- pyproject.toml/artifact repository; the warehouse runtime needs neither
  TITLE = 'FP&A Copilot'
  COMMENT = 'Synthetic FP&A demo app (read-only)';

-- Packages come from streamlit/environment.yml (warehouse runtime, Snowflake Anaconda channel).
-- streamlit/pyproject.toml is only read if the app is moved to the container runtime.
-- If the app does not start on first open, open it once in Snowsight as FPA_APP (the owner), or run:
--   ALTER STREAMLIT FPA_LAB.APP.FPA_COPILOT_APP ADD LIVE VERSION FROM LAST;

-- Option B: Snowsight > Projects > Streamlit > + Streamlit App, role FPA_APP,
--           location FPA_LAB.APP, warehouse FPA_WH; add streamlit/fpa_app.py, theme.py, fpa_data.py, environment.yml (and ops_pages/ if present).

GRANT USAGE ON STREAMLIT FPA_LAB.APP.FPA_COPILOT_APP TO ROLE FPA_VIEWER;
USE ROLE FPA_ADMIN;
