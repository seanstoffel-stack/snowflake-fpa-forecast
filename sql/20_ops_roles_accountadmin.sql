/* =====================================================================
   20_ops_roles_accountadmin.sql  --  run once as ACCOUNTADMIN (after 00-14)
   Finance-operations add-on (close, reconciliations, journal entries, AP,
   collections, SOX controls). Creates three duty-based roles so that
   segregation of duties is enforced by grants, not by convention:
     FPA_OPS_PREPARER  staff accountant: requests agent-drafted entries, prepares manual JEs
     FPA_OPS_APPROVER  controller: approves or rejects proposed JEs (cannot prepare)
     FPA_AUDITOR       read-only: controls matrix, test results, access review, audit log
   All three roll up to FPA_ADMIN so the person who ran 00 can switch to them
   for the demo. Approval checks use CURRENT_ROLE() (the primary role), so
   FPA_ADMIN itself still cannot approve.
   ===================================================================== */
USE ROLE ACCOUNTADMIN;

CREATE ROLE IF NOT EXISTS FPA_OPS_PREPARER COMMENT = 'Demo staff accountant: prepares JEs, runs the accrual drafter (no approval rights)';
CREATE ROLE IF NOT EXISTS FPA_OPS_APPROVER COMMENT = 'Demo controller: approves or rejects proposed JEs (no prepare rights)';
CREATE ROLE IF NOT EXISTS FPA_AUDITOR      COMMENT = 'Demo auditor: read-only on controls evidence and ops data';

GRANT ROLE FPA_OPS_PREPARER TO ROLE FPA_ADMIN;
GRANT ROLE FPA_OPS_APPROVER TO ROLE FPA_ADMIN;
GRANT ROLE FPA_AUDITOR      TO ROLE FPA_ADMIN;

GRANT USAGE ON WAREHOUSE FPA_WH TO ROLE FPA_OPS_PREPARER;
GRANT USAGE ON WAREHOUSE FPA_WH TO ROLE FPA_OPS_APPROVER;
GRANT USAGE ON WAREHOUSE FPA_WH TO ROLE FPA_AUDITOR;

-- Teardown: sql/99_teardown.sql drops these roles.
