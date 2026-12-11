/* =====================================================================
   01_schemas_and_grants.sql  --  run as FPA_ADMIN
   Schemas by layer and least-privilege grants.
     RAW   landing tables loaded by COPY INTO          (admin only)
     CORE  conformed facts/dims, governed roster       (admin; viewer via secure views)
     PLAN  drivers, budget, forecast outputs, snapshots(admin writes; viewer reads)
     ML    forecast / anomaly models and outputs       (admin writes; viewer reads)
     AI    Cortex outputs, docs, search, semantic view, agent
     APP   Streamlit app (owned by FPA_APP)
     GIT   Git repository clone
   FPA_VIEWER gets SELECT only, never INSERT/UPDATE/DELETE, and no RAW access.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

CREATE SCHEMA IF NOT EXISTS RAW  WITH MANAGED ACCESS COMMENT = 'Landing (synthetic)';
CREATE SCHEMA IF NOT EXISTS CORE WITH MANAGED ACCESS COMMENT = 'Conformed model';
CREATE SCHEMA IF NOT EXISTS PLAN WITH MANAGED ACCESS COMMENT = 'Drivers, budget, forecast';
CREATE SCHEMA IF NOT EXISTS ML   WITH MANAGED ACCESS COMMENT = 'Snowflake ML functions';
CREATE SCHEMA IF NOT EXISTS AI   WITH MANAGED ACCESS COMMENT = 'Cortex AI objects';
CREATE SCHEMA IF NOT EXISTS APP  WITH MANAGED ACCESS COMMENT = 'Streamlit';
CREATE SCHEMA IF NOT EXISTS GIT  WITH MANAGED ACCESS COMMENT = 'Git repository clone';

-- usage
GRANT USAGE ON DATABASE FPA_LAB TO ROLE FPA_VIEWER;
GRANT USAGE ON DATABASE FPA_LAB TO ROLE FPA_EMEA_OWNER;
GRANT USAGE ON SCHEMA FPA_LAB.CORE TO ROLE FPA_VIEWER;
GRANT USAGE ON SCHEMA FPA_LAB.PLAN TO ROLE FPA_VIEWER;
GRANT USAGE ON SCHEMA FPA_LAB.ML   TO ROLE FPA_VIEWER;
GRANT USAGE ON SCHEMA FPA_LAB.AI   TO ROLE FPA_VIEWER;
GRANT USAGE ON SCHEMA FPA_LAB.APP  TO ROLE FPA_VIEWER;
GRANT USAGE ON SCHEMA FPA_LAB.CORE TO ROLE FPA_EMEA_OWNER;

-- read-only on the governed layers (current + future). RAW is deliberately excluded.
GRANT SELECT ON FUTURE TABLES         IN SCHEMA FPA_LAB.PLAN TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE VIEWS          IN SCHEMA FPA_LAB.PLAN TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE TABLES         IN SCHEMA FPA_LAB.ML   TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE VIEWS          IN SCHEMA FPA_LAB.ML   TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE TABLES         IN SCHEMA FPA_LAB.AI   TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE VIEWS          IN SCHEMA FPA_LAB.AI   TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE DYNAMIC TABLES IN SCHEMA FPA_LAB.CORE TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE VIEWS          IN SCHEMA FPA_LAB.CORE TO ROLE FPA_VIEWER;   -- secure views only are created in CORE
-- CORE base tables are granted one by one in 03/05 (the roster table is NOT granted directly).

-- FPA_APP may create the Streamlit app in APP and nothing else
GRANT CREATE STREAMLIT ON SCHEMA FPA_LAB.APP TO ROLE FPA_APP;

-- Explicitly no write privileges for FPA_VIEWER / FPA_APP anywhere. Check with:
SHOW GRANTS TO ROLE FPA_VIEWER;
SHOW GRANTS TO ROLE FPA_APP;
