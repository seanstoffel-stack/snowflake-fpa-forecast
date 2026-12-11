/* =====================================================================
   21_ops_load.sql  --  run as FPA_ADMIN (after 20)
   Synthetic Workday Financials-style extracts for the January 2027 close
   (data/ops/*.csv, written by scripts/generate_ops_data.py), loaded the same
   way as 02: Git repository clone -> COPY FILES -> COPY INTO.
     OPS   finance operations: subledgers, close, reconciliations, AP, AR,
           JE review, process mining, proposed JEs, dunning drafts
     CTRL  SOX / ITGC: controls matrix, test results, access review,
           change log, agent audit log
   Read access: FPA_VIEWER (and so FPA_APP and the Streamlit app), FPA_AUDITOR,
   FPA_OPS_PREPARER, FPA_OPS_APPROVER get SELECT only. Nobody but FPA_ADMIN
   can write; preparers and approvers write only through procedures in 23.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;

CREATE SCHEMA IF NOT EXISTS OPS  WITH MANAGED ACCESS COMMENT = 'Finance operations (synthetic)';
CREATE SCHEMA IF NOT EXISTS CTRL WITH MANAGED ACCESS COMMENT = 'SOX / ITGC controls evidence (synthetic)';

-- ---------- read grants (current + future), no write privileges for anyone but the owner
GRANT USAGE ON DATABASE FPA_LAB TO ROLE FPA_AUDITOR;
GRANT USAGE ON DATABASE FPA_LAB TO ROLE FPA_OPS_PREPARER;
GRANT USAGE ON DATABASE FPA_LAB TO ROLE FPA_OPS_APPROVER;
GRANT USAGE ON SCHEMA FPA_LAB.OPS  TO ROLE FPA_VIEWER;
GRANT USAGE ON SCHEMA FPA_LAB.CTRL TO ROLE FPA_VIEWER;
GRANT USAGE ON SCHEMA FPA_LAB.OPS  TO ROLE FPA_AUDITOR;
GRANT USAGE ON SCHEMA FPA_LAB.CTRL TO ROLE FPA_AUDITOR;
GRANT USAGE ON SCHEMA FPA_LAB.OPS  TO ROLE FPA_OPS_PREPARER;
GRANT USAGE ON SCHEMA FPA_LAB.CTRL TO ROLE FPA_OPS_PREPARER;
GRANT USAGE ON SCHEMA FPA_LAB.OPS  TO ROLE FPA_OPS_APPROVER;
GRANT USAGE ON SCHEMA FPA_LAB.CTRL TO ROLE FPA_OPS_APPROVER;
GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.CTRL TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA FPA_LAB.CTRL TO ROLE FPA_VIEWER;
GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_AUDITOR;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_AUDITOR;
GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.CTRL TO ROLE FPA_AUDITOR;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA FPA_LAB.CTRL TO ROLE FPA_AUDITOR;
GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_OPS_PREPARER;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_OPS_PREPARER;
GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_OPS_APPROVER;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA FPA_LAB.OPS  TO ROLE FPA_OPS_APPROVER;
GRANT SELECT ON FUTURE TABLES IN SCHEMA FPA_LAB.CTRL TO ROLE FPA_OPS_APPROVER;

-- ---------- files: public Git repo -> stage
ALTER GIT REPOSITORY FPA_LAB.GIT.FPA_REPO FETCH;
COPY FILES INTO @FPA_LAB.RAW.LANDING/ops/
  FROM @FPA_LAB.GIT.FPA_REPO/branches/main/data/ops/;
ALTER STAGE FPA_LAB.RAW.LANDING REFRESH;

-- ---------- tables (Workday Financials-style extracts)
CREATE OR REPLACE TABLE OPS.VENDORS (vendor_id VARCHAR(10), vendor_name VARCHAR, category VARCHAR(20), default_account_id VARCHAR(10),
  default_dept_id VARCHAR(30), payment_terms_days INT);
CREATE OR REPLACE TABLE OPS.PURCHASE_ORDERS (po_id VARCHAR(10), vendor_id VARCHAR(10), po_date DATE, dept_id VARCHAR(30), account_id VARCHAR(10),
  description VARCHAR, qty NUMBER(12,2), unit_price_usd NUMBER(18,2), amount_usd NUMBER(18,2), requester_role VARCHAR, approver_role VARCHAR, status VARCHAR(12));
CREATE OR REPLACE TABLE OPS.GOODS_RECEIPTS (receipt_id VARCHAR(10), po_id VARCHAR(10), receipt_date DATE, qty_received NUMBER(12,2), received_by_role VARCHAR);
CREATE OR REPLACE TABLE OPS.AP_INVOICES (invoice_id VARCHAR(12), vendor_id VARCHAR(10), vendor_invoice_no VARCHAR(20), po_id VARCHAR(10),
  invoice_date DATE, due_date DATE, qty NUMBER(12,2), unit_price_usd NUMBER(18,2), amount_usd NUMBER(18,2), entered_by_role VARCHAR);
CREATE OR REPLACE TABLE OPS.AP_INVOICE_DOCUMENTS (invoice_id VARCHAR(12), document_text VARCHAR);
CREATE OR REPLACE TABLE OPS.AR_INVOICES (ar_invoice_id VARCHAR(12), customer_id VARCHAR(12), invoice_date DATE, due_date DATE,
  amount_usd NUMBER(18,2), billing_type VARCHAR);
CREATE OR REPLACE TABLE OPS.AR_PAYMENTS (payment_id VARCHAR(12), ar_invoice_id VARCHAR(12), customer_id VARCHAR(12), payment_date DATE, amount_usd NUMBER(18,2));
CREATE OR REPLACE TABLE OPS.BANK_STATEMENT_LINES (bank_line_id VARCHAR(10), value_date DATE, amount_usd NUMBER(18,2), description VARCHAR, reference VARCHAR(20));
CREATE OR REPLACE TABLE OPS.GL_CASH_LINES (gl_line_id VARCHAR(10), posting_date DATE, amount_usd NUMBER(18,2), description VARCHAR, reference VARCHAR(20));
CREATE OR REPLACE TABLE OPS.GL_JOURNAL_ENTRIES (je_id VARCHAR(10), period DATE, posted_ts TIMESTAMP_NTZ, source VARCHAR(12), account_id VARCHAR(10),
  dept_id VARCHAR(30), amount_usd NUMBER(18,2), prepared_by VARCHAR(12), approved_by VARCHAR(12), description VARCHAR);
CREATE OR REPLACE TABLE OPS.INTERCOMPANY (ic_id VARCHAR(10), period DATE, from_entity VARCHAR(10), to_entity VARCHAR(10), description VARCHAR,
  from_booked_usd NUMBER(18,2), to_booked_usd NUMBER(18,2));
CREATE OR REPLACE TABLE OPS.P2P_EVENT_LOG (case_id VARCHAR(10), activity VARCHAR, event_ts TIMESTAMP_NTZ, resource_role VARCHAR);
CREATE OR REPLACE TABLE OPS.CLOSE_TASKS (task_id VARCHAR(8), period DATE, business_day INT, workstream VARCHAR, task_name VARCHAR, owner_role VARCHAR,
  due_date DATE, status VARCHAR(12), completed_date DATE, key_control VARCHAR(1));
CREATE OR REPLACE TABLE OPS.CLOSE_HISTORY (period DATE, days_to_close INT);
CREATE OR REPLACE TABLE CTRL.CHANGE_LOG (commit_hash VARCHAR(40), committed_at TIMESTAMP_TZ, author VARCHAR, subject VARCHAR, files_changed INT,
  touches_production BOOLEAN);

COPY INTO OPS.VENDORS              FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('vendors.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.PURCHASE_ORDERS      FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('purchase_orders.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.GOODS_RECEIPTS       FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('goods_receipts.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.AP_INVOICES          FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('ap_invoices.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.AP_INVOICE_DOCUMENTS FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('ap_invoice_documents.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.AR_INVOICES          FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('ar_invoices.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.AR_PAYMENTS          FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('ar_payments.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.BANK_STATEMENT_LINES FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('bank_statement_lines.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.GL_CASH_LINES        FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('gl_cash_lines.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.GL_JOURNAL_ENTRIES   FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('gl_journal_entries.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.INTERCOMPANY         FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('intercompany.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.P2P_EVENT_LOG        FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('p2p_event_log.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.CLOSE_TASKS          FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('close_tasks.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO OPS.CLOSE_HISTORY        FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('close_history.csv') ON_ERROR = ABORT_STATEMENT;
COPY INTO CTRL.CHANGE_LOG          FROM @FPA_LAB.RAW.LANDING/ops/ FILES = ('change_log.csv') ON_ERROR = ABORT_STATEMENT;

-- ---------- audit and workflow tables (written only by FPA_ADMIN-owned procedures and build steps)
CREATE TABLE IF NOT EXISTS CTRL.AGENT_AUDIT_LOG (
  event_id VARCHAR DEFAULT UUID_STRING(), event_ts TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(),
  agent_name VARCHAR, action VARCHAR, object_ref VARCHAR, invoked_by_user VARCHAR, invoked_role VARCHAR,
  model VARCHAR, outcome VARCHAR, detail VARCHAR)
  COMMENT = 'Every AI / agent action: who triggered it, under which role, which model, what it produced. Append-only by design.';
CREATE TABLE IF NOT EXISTS OPS.JE_PROPOSED (
  proposal_id VARCHAR, run_id VARCHAR, period DATE, je_type VARCHAR, debit_account_id VARCHAR(10), credit_account_id VARCHAR(10),
  dept_id VARCHAR(30), amount_usd NUMBER(18,2), memo VARCHAR, source_ref VARCHAR, prepared_by VARCHAR, prepared_role VARCHAR,
  requested_by_user VARCHAR, ai_model VARCHAR, status VARCHAR DEFAULT 'PROPOSED', created_at TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(),
  decided_by VARCHAR, decided_role VARCHAR, decided_at TIMESTAMP_LTZ, decision_note VARCHAR)
  COMMENT = 'Proposed journal entries (agent-drafted or manual). Nothing here posts to the ledger; APPROVED rows wait for a posting integration.';
CREATE TABLE IF NOT EXISTS CTRL.APPROVAL_LOG (
  attempt_id VARCHAR DEFAULT UUID_STRING(), attempt_ts TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(), proposal_id VARCHAR,
  attempted_by VARCHAR, attempted_role VARCHAR, decision VARCHAR, outcome VARCHAR, reason VARCHAR)
  COMMENT = 'Every approval attempt, including ones the separation-of-duties checks blocked';

SELECT 'VENDORS' t, COUNT(*) n FROM OPS.VENDORS                       -- 18
UNION ALL SELECT 'PURCHASE_ORDERS', COUNT(*) FROM OPS.PURCHASE_ORDERS  -- 60
UNION ALL SELECT 'GOODS_RECEIPTS', COUNT(*) FROM OPS.GOODS_RECEIPTS    -- 55
UNION ALL SELECT 'AP_INVOICES', COUNT(*) FROM OPS.AP_INVOICES          -- 61
UNION ALL SELECT 'AR_INVOICES', COUNT(*) FROM OPS.AR_INVOICES          -- 120
UNION ALL SELECT 'BANK_STATEMENT_LINES', COUNT(*) FROM OPS.BANK_STATEMENT_LINES  -- 47
UNION ALL SELECT 'GL_CASH_LINES', COUNT(*) FROM OPS.GL_CASH_LINES      -- 46
UNION ALL SELECT 'GL_JOURNAL_ENTRIES', COUNT(*) FROM OPS.GL_JOURNAL_ENTRIES      -- 74
UNION ALL SELECT 'P2P_EVENT_LOG', COUNT(*) FROM OPS.P2P_EVENT_LOG      -- 432
UNION ALL SELECT 'CLOSE_TASKS', COUNT(*) FROM OPS.CLOSE_TASKS;         -- 25
