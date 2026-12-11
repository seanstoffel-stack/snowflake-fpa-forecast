/* =====================================================================
   07_snapshot_time_travel.sql  --  run as FPA_ADMIN
   Use case: "snapshot the plan before the reforecast" (policy POL-FPA-001).
     * Zero-copy CLONE of drivers and base forecast = instant, free version.
     * TIME TRAVEL to read the drivers as they were before an UPDATE.
     * UNDROP to recover an accidentally dropped table.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.PLAN;

-- 1) Snapshot (zero-copy clones; no storage until the source changes)
CREATE OR REPLACE TABLE PLAN.DRIVERS_SNAP_2026_12_V1 CLONE PLAN.DRIVERS
  COMMENT = 'Plan v1 drivers, snapshot before December reforecast';
CREATE OR REPLACE TABLE PLAN.FORECAST_BASE_SNAP_2026_12_V1 CLONE PLAN.FORECAST_BASE;

-- 2) Reforecast: tariff notice TN-2026-031 says 35% holds through 2027, and price +3%
UPDATE PLAN.DRIVERS
   SET driver_value = 0.03, updated_by = CURRENT_USER(), updated_at = CURRENT_TIMESTAMP()
 WHERE driver_name = 'price_change';
SET reforecast_qid = LAST_QUERY_ID();

-- 3) Time travel: the value before that statement, without using the snapshot
SELECT driver_name, driver_value AS before_value
FROM PLAN.DRIVERS BEFORE (STATEMENT => $reforecast_qid)
WHERE driver_name = 'price_change';                                   -- 0
SELECT driver_name, driver_value AS now_value FROM PLAN.DRIVERS WHERE driver_name = 'price_change';  -- 0.03

-- Driver diff: current vs snapshot
SELECT c.driver_name, s.driver_value AS v1, c.driver_value AS v2
FROM PLAN.DRIVERS c JOIN PLAN.DRIVERS_SNAP_2026_12_V1 s USING (driver_name)
WHERE c.driver_value <> s.driver_value;

-- 4) Roll back to v1 from the clone (the demo keeps the base plan for later steps)
CREATE OR REPLACE TABLE PLAN.DRIVERS CLONE PLAN.DRIVERS_SNAP_2026_12_V1;
GRANT SELECT ON TABLE PLAN.DRIVERS TO ROLE FPA_VIEWER;   -- CREATE OR REPLACE drops explicit grants

-- 5) UNDROP
DROP TABLE PLAN.FORECAST_BASE_SNAP_2026_12_V1;
UNDROP TABLE PLAN.FORECAST_BASE_SNAP_2026_12_V1;
SELECT COUNT(*) FROM PLAN.FORECAST_BASE_SNAP_2026_12_V1;   -- 36

-- Whole-schema clone for a "what-if sandbox" (also zero-copy). Drop when done.
-- CREATE SCHEMA FPA_LAB.PLAN_SANDBOX CLONE FPA_LAB.PLAN;
