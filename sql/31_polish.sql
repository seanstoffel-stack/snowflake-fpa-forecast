/* =====================================================================
   31_polish.sql  --  run as FPA_ADMIN, after sql/30_full_system.sql
   Snowflake-only objects for the polish round:
     FIN.V_CLOUD_SPEND_SV   cloud spend with fiscal columns, the logical table in the semantic view (sql/10)
     PLAN.V_HC_ATTRITION    actual departures now come from FIN.EMPLOYEE_LEAVERS (was hard-coded 0)
   Only views are created or replaced; no table is changed. Grants are to roles.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

CREATE OR REPLACE VIEW FPA_LAB.FIN.V_CLOUD_SPEND_SV AS
SELECT ROW_NUMBER() OVER (ORDER BY period, vendor, category, account_id, dept_id) AS row_id, period,
       YEAR(DATEADD(month, 11, period)) AS fiscal_year, QUARTER(DATEADD(month, 11, period)) AS fiscal_quarter,
       vendor, category, account_id, dept_id, pricing, usage_unit, usage_qty::FLOAT AS usage_qty, unit_rate_usd::FLOAT AS unit_rate_usd, amount_usd::FLOAT AS amount_usd
FROM FPA_LAB.FIN.CLOUD_SPEND;
GRANT SELECT ON VIEW FPA_LAB.FIN.V_CLOUD_SPEND_SV TO ROLE FPA_VIEWER;

-- Attrition: expected departures come from the department assumptions; actual departures are counted from the leavers table.
CREATE OR REPLACE VIEW FPA_LAB.PLAN.V_HC_ATTRITION AS
SELECT h.fiscal_year, h.dept_id, a.annual_attrition_pct,
       AVG(h.ending_headcount)                                  AS avg_headcount,
       ROUND(AVG(h.ending_headcount) * a.annual_attrition_pct, 1) AS expected_departures,
       COALESCE(MAX(l.n), 0)                                    AS actual_departures
FROM FPA_LAB.PLAN.HC_MONTHLY h JOIN FPA_LAB.PLAN.HC_ATTRITION_ASSUMPTIONS a ON a.dept_id = h.dept_id
LEFT JOIN (SELECT YEAR(DATEADD(month, 11, term_date)) AS fy, dept_id, COUNT(*) AS n FROM FPA_LAB.FIN.EMPLOYEE_LEAVERS GROUP BY 1, 2) l
       ON l.fy = h.fiscal_year AND l.dept_id = h.dept_id
GROUP BY h.fiscal_year, h.dept_id, a.annual_attrition_pct;
GRANT SELECT ON VIEW FPA_LAB.PLAN.V_HC_ATTRITION TO ROLE FPA_VIEWER;
