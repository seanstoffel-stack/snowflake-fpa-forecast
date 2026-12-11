/* =====================================================================
   04_monthly_refresh.sql  --  run as FPA_ADMIN
   Month-end actuals refresh, two patterns:
     1) STREAM on RAW.GL_ACTUALS + TASK that MERGEs new rows into
        CORE.FCT_GL_ACTUALS (idempotent: re-loading a month updates it).
     2) DYNAMIC TABLE CORE.DT_PNL_MONTHLY: actual vs budget P&L by month
        and line, kept fresh declaratively.
   Then the December FY2027 close "arrives" (data/incoming/) and flows through.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

CREATE OR REPLACE STREAM RAW.GL_ACTUALS_STREAM ON TABLE RAW.GL_ACTUALS APPEND_ONLY = TRUE
  COMMENT = 'New GL rows landed by COPY INTO';

CREATE OR REPLACE TASK RAW.T_MERGE_GL_ACTUALS
  WAREHOUSE = FPA_WH
  SCHEDULE = 'USING CRON 0 6 3 * * America/Los_Angeles'   -- 6 AM on business day ~3 each month
  COMMENT = 'Merge newly landed GL actuals into CORE'
  WHEN SYSTEM$STREAM_HAS_DATA('FPA_LAB.RAW.GL_ACTUALS_STREAM')
AS
  MERGE INTO CORE.FCT_GL_ACTUALS t
  USING (SELECT period, account_id, dept_id, amount_usd, _loaded_at
         FROM RAW.GL_ACTUALS_STREAM
         QUALIFY ROW_NUMBER() OVER (PARTITION BY period, account_id, dept_id ORDER BY _loaded_at DESC) = 1) s
    ON t.period = s.period AND t.account_id = s.account_id AND t.dept_id = s.dept_id
  WHEN MATCHED THEN UPDATE SET amount_usd = s.amount_usd, loaded_at = s._loaded_at
  WHEN NOT MATCHED THEN INSERT (period, account_id, dept_id, amount_usd, loaded_at)
                         VALUES (s.period, s.account_id, s.dept_id, s.amount_usd, s._loaded_at);
-- Tasks are created suspended. We run it on demand below and leave it suspended to save credits.
-- To schedule for real: ALTER TASK RAW.T_MERGE_GL_ACTUALS RESUME;

CREATE OR REPLACE DYNAMIC TABLE CORE.DT_PNL_MONTHLY
  TARGET_LAG = '1 day'
  WAREHOUSE = FPA_WH
  REFRESH_MODE = AUTO
  COMMENT = 'Actual vs budget P&L by month and line (dynamic table)'
AS
SELECT f.period, YEAR(DATEADD(month, 11, f.period)) AS fiscal_year, a.pnl_line, a.account_type, f.dept_id,
       SUM(IFF(f.version = 'ACTUAL', f.amount_usd, 0))      AS actual_usd,
       SUM(IFF(f.version = 'BUDGET_FY2027', f.amount_usd, 0)) AS budget_usd
FROM (
  SELECT period, account_id, dept_id, amount_usd, 'ACTUAL' AS version FROM CORE.FCT_GL_ACTUALS
  UNION ALL
  SELECT period, account_id, dept_id, amount_usd, 'BUDGET_FY2027' FROM CORE.FCT_BUDGET
) f
JOIN CORE.DIM_ACCOUNT a ON a.account_id = f.account_id
GROUP BY ALL;

-- ---------------- December close arrives ----------------
-- Option A (public repo):
COPY FILES INTO @FPA_LAB.RAW.LANDING/incoming/
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/incoming/;
-- Option B: upload data/incoming/gl_actuals_2027_01.csv to @FPA_LAB.RAW.LANDING/incoming/ in Snowsight.

COPY INTO RAW.GL_ACTUALS (period, account_id, dept_id, amount_usd, _source_file)
  FROM (SELECT $1, $2, $3, $4, METADATA$FILENAME FROM @FPA_LAB.RAW.LANDING/incoming/)
  FILES = ('gl_actuals_2027_01.csv') ON_ERROR = ABORT_STATEMENT;

SELECT SYSTEM$STREAM_HAS_DATA('FPA_LAB.RAW.GL_ACTUALS_STREAM') AS has_new_rows;   -- TRUE
EXECUTE TASK RAW.T_MERGE_GL_ACTUALS;
-- EXECUTE TASK returns immediately; the MERGE runs asynchronously. Refreshing the dynamic table before the MERGE
-- commits would leave January 2027 out of it, so wait for the new month, then refresh (up to ~3 minutes).
EXECUTE IMMEDIATE $$
DECLARE
  n_periods INT DEFAULT 0;
  tries INT DEFAULT 0;
BEGIN
  WHILE (tries < 36) DO
    SELECT COUNT(DISTINCT period) INTO :n_periods FROM FPA_LAB.CORE.FCT_GL_ACTUALS;
    IF (n_periods >= 48) THEN
      BREAK;
    END IF;
    CALL SYSTEM$WAIT(5);
    tries := tries + 1;
  END WHILE;
  ALTER DYNAMIC TABLE FPA_LAB.CORE.DT_PNL_MONTHLY REFRESH;
  RETURN 'periods in FCT_GL_ACTUALS = ' || n_periods::STRING;
END;
$$;

SELECT name, state, error_message, completed_time
FROM TABLE(FPA_LAB.INFORMATION_SCHEMA.TASK_HISTORY(TASK_NAME => 'T_MERGE_GL_ACTUALS'))
ORDER BY scheduled_time DESC LIMIT 3;

-- Expected: 48 periods, 2260 actual rows; January 2027 revenue present
SELECT COUNT(DISTINCT period) AS periods, COUNT(*) AS gl_rows FROM CORE.FCT_GL_ACTUALS;
SELECT fiscal_year, ROUND(SUM(IFF(account_type = 'REVENUE', actual_usd, 0)), 2) AS revenue_actual,
       ROUND(SUM(IFF(account_type = 'REVENUE', budget_usd, 0)), 2) AS revenue_budget
FROM CORE.DT_PNL_MONTHLY GROUP BY fiscal_year ORDER BY fiscal_year;
