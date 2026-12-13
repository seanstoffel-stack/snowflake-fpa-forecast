/* =====================================================================
   23_ops_controls.sql  --  run as FPA_ADMIN (after 22); the demo block at
   the end switches to FPA_OPS_PREPARER and FPA_OPS_APPROVER.
     A) Journal-entry workflow: the agent drafts GRNI accruals into
        OPS.JE_PROPOSED; a human with the controller role approves.
        Nothing posts to the ledger. Separation of duties (SoD):
          * only FPA_OPS_PREPARER can run PROPOSE_ACCRUALS / PREPARE_MANUAL_JE
            and only FPA_OPS_APPROVER can run APPROVE_JE: Snowflake enforces this
            with USAGE grants before the procedure body starts (each role is
            granted only its own procedure);
          * the approving user can never be the preparing user (CURRENT_USER());
          * no duty role holds INSERT/UPDATE/DELETE on any OPS or CTRL table, so
            the only write path is these procedures (tested by control ITGC-AC-01).
        Every attempt, including blocked ones, lands in CTRL.APPROVAL_LOG.
     B) SOX / ITGC controls matrix with automated tests (PASS / FAIL)
     C) Access review snapshot (SHOW GRANTS) and change-management evidence (Git)

   DESIGN NOTE: how the procedures know who is calling (decided 2026-12-11)
   Problem: inside an OWNER'S-rights procedure CURRENT_ROLE() returns the owner
   (FPA_ADMIN), not the caller's primary role, and IS_ROLE_IN_SESSION() and
   INVOKER_ROLE() also evaluate the owner there (Snowflake docs: "Understanding
   caller's rights and owner's rights stored procedures"; IS_ROLE_IN_SESSION;
   INVOKER_ROLE). A role check on CURRENT_ROLE() in these procedures therefore
   blocked every call. CURRENT_USER() is NOT affected: it is the real login.
   Options weighed:
     A) EXECUTE AS CALLER. CURRENT_ROLE() is then the caller's primary role, but
        the procedure runs with the caller's privileges, so FPA_OPS_PREPARER
        would need INSERT on JE_PROPOSED and FPA_OPS_APPROVER would need UPDATE
        on it. Either role could then write the table directly (a preparer could
        insert an already-approved entry). Rejected: it breaks the rule that the
        procedure is the only write path.
     B) Caller's-rights wrapper that reads CURRENT_ROLE() and calls an owner's-
        rights worker. Rejected: the caller's role must hold USAGE on the worker
        to call it, so the worker can be called directly and a role passed to it
        cannot be trusted. The wrapper would add a check that can be skipped.
     C) (chosen) Keep EXECUTE AS OWNER and stop depending on the session role.
        Role = who holds USAGE on the procedure (Snowflake checks this against the
        caller's active roles before the body runs; with USE SECONDARY ROLES NONE
        that is exactly the primary role and the roles it inherits). Identity =
        CURRENT_USER(). The procedure refuses to let the user who prepared an
        entry decide it, even if that user holds both duty roles. Data = the
        duty roles have no DML on the tables, only the owner-run procedures write.
   Residual limits (be honest in audits): the role text written to the logs is
   the duty that the grant authorised ("... (by grant)"), not a value read from
   the session; FPA_ADMIN owns the procedures and inherits both duty roles, so
   it can call them (it is still blocked from deciding entries it prepared); two
   different people colluding is out of scope; USE SECONDARY ROLES NONE (or an
   empty DEFAULT_SECONDARY_ROLES on the duty users) makes the grant check
   primary-role only.
   Procedures are owner's rights (owned by FPA_ADMIN), so callers need no
   table privileges: writes happen only through these procedures.
   Schema OPS/CTRL are MANAGED ACCESS: grants on their objects are issued by
   FPA_ADMIN (the schema owner). CREATE OR REPLACE PROCEDURE drops the grants on
   the old procedure, so the GRANT USAGE lines below must run after it.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

-- ================================================================ A) JE workflow
-- Duty labels written to the logs. They record which duty the USAGE grant authorised; the session role is not
-- readable inside an owner's-rights procedure (see the design note above).
CREATE OR REPLACE PROCEDURE OPS.PROPOSE_ACCRUALS()
RETURNS VARCHAR LANGUAGE SQL
COMMENT = 'Agent drafter: proposes GRNI accrual JEs (amounts from receipts x PO price; the model writes only the memo). Callable only by roles granted USAGE (FPA_OPS_PREPARER)'
EXECUTE AS OWNER
AS
$$
DECLARE
  run_id VARCHAR DEFAULT UUID_STRING();
  duty VARCHAR DEFAULT 'FPA_OPS_PREPARER (by grant)';
  caller_user VARCHAR DEFAULT CURRENT_USER();
  n INTEGER DEFAULT 0;
BEGIN
  INSERT INTO OPS.JE_PROPOSED (proposal_id, run_id, period, je_type, debit_account_id, credit_account_id, dept_id, amount_usd, memo,
                               source_ref, prepared_by, prepared_role, requested_by_user, ai_model, status)
  SELECT 'JEP-' || g.po_id, :run_id, '2027-01-01', 'ACCRUAL_GRNI', g.account_id, '2100', g.dept_id, g.accrual_usd,
         AI_COMPLETE('claude-sonnet-4-5',
           'Write a one-sentence journal entry memo (max 25 words) for a January 2027 month-end accrual of goods or services '
           || 'received but not yet invoiced. Vendor: ' || g.vendor_name || '; PO ' || g.po_id || '; item: ' || g.description
           || '; received ' || TO_VARCHAR(g.receipt_date) || '. Do not include any amount.',
           {'temperature': 0, 'max_tokens': 80}),
         g.po_id, 'AGENT:ACCRUAL_DRAFTER', 'AGENT', :caller_user, 'claude-sonnet-4-5', 'PROPOSED'
  FROM OPS.V_GRNI_ACCRUAL_CANDIDATES g
  WHERE NOT EXISTS (SELECT 1 FROM OPS.JE_PROPOSED p WHERE p.source_ref = g.po_id AND p.je_type = 'ACCRUAL_GRNI');
  n := SQLROWCOUNT;
  INSERT INTO CTRL.AGENT_AUDIT_LOG (agent_name, action, object_ref, invoked_by_user, invoked_role, model, outcome, detail)
  SELECT 'ACCRUAL_DRAFTER', 'PROPOSE_ACCRUAL_JE', proposal_id, :caller_user, :duty, ai_model, 'PROPOSED',
         'Dr ' || debit_account_id || ' / Cr ' || credit_account_id || ' ' || TO_VARCHAR(amount_usd)
  FROM OPS.JE_PROPOSED WHERE run_id = :run_id;
  RETURN 'PROPOSED ' || n || ' accrual JEs (status PROPOSED; nothing posted)';
END;
$$;

CREATE OR REPLACE PROCEDURE OPS.PREPARE_MANUAL_JE(DEBIT_ACCOUNT VARCHAR, CREDIT_ACCOUNT VARCHAR, DEPT VARCHAR, AMOUNT NUMBER(18,2), MEMO VARCHAR)
RETURNS VARCHAR LANGUAGE SQL
COMMENT = 'Human preparer creates a proposed JE (balanced by construction: one debit, one credit). Callable only by roles granted USAGE (FPA_OPS_PREPARER)'
EXECUTE AS OWNER
AS
$$
DECLARE
  pid VARCHAR DEFAULT 'JEP-M-' || LEFT(UUID_STRING(), 8);
  duty VARCHAR DEFAULT 'FPA_OPS_PREPARER (by grant)';
  caller_user VARCHAR DEFAULT CURRENT_USER();
BEGIN
  IF (amount IS NULL OR amount <= 0 OR debit_account IS NULL OR credit_account IS NULL OR debit_account = credit_account) THEN
    RETURN 'BLOCKED: amount must be positive and debit and credit accounts must differ';
  END IF;
  INSERT INTO OPS.JE_PROPOSED (proposal_id, run_id, period, je_type, debit_account_id, credit_account_id, dept_id, amount_usd, memo,
                               source_ref, prepared_by, prepared_role, requested_by_user, ai_model, status)
  VALUES (:pid, NULL, '2027-01-01', 'MANUAL', :debit_account, :credit_account, :dept, :amount, :memo,
          NULL, :caller_user, :duty, :caller_user, NULL, 'PROPOSED');
  RETURN 'PROPOSED ' || pid;
END;
$$;

CREATE OR REPLACE PROCEDURE OPS.APPROVE_JE(PROPOSAL VARCHAR, DECISION VARCHAR, NOTE VARCHAR)
RETURNS VARCHAR LANGUAGE SQL
COMMENT = 'Controller decision on a proposed JE. Callable only by roles granted USAGE (FPA_OPS_APPROVER); blocks the preparer from deciding their own entry; every attempt is logged'
EXECUTE AS OWNER
AS
$$
DECLARE
  duty VARCHAR DEFAULT 'FPA_OPS_APPROVER (by grant)';
  caller_user VARCHAR DEFAULT CURRENT_USER();
  preparer VARCHAR;
  cur_status VARCHAR;
  new_status VARCHAR;
  upd INTEGER DEFAULT 0;
  outcome VARCHAR;
  reason VARCHAR;
BEGIN
  SELECT MAX(prepared_by), MAX(status) INTO :preparer, :cur_status FROM OPS.JE_PROPOSED WHERE proposal_id = :proposal;
  IF (cur_status IS NULL) THEN
    outcome := 'BLOCKED'; reason := 'Unknown proposal';
  ELSEIF (decision IS NULL OR UPPER(decision) NOT IN ('APPROVE', 'REJECT')) THEN
    outcome := 'BLOCKED'; reason := 'Decision must be APPROVE or REJECT';
  ELSEIF (cur_status <> 'PROPOSED') THEN
    outcome := 'BLOCKED'; reason := 'Already decided (' || cur_status || ')';
  ELSEIF (UPPER(preparer) = UPPER(caller_user)) THEN
    outcome := 'BLOCKED'; reason := 'Separation of duties: the preparer cannot approve their own entry';
  ELSE
    new_status := IFF(UPPER(decision) = 'APPROVE', 'APPROVED_PENDING_POST', 'REJECTED');
    UPDATE OPS.JE_PROPOSED
       SET status = :new_status, decided_by = :caller_user, decided_role = :duty, decided_at = CURRENT_TIMESTAMP(), decision_note = :note
     WHERE proposal_id = :proposal AND status = 'PROPOSED';
    upd := SQLROWCOUNT;
    IF (upd = 1) THEN
      outcome := new_status; reason := 'Checks passed';
    ELSE
      outcome := 'BLOCKED'; reason := 'Already decided (concurrent decision)';
    END IF;
  END IF;
  INSERT INTO CTRL.APPROVAL_LOG (proposal_id, attempted_by, attempted_role, decision, outcome, reason)
    VALUES (:proposal, :caller_user, :duty, UPPER(:decision), :outcome, :reason);
  RETURN outcome || ': ' || reason;
END;
$$;

-- least privilege: each duty role gets only its own procedure and no DML on any table. Grants are issued by FPA_ADMIN
-- (OPS and CTRL are MANAGED ACCESS schemas). Re-run these after any CREATE OR REPLACE PROCEDURE above.
GRANT USAGE ON PROCEDURE OPS.PROPOSE_ACCRUALS()                                         TO ROLE FPA_OPS_PREPARER;
GRANT USAGE ON PROCEDURE OPS.PREPARE_MANUAL_JE(VARCHAR, VARCHAR, VARCHAR, NUMBER, VARCHAR) TO ROLE FPA_OPS_PREPARER;
GRANT USAGE ON PROCEDURE OPS.APPROVE_JE(VARCHAR, VARCHAR, VARCHAR)                      TO ROLE FPA_OPS_APPROVER;

-- ================================================================ C) access review + change evidence (before B, the tests read them)
CREATE TABLE IF NOT EXISTS CTRL.ACCESS_REVIEW_SNAPSHOT (
  snapshot_id VARCHAR, captured_at TIMESTAMP_LTZ, role_name VARCHAR, privilege VARCHAR, granted_on VARCHAR, object_name VARCHAR, granted_by VARCHAR);

CREATE OR REPLACE PROCEDURE CTRL.REFRESH_ACCESS_REVIEW()
RETURNS VARCHAR LANGUAGE SQL
COMMENT = 'Quarterly user-access review evidence: SHOW GRANTS TO ROLE for every project role'
EXECUTE AS CALLER
AS
$$
DECLARE
  snap VARCHAR DEFAULT UUID_STRING();
  snap_ts TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP();
  c1 CURSOR FOR SELECT column1 AS role_name FROM VALUES ('FPA_ADMIN'), ('FPA_APP'), ('FPA_VIEWER'), ('FPA_EMEA_OWNER'),
                                                      ('FPA_OPS_PREPARER'), ('FPA_OPS_APPROVER'), ('FPA_AUDITOR');
  r VARCHAR;
  q VARCHAR;
BEGIN
  FOR rec IN c1 DO
    r := rec.role_name;
    q := 'SHOW GRANTS TO ROLE ' || r;
    EXECUTE IMMEDIATE :q;
    INSERT INTO CTRL.ACCESS_REVIEW_SNAPSHOT
      SELECT :snap, :snap_ts, "grantee_name", "privilege", "granted_on", "name", "granted_by"
      FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
  END FOR;
  RETURN snap;
END;
$$;
CALL CTRL.REFRESH_ACCESS_REVIEW();

CREATE OR REPLACE VIEW CTRL.V_ACCESS_REVIEW_LATEST AS
SELECT snapshot_id, captured_at, role_name, privilege, granted_on, object_name, granted_by FROM CTRL.ACCESS_REVIEW_SNAPSHOT
QUALIFY captured_at = MAX(captured_at) OVER ();   -- one timestamp per snapshot

-- Change management: deployed Git commit (the app and data load straight from this branch)
ALTER GIT REPOSITORY FPA_LAB.GIT.FPA_REPO FETCH;
SHOW GIT BRANCHES IN GIT REPOSITORY FPA_LAB.GIT.FPA_REPO;
CREATE OR REPLACE TABLE CTRL.GIT_DEPLOY_SNAPSHOT AS
SELECT "name" AS branch, "commit_hash" AS commit_hash, CURRENT_TIMESTAMP() AS captured_at FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));

-- ================================================================ B) controls matrix + automated tests
-- test_sql returns the EXCEPTION rows; a control passes when it returns none.
CREATE OR REPLACE TABLE CTRL.CONTROLS (
  control_id VARCHAR, process VARCHAR, control_name VARCHAR, risk VARCHAR, control_type VARCHAR, nature VARCHAR,
  frequency VARCHAR, owner_role VARCHAR, key_control BOOLEAN, framework VARCHAR, test_sql VARCHAR)
  COMMENT = 'SOX / ITGC controls matrix (synthetic). Evidence = the test query; results in CTRL.CONTROL_TEST_RESULTS.';
INSERT INTO CTRL.CONTROLS VALUES
 ('R2R-01', 'Record to report', 'Journal entries are approved by someone other than the preparer', 'Unauthorized or erroneous JE posted',
  'Preventive', 'Automated', 'Per entry', 'Controller', TRUE, 'SOX', $$SELECT je_id FROM OPS.GL_JOURNAL_ENTRIES WHERE prepared_by = approved_by$$),
 ('R2R-02', 'Record to report', 'Manual entries to revenue accounts are reviewed', 'Revenue misstatement through manual JE',
  'Detective', 'IT-dependent manual', 'Monthly', 'Revenue accountant', TRUE, 'SOX', $$SELECT je_id FROM OPS.V_JE_FLAGS WHERE f_manual_revenue$$),
 ('R2R-03', 'Record to report', 'Every bank reconciliation exception has a triage category and owner', 'Cash misstatement goes unexplained',
  'Detective', 'Automated', 'Monthly', 'Staff accountant', TRUE, 'SOX', $$SELECT reference FROM OPS.RECON_EXCEPTIONS WHERE ai_category IS NULL OR owner_role IS NULL$$),
 ('R2R-04', 'Record to report', 'Intercompany balances agree within 1,000 USD', 'Eliminations do not net to zero',
  'Detective', 'Automated', 'Monthly', 'Assistant controller', TRUE, 'SOX', $$SELECT ic_id FROM OPS.V_INTERCOMPANY_RECON WHERE ic_status <> 'MATCHED'$$),
 ('P2P-01', 'Procure to pay', 'Invoices match PO price (2%) and receipt quantity before payment', 'Paying for goods not received or at the wrong price',
  'Preventive', 'Automated', 'Per invoice', 'AP manager', TRUE, 'SOX', $$SELECT invoice_id FROM OPS.V_AP_THREE_WAY_MATCH WHERE match_status IN ('QTY_MISMATCH', 'PRICE_VARIANCE', 'NO_RECEIPT')$$),
 ('P2P-02', 'Procure to pay', 'Duplicate invoices are blocked', 'Duplicate payment', 'Preventive', 'Automated', 'Per invoice', 'AP manager', TRUE, 'SOX',
  $$SELECT suspect_invoice_id FROM OPS.V_AP_DUPLICATES$$),
 ('O2C-01', 'Order to cash', 'Every invoice over 90 days past due has a collections priority and next action', 'Uncollectible AR not reserved or pursued',
  'Detective', 'Automated', 'Monthly', 'AR / collections analyst', FALSE, 'SOX', $$SELECT a.ar_invoice_id FROM OPS.V_AR_AGING a LEFT JOIN OPS.V_COLLECTIONS_PRIORITY p USING (ar_invoice_id) WHERE a.aging_bucket = '90+' AND p.next_action IS NULL$$),
 ('AI-01', 'AI governance', 'Agent-drafted JEs are approved by a human controller who did not prepare them', 'AI posts unreviewed entries',
  'Preventive', 'Automated', 'Per entry', 'Controller', TRUE, 'SOX / AI', $$SELECT proposal_id FROM OPS.JE_PROPOSED WHERE status = 'APPROVED_PENDING_POST' AND (decided_by IS NULL OR UPPER(decided_by) = UPPER(prepared_by))$$),
 ('AI-02', 'AI governance', 'Every agent-drafted JE has an audit-log entry', 'AI action without an audit trail',
  'Detective', 'Automated', 'Daily', 'SOX / internal controls lead', TRUE, 'SOX / AI', $$SELECT p.proposal_id FROM OPS.JE_PROPOSED p WHERE p.prepared_role = 'AGENT' AND NOT EXISTS (SELECT 1 FROM CTRL.AGENT_AUDIT_LOG l WHERE l.object_ref = p.proposal_id)$$),
 ('AI-03', 'AI governance', 'Dunning emails stay drafts until a person sends them', 'Agent contacts customers without review',
  'Preventive', 'Automated', 'Per draft', 'AR / collections analyst', FALSE, 'AI', $$SELECT ar_invoice_id FROM OPS.DUNNING_DRAFTS WHERE status <> 'DRAFT'$$),
 ('ITGC-AC-01', 'ITGC access', 'Read-only and duty roles (app, viewer, auditor, preparer, approver) hold no write or ownership privileges on tables', 'Unauthorized data change',
  'Preventive', 'Automated', 'Quarterly', 'SOX / internal controls lead', TRUE, 'ITGC', $$SELECT role_name, privilege, object_name FROM CTRL.V_ACCESS_REVIEW_LATEST WHERE role_name IN ('FPA_APP', 'FPA_VIEWER', 'FPA_AUDITOR', 'FPA_OPS_PREPARER', 'FPA_OPS_APPROVER') AND privilege IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'OWNERSHIP') AND granted_on IN ('TABLE', 'VIEW', 'SCHEMA', 'DATABASE')$$),
 ('ITGC-AC-02', 'ITGC access', 'Preparer and approver roles cannot use each other''s procedures', 'Segregation of duties bypassed',
  'Preventive', 'Automated', 'Quarterly', 'SOX / internal controls lead', TRUE, 'ITGC', $$SELECT role_name, object_name FROM CTRL.V_ACCESS_REVIEW_LATEST WHERE (role_name = 'FPA_OPS_PREPARER' AND object_name ILIKE '%APPROVE_JE%') OR (role_name = 'FPA_OPS_APPROVER' AND (object_name ILIKE '%PREPARE_MANUAL_JE%' OR object_name ILIKE '%PROPOSE_ACCRUALS%'))$$),
 ('ITGC-CM-01', 'ITGC change management', 'Production code deploys from the version-controlled main branch', 'Unreviewed code in production',
  'Preventive', 'Automated', 'Per change', 'Finance applications lead', TRUE, 'ITGC', $$SELECT 'main branch missing' AS issue FROM (SELECT COUNT(*) AS n FROM CTRL.GIT_DEPLOY_SNAPSHOT WHERE branch = 'main' AND LENGTH(commit_hash) = 40) WHERE n = 0$$),
 ('ITGC-CM-02', 'ITGC change management', 'Every change has an attributable author, timestamp and description', 'Changes cannot be traced',
  'Detective', 'Automated', 'Quarterly', 'Finance applications lead', TRUE, 'ITGC', $$SELECT commit_hash FROM CTRL.CHANGE_LOG WHERE author IS NULL OR committed_at IS NULL OR subject IS NULL$$);

CREATE TABLE IF NOT EXISTS CTRL.CONTROL_TEST_RESULTS (
  run_id VARCHAR, control_id VARCHAR, exceptions INT, result VARCHAR, tested_at TIMESTAMP_LTZ, tested_by VARCHAR, tested_role VARCHAR);

CREATE OR REPLACE PROCEDURE CTRL.RUN_CONTROL_TESTS()
RETURNS VARCHAR LANGUAGE SQL
COMMENT = 'Runs every automated control test; PASS when the evidence query returns no exceptions'
EXECUTE AS CALLER
AS
$$
DECLARE
  test_run VARCHAR DEFAULT UUID_STRING();
  c1 CURSOR FOR SELECT control_id, test_sql FROM CTRL.CONTROLS WHERE test_sql IS NOT NULL ORDER BY control_id;
  cid VARCHAR;
  q VARCHAR;
  n INTEGER;
  passed INTEGER DEFAULT 0;
  total INTEGER DEFAULT 0;
BEGIN
  FOR rec IN c1 DO
    cid := rec.control_id;
    q := 'SELECT COUNT(*) FROM (' || rec.test_sql || ')';
    EXECUTE IMMEDIATE :q;
    SELECT $1 INTO :n FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
    INSERT INTO CTRL.CONTROL_TEST_RESULTS VALUES (:test_run, :cid, :n, IFF(:n = 0, 'PASS', 'FAIL'), CURRENT_TIMESTAMP(), CURRENT_USER(), CURRENT_ROLE());
    total := total + 1;
    IF (n = 0) THEN passed := passed + 1; END IF;
  END FOR;
  RETURN passed || ' of ' || total || ' controls passed (run ' || test_run || ')';
END;
$$;

CREATE OR REPLACE VIEW CTRL.V_CONTROL_STATUS AS
SELECT c.control_id, c.process, c.control_name, c.risk, c.control_type, c.nature, c.frequency, c.owner_role, c.key_control, c.framework,
       r.exceptions, r.result, r.tested_at
FROM CTRL.CONTROLS c
LEFT JOIN (SELECT control_id, exceptions, result, tested_at FROM CTRL.CONTROL_TEST_RESULTS QUALIFY ROW_NUMBER() OVER (PARTITION BY control_id ORDER BY tested_at DESC) = 1) r
  USING (control_id);

-- ================================================================ demo: the workflow end to end
-- The duty roles are checked by their USAGE grants. USE SECONDARY ROLES NONE makes that check primary-role only.
-- 1) the agent drafts accruals (requested by the preparer role)
USE SECONDARY ROLES NONE;
USE ROLE FPA_OPS_PREPARER;
CALL FPA_LAB.OPS.PROPOSE_ACCRUALS();                      -- PROPOSED 8 accrual JEs (0 on a re-run: already proposed)
-- 2) the preparer keys a manual entry. Calling APPROVE_JE as this role fails with an insufficient-privileges error
--    (no USAGE grant), which is the intended preventive control:
-- CALL FPA_LAB.OPS.APPROVE_JE('JEP-PO-0007', 'APPROVE', 'x');
CALL FPA_LAB.OPS.PREPARE_MANUAL_JE('6500', '2100', 'GA', 12500.00, 'January legal fees accrual (demo)');
-- 3) the controller approves one agent draft, rejects one, and is blocked on the JE the same user prepared
USE ROLE FPA_OPS_APPROVER;
CALL FPA_LAB.OPS.APPROVE_JE('JEP-PO-0014', 'APPROVE', 'Receipt and PO agree; accrue');      -- APPROVED_PENDING_POST
CALL FPA_LAB.OPS.APPROVE_JE('JEP-PO-0028', 'REJECT', 'Vendor confirmed invoice is in transit; book on receipt');  -- REJECTED
CALL FPA_LAB.OPS.APPROVE_JE('JEP-PO-0014', 'APPROVE', 'second try');                       -- BLOCKED: already decided
-- the newest manual JE was prepared by this same login: blocked by separation of duties even though the user holds both duty roles
SET manual_id = (SELECT proposal_id FROM FPA_LAB.OPS.JE_PROPOSED WHERE je_type = 'MANUAL' AND status = 'PROPOSED' ORDER BY created_at DESC LIMIT 1);
CALL FPA_LAB.OPS.APPROVE_JE($manual_id, 'APPROVE', 'self-approval attempt');                -- BLOCKED: preparer cannot approve
SELECT * FROM FPA_LAB.CTRL.APPROVAL_LOG ORDER BY attempt_ts;

-- 4) run the control tests as the builder and show the matrix
USE ROLE FPA_ADMIN;
CALL CTRL.REFRESH_ACCESS_REVIEW();
CALL CTRL.RUN_CONTROL_TESTS();
SELECT control_id, control_name, exceptions, result FROM CTRL.V_CONTROL_STATUS ORDER BY control_id;
