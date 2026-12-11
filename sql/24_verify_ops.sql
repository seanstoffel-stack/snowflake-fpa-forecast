/* =====================================================================
   24_verify_ops.sql  --  run as FPA_ADMIN after 20-23. Every row should say PASS.
   Expected values come from data/ops (scripts/generate_ops_data.py, seed 2028).
   AI rows are checked loosely (model output can vary). Expected result: 31 rows, 31 PASS.
   EXECUTE IMMEDIATE FROM shows only the final SELECT; read the counts with
     SELECT COUNT_IF(result = 'PASS') passed, COUNT_IF(result <> 'PASS') failed, COUNT(*) total FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
   straight after it (see live-sql/23e_approval_demo_rerun.sql).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

WITH ctl AS (SELECT control_id, result, exceptions FROM CTRL.V_CONTROL_STATUS),
checks AS (
  SELECT 'AP invoices loaded' AS check_name, (SELECT COUNT(*) FROM OPS.AP_INVOICES)::FLOAT AS actual, 61::FLOAT AS expected, 0::FLOAT AS tol
  UNION ALL SELECT 'Close tasks', (SELECT tasks FROM OPS.V_CLOSE_KPIS), 25, 0
  UNION ALL SELECT 'Close tasks complete (BD+4)', (SELECT tasks_complete FROM OPS.V_CLOSE_KPIS), 13, 0
  UNION ALL SELECT 'Close tasks late', (SELECT tasks_late FROM OPS.V_CLOSE_KPIS), 4, 0
  UNION ALL SELECT 'Planned days to close', (SELECT planned_days_to_close FROM OPS.V_CLOSE_KPIS), 8, 0
  UNION ALL SELECT 'Bank/GL items auto-matched (rule R1)', (SELECT auto_matched FROM OPS.V_RECON_SUMMARY), 43, 0
  UNION ALL SELECT 'Bank/GL exceptions in queue', (SELECT COUNT(*) FROM OPS.RECON_EXCEPTIONS), 6, 0
  UNION ALL SELECT 'Bank minus GL activity (USD)', (SELECT unreconciled_usd FROM OPS.V_RECON_SUMMARY), 35333.50, 0.01
  UNION ALL SELECT 'AI_CLASSIFY recon root cause vs answer key (of 6)',
        (SELECT COUNT(*) FROM OPS.RECON_EXCEPTIONS e JOIN OPS.EVAL_RECON_KEY k USING (reference)
          WHERE e.ai_category = k.expected_category AND NOT (e.reference = 'INV-DUPL' AND e.bank_line_id IS NOT NULL)), 6, 2
  UNION ALL SELECT 'Intercompany pairs out of tolerance', (SELECT COUNT(*) FROM OPS.V_INTERCOMPANY_RECON WHERE ic_status <> 'MATCHED'), 2, 0
  UNION ALL SELECT 'JEs flagged for review (risk score >= 2)', (SELECT COUNT(*) FROM OPS.JE_REVIEW), 4, 0
  UNION ALL SELECT 'AP three-way match exceptions (qty, price, no receipt)',
        (SELECT COUNT(*) FROM OPS.V_AP_THREE_WAY_MATCH WHERE match_status IN ('QTY_MISMATCH', 'PRICE_VARIANCE', 'NO_RECEIPT')), 10, 0
  UNION ALL SELECT 'Duplicate invoice pairs', (SELECT COUNT(*) FROM OPS.V_AP_DUPLICATES), 3, 0
  UNION ALL SELECT 'AI_EXTRACT invoice totals that tie to the ERP (of 7)', (SELECT COUNT_IF(total_ties) FROM OPS.V_AP_EXTRACT_TIEOUT), 7, 1
  UNION ALL SELECT 'GRNI accrual candidates', (SELECT COUNT(*) FROM OPS.V_GRNI_ACCRUAL_CANDIDATES), 8, 0
  UNION ALL SELECT 'GRNI accrual amount (USD)', (SELECT SUM(accrual_usd) FROM OPS.V_GRNI_ACCRUAL_CANDIDATES), 425687.96, 0.01
  UNION ALL SELECT 'Open AR invoices', (SELECT COUNT(*) FROM OPS.V_AR_AGING), 57, 0
  UNION ALL SELECT 'Open AR (USD)', (SELECT SUM(open_usd) FROM OPS.V_AR_AGING), 3435510.44, 0.01
  UNION ALL SELECT 'AR invoices 90+ days', (SELECT COUNT(*) FROM OPS.V_AR_AGING WHERE aging_bucket = '90+'), 14, 0
  UNION ALL SELECT 'Dunning drafts (status DRAFT, never sent)', (SELECT COUNT_IF(status = 'DRAFT') FROM OPS.DUNNING_DRAFTS), 5, 0
  UNION ALL SELECT 'P2P cases in event log', (SELECT cases FROM OPS.V_P2P_KPIS), 60, 0
  UNION ALL SELECT 'Agent accrual JEs proposed', (SELECT COUNT(*) FROM OPS.JE_PROPOSED WHERE prepared_role = 'AGENT'), 8, 0
  -- The three approval checks look only at the current demo run (sql/23 demo block, live-sql/23e), so BLOCKED rows from
  -- earlier attempts in CTRL.APPROVAL_LOG and extra PROPOSED rows cannot change the result:
  --   approve  = JEP-PO-0014, decided by someone other than its preparer
  --   reject   = JEP-PO-0028
  --   self-approval = the NEWEST manual JE: its NEWEST log row is the SoD block and the entry is still PROPOSED
  UNION ALL SELECT 'Approved by controller (pending post, not posted)',
        (SELECT COUNT(*) FROM OPS.JE_PROPOSED WHERE proposal_id = 'JEP-PO-0014' AND status = 'APPROVED_PENDING_POST'
            AND decided_by IS NOT NULL AND UPPER(decided_by) <> UPPER(prepared_by)), 1, 0
  UNION ALL SELECT 'Rejected by controller',
        (SELECT COUNT(*) FROM OPS.JE_PROPOSED WHERE proposal_id = 'JEP-PO-0028' AND status = 'REJECTED' AND decided_by IS NOT NULL), 1, 0
  UNION ALL SELECT 'Self-approval blocked (SoD)',
        (SELECT COUNT(*) FROM (
            SELECT l.outcome, l.reason, p.status AS je_status
            FROM CTRL.APPROVAL_LOG l JOIN OPS.JE_PROPOSED p ON p.proposal_id = l.proposal_id
            WHERE p.proposal_id = (SELECT proposal_id FROM OPS.JE_PROPOSED WHERE je_type = 'MANUAL' ORDER BY created_at DESC LIMIT 1)
            QUALIFY ROW_NUMBER() OVER (ORDER BY l.attempt_ts DESC, l.attempt_id DESC) = 1)
         WHERE outcome = 'BLOCKED' AND reason ILIKE 'Separation of duties%' AND je_status = 'PROPOSED'), 1, 0
  UNION ALL SELECT 'Ledger untouched by the workflow (GL rows)', (SELECT COUNT(*) FROM CORE.FCT_GL_ACTUALS), 2261, 0
  UNION ALL SELECT 'Every agent JE has an audit-log row', (SELECT COUNT(*) FROM OPS.JE_PROPOSED p WHERE prepared_role = 'AGENT'
        AND NOT EXISTS (SELECT 1 FROM CTRL.AGENT_AUDIT_LOG l WHERE l.object_ref = p.proposal_id)), 0, 0
  UNION ALL SELECT 'Controls tested', (SELECT COUNT(*) FROM ctl WHERE result IS NOT NULL), 14, 0
  UNION ALL SELECT 'Controls passing', (SELECT COUNT(*) FROM ctl WHERE result = 'PASS'), 9, 0
  UNION ALL SELECT 'Controls failing as seeded (R2R-01, R2R-02, R2R-04, P2P-01, P2P-02)',
        (SELECT COUNT(*) FROM ctl WHERE result = 'FAIL' AND control_id IN ('R2R-01', 'R2R-02', 'R2R-04', 'P2P-01', 'P2P-02')), 5, 0
  UNION ALL SELECT 'Access review roles captured', (SELECT COUNT(DISTINCT role_name) FROM CTRL.V_ACCESS_REVIEW_LATEST), 7, 0
)
SELECT check_name, ROUND(actual, 4) AS actual, expected,
       CASE WHEN ABS(actual - expected) <= tol THEN 'PASS' ELSE 'FAIL' END AS result
FROM checks;
