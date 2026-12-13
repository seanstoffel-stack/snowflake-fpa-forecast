/* =====================================================================
   22_ops_modules.sql  --  run as FPA_ADMIN (after 21)
   Finance-operations modules on the January 2027 close. Numbers come from
   SQL; Cortex only classifies, extracts and writes words (never amounts).
     1) Close management      close calendar KPIs, days to close
     2) Reconciliations       bank-to-GL auto-match (rules), exceptions queue,
                              AI_CLASSIFY + AI_COMPLETE explanations; intercompany match
     3) Journal entries       rule-based JE anomaly flags + AI explanation; flux review
     4) AP                    three-way match, duplicate invoices, AI_EXTRACT on invoice text,
                              GRNI accrual candidates (feed the agent drafter in 23)
     5) Collections           AR aging, prioritization score, AI dunning DRAFTS (never sent)
     6) Revenue (ASC 606)     capacity drawdown / expected unused capacity at renewal
     7) Process mining lite   P2P cycle times, bottlenecks, variants, touchless rate
   Every AI step writes CTRL.AGENT_AUDIT_LOG. Cortex calls: about 30 short prompts.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE DATABASE FPA_LAB;
-- same model as 09; fallback: 'llama3.3-70b'
SET llm_model = 'claude-sonnet-4-5';

-- ================================================================ 1) close management
CREATE OR REPLACE VIEW OPS.V_CLOSE_STATUS AS
SELECT t.task_id, t.period, t.business_day, t.workstream, t.task_name, t.owner_role, t.due_date, t.status, t.completed_date, t.key_control,
       CASE WHEN status = 'COMPLETE' THEN 'Complete'
            WHEN status = 'LATE' OR (status <> 'COMPLETE' AND due_date < '2027-02-05'::DATE) THEN 'Late'
            WHEN status = 'IN_PROGRESS' THEN 'In progress' ELSE 'Not started' END AS status_label
FROM OPS.CLOSE_TASKS t;

CREATE OR REPLACE VIEW OPS.V_CLOSE_KPIS COMMENT = 'As of 2027-02-05 (business day 4 of the January 2027 close)' AS
SELECT '2027-01-01'::DATE AS period,
       COUNT(*) AS tasks,
       COUNT_IF(status = 'COMPLETE') AS tasks_complete,
       COUNT_IF(status_label = 'Late') AS tasks_late,
       ROUND(COUNT_IF(status = 'COMPLETE') / COUNT(*), 3) AS pct_complete,
       COUNT_IF(key_control = 'Y') AS key_control_tasks,
       COUNT_IF(key_control = 'Y' AND status = 'COMPLETE') AS key_controls_complete,
       MAX(business_day) AS planned_days_to_close,
       (SELECT MAX_BY(days_to_close, period) FROM OPS.CLOSE_HISTORY) AS last_close_days,
       (SELECT MAX(days_to_close) FROM OPS.CLOSE_HISTORY) AS slowest_close_days_12m
FROM OPS.V_CLOSE_STATUS;

-- ================================================================ 2) reconciliations
-- Match rules: R1 same reference + same amount + value date within 3 days -> MATCHED.
-- Exceptions: R2 same reference, different amount -> AMOUNT_MISMATCH; R3 date outside window;
-- one-sided items -> IN_BANK_NOT_GL / IN_GL_NOT_BANK. Duplicate references pair one-to-one in date order.
CREATE OR REPLACE TABLE OPS.BANK_GL_MATCH AS
WITH b AS (SELECT bank_line_id, value_date, amount_usd, description, reference, ROW_NUMBER() OVER (PARTITION BY reference ORDER BY value_date, bank_line_id) AS rn FROM OPS.BANK_STATEMENT_LINES),
     g AS (SELECT gl_line_id, posting_date, amount_usd, description, reference, ROW_NUMBER() OVER (PARTITION BY reference ORDER BY posting_date, gl_line_id) AS rn FROM OPS.GL_CASH_LINES)
SELECT COALESCE(b.reference, g.reference) AS reference, b.bank_line_id, g.gl_line_id,
       b.value_date, g.posting_date, b.amount_usd AS bank_amount_usd, g.amount_usd AS gl_amount_usd,
       COALESCE(b.description, g.description) AS description,
       CASE WHEN b.bank_line_id IS NULL THEN 'IN_GL_NOT_BANK'
            WHEN g.gl_line_id IS NULL THEN 'IN_BANK_NOT_GL'
            WHEN b.amount_usd = g.amount_usd AND ABS(DATEDIFF('day', g.posting_date, b.value_date)) <= 3 THEN 'MATCHED'
            WHEN b.amount_usd <> g.amount_usd THEN 'AMOUNT_MISMATCH'
            ELSE 'DATE_OUTSIDE_WINDOW' END AS match_status,
       CASE WHEN b.bank_line_id IS NOT NULL AND g.gl_line_id IS NOT NULL AND b.amount_usd = g.amount_usd THEN 'R1 reference + amount + 3-day window'
            WHEN b.bank_line_id IS NOT NULL AND g.gl_line_id IS NOT NULL THEN 'R2 reference match, amount differs'
            ELSE 'No counterpart' END AS match_rule,
       COALESCE(b.amount_usd, 0) - COALESCE(g.amount_usd, 0) AS difference_usd
FROM b FULL OUTER JOIN g ON b.reference = g.reference AND b.rn = g.rn;

CREATE OR REPLACE VIEW OPS.V_RECON_SUMMARY AS
SELECT COUNT(*) AS items, COUNT_IF(match_status = 'MATCHED') AS auto_matched,
       ROUND(COUNT_IF(match_status = 'MATCHED') / COUNT(*), 3) AS auto_match_rate,
       COUNT_IF(match_status <> 'MATCHED') AS exceptions,
       (SELECT SUM(amount_usd) FROM OPS.BANK_STATEMENT_LINES) AS bank_net_activity_usd,
       (SELECT SUM(amount_usd) FROM OPS.GL_CASH_LINES) AS gl_net_activity_usd,
       (SELECT SUM(amount_usd) FROM OPS.BANK_STATEMENT_LINES) - (SELECT SUM(amount_usd) FROM OPS.GL_CASH_LINES) AS unreconciled_usd
FROM OPS.BANK_GL_MATCH;

-- Exceptions queue with AI triage (6 rows -> 6 classify + 6 complete calls)
CREATE OR REPLACE TABLE OPS.RECON_EXCEPTIONS AS
SELECT m.reference, m.bank_line_id, m.gl_line_id, m.value_date, m.posting_date, m.bank_amount_usd, m.gl_amount_usd, m.description, m.match_status, m.match_rule, m.difference_usd,
       AI_CLASSIFY(
         'Status: ' || match_status || '. Description: ' || description || '. Reference: ' || reference
           || '. Bank amount: ' || COALESCE(TO_VARCHAR(bank_amount_usd), 'none') || '. GL amount: ' || COALESCE(TO_VARCHAR(gl_amount_usd), 'none'),
         ['Bank fee not booked', 'Timing difference or outstanding item', 'Keying error', 'Duplicate posting', 'Unidentified receipt'],
         {'task_description': 'Classify the root cause of a bank reconciliation exception'}
       ):labels[0]::STRING AS ai_category,
       AI_COMPLETE($llm_model,
         'You are a senior accountant. In one sentence (max 30 words), explain the most likely cause of this bank-to-GL '
         || 'reconciliation exception and the correcting action. Do not invent amounts. Status: ' || match_status
         || '; description: ' || description || '; reference: ' || reference || '; bank amount: '
         || COALESCE(TO_VARCHAR(bank_amount_usd), 'none') || '; GL amount: ' || COALESCE(TO_VARCHAR(gl_amount_usd), 'none'),
         {'temperature': 0, 'max_tokens': 120}) AS ai_explanation,
       $llm_model AS ai_model, 'OPEN' AS queue_status, 'Staff accountant' AS owner_role, CURRENT_TIMESTAMP() AS ai_generated_at
FROM OPS.BANK_GL_MATCH m WHERE match_status <> 'MATCHED';

CREATE OR REPLACE TABLE OPS.EVAL_RECON_KEY (reference VARCHAR, expected_category VARCHAR);
INSERT INTO OPS.EVAL_RECON_KEY VALUES
 ('FEE-0112', 'Bank fee not booked'), ('FEE-0126', 'Bank fee not booked'), ('CHK-10452', 'Timing difference or outstanding item'),
 ('PMT-X001', 'Keying error'), ('INV-DUPL', 'Duplicate posting'), ('WIRE-UNK', 'Unidentified receipt');

INSERT INTO CTRL.AGENT_AUDIT_LOG (agent_name, action, object_ref, invoked_by_user, invoked_role, model, outcome, detail)
SELECT 'RECON_TRIAGE', 'CLASSIFY_AND_EXPLAIN', COALESCE(bank_line_id, gl_line_id), CURRENT_USER(), CURRENT_ROLE(), ai_model,
       'WROTE_SUGGESTION', ai_category
FROM OPS.RECON_EXCEPTIONS;

-- Intercompany: both sides must agree within 1,000 USD
CREATE OR REPLACE VIEW OPS.V_INTERCOMPANY_RECON AS
SELECT ic_id, period, from_entity, to_entity, description, from_booked_usd, to_booked_usd, from_booked_usd - to_booked_usd AS difference_usd,
       CASE WHEN to_booked_usd = 0 THEN 'COUNTERPARTY_NOT_BOOKED'
            WHEN ABS(from_booked_usd - to_booked_usd) <= 1000 THEN 'MATCHED' ELSE 'OUT_OF_TOLERANCE' END AS ic_status
FROM OPS.INTERCOMPANY;

-- ================================================================ 3) journal entries
CREATE OR REPLACE VIEW OPS.V_JE_FLAGS AS
WITH j AS (
  SELECT e.je_id, e.period, e.posted_ts, e.source, e.account_id, e.dept_id, e.amount_usd, e.prepared_by, e.approved_by, e.description,
         DAYOFWEEKISO(posted_ts) >= 6 AS f_weekend,
         HOUR(posted_ts) >= 20 OR HOUR(posted_ts) < 7 AS f_after_hours,
         amount_usd >= 10000 AND MOD(amount_usd, 1000) = 0 AS f_round_amount,
         source = 'MANUAL' AND account_id LIKE '4%' AS f_manual_revenue,
         prepared_by = approved_by AS f_self_approved,
         EXISTS (SELECT 1 FROM OPS.GL_JOURNAL_ENTRIES d
                 WHERE d.je_id <> e.je_id AND d.account_id = e.account_id AND d.amount_usd = e.amount_usd
                   AND d.prepared_by = e.prepared_by AND ABS(DATEDIFF('hour', d.posted_ts, e.posted_ts)) <= 24) AS f_possible_duplicate
  FROM OPS.GL_JOURNAL_ENTRIES e)
SELECT je_id, period, posted_ts, source, account_id, dept_id, amount_usd, prepared_by, approved_by, description, f_weekend, f_after_hours, f_round_amount, f_manual_revenue, f_self_approved, f_possible_duplicate, f_weekend::INT + f_after_hours::INT + f_round_amount::INT + f_manual_revenue::INT + f_self_approved::INT + f_possible_duplicate::INT AS risk_score,
       ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(
         IFF(f_weekend, 'weekend posting', NULL), IFF(f_after_hours, 'after hours', NULL), IFF(f_round_amount, 'round amount', NULL),
         IFF(f_manual_revenue, 'manual entry to revenue', NULL), IFF(f_self_approved, 'preparer approved own entry', NULL),
         IFF(f_possible_duplicate, 'possible duplicate', NULL)), ', ') AS flags
FROM j;

-- AI explanation only for flagged entries (4 rows)
CREATE OR REPLACE TABLE OPS.JE_REVIEW AS
SELECT je_id, posted_ts, source, account_id, dept_id, amount_usd, prepared_by, approved_by, description, risk_score, flags,
       AI_COMPLETE($llm_model,
         'You are an assistant controller reviewing journal entries for a SOX-compliant month-end close. In two short sentences, '
         || 'say why this entry is risky and what evidence the reviewer should request. Do not invent facts or amounts. Entry '
         || je_id || ': ' || description || '; source ' || source || '; account ' || account_id || '; amount USD ' || TO_VARCHAR(amount_usd)
         || '; posted ' || TO_VARCHAR(posted_ts) || '; preparer ' || prepared_by || '; approver ' || approved_by || '; rule flags: ' || flags,
         {'temperature': 0, 'max_tokens': 160}) AS ai_review_note,
       $llm_model AS ai_model, 'PENDING_REVIEW' AS review_status, CURRENT_TIMESTAMP() AS ai_generated_at
FROM OPS.V_JE_FLAGS WHERE risk_score >= 2;

INSERT INTO CTRL.AGENT_AUDIT_LOG (agent_name, action, object_ref, invoked_by_user, invoked_role, model, outcome, detail)
SELECT 'JE_REVIEWER', 'EXPLAIN_FLAGGED_JE', je_id, CURRENT_USER(), CURRENT_ROLE(), ai_model, 'WROTE_SUGGESTION', flags FROM OPS.JE_REVIEW;

-- Flux review: January 2027 vs December 2026 by P&L line (deterministic; thresholds 10% and 50K)
CREATE OR REPLACE VIEW OPS.V_FLUX AS
WITH m AS (
  SELECT a.pnl_line, a.account_type,
         SUM(IFF(g.period = '2027-01-01', g.amount_usd, 0)) AS jan_2027_usd,
         SUM(IFF(g.period = '2026-12-01', g.amount_usd, 0)) AS dec_2026_usd
  FROM CORE.FCT_GL_ACTUALS g JOIN CORE.DIM_ACCOUNT a USING (account_id)
  WHERE g.period IN ('2026-12-01', '2027-01-01') GROUP BY 1, 2)
SELECT pnl_line, account_type, jan_2027_usd, dec_2026_usd, jan_2027_usd - dec_2026_usd AS change_usd,
       ROUND((jan_2027_usd - dec_2026_usd) / NULLIF(ABS(dec_2026_usd), 0), 4) AS change_pct,
       ABS(jan_2027_usd - dec_2026_usd) > 50000 AND ABS((jan_2027_usd - dec_2026_usd) / NULLIF(ABS(dec_2026_usd), 0)) > 0.10 AS needs_explanation
FROM m;

-- ================================================================ 4) accounts payable
-- Three-way match: invoice vs PO (price, 2% tolerance) vs goods receipt (quantity)
CREATE OR REPLACE VIEW OPS.V_AP_THREE_WAY_MATCH AS
SELECT i.invoice_id, i.vendor_id, v.vendor_name, i.vendor_invoice_no, i.po_id, i.invoice_date, i.due_date, i.amount_usd,
       i.qty AS invoice_qty, r.qty_received, p.qty AS po_qty, i.unit_price_usd AS invoice_price, p.unit_price_usd AS po_price,
       CASE WHEN i.po_id IS NULL THEN 'NON_PO'
            WHEN r.po_id IS NULL THEN 'NO_RECEIPT'
            WHEN i.qty > r.qty_received THEN 'QTY_MISMATCH'
            WHEN ABS(i.unit_price_usd - p.unit_price_usd) / NULLIF(p.unit_price_usd, 0) > 0.02 THEN 'PRICE_VARIANCE'
            ELSE 'MATCHED' END AS match_status,
       ROUND(i.amount_usd - LEAST(i.qty, COALESCE(r.qty_received, 0)) * COALESCE(p.unit_price_usd, 0), 2) AS amount_at_risk_usd
FROM OPS.AP_INVOICES i
JOIN OPS.VENDORS v USING (vendor_id)
LEFT JOIN OPS.PURCHASE_ORDERS p ON p.po_id = i.po_id
LEFT JOIN OPS.GOODS_RECEIPTS r ON r.po_id = i.po_id;

-- Duplicate invoices: same vendor + same amount + same invoice number once punctuation and letters are stripped
CREATE OR REPLACE VIEW OPS.V_AP_DUPLICATES AS
SELECT a.invoice_id AS original_invoice_id, b.invoice_id AS suspect_invoice_id, a.vendor_id, a.amount_usd,
       a.vendor_invoice_no AS original_no, b.vendor_invoice_no AS suspect_no, a.invoice_date AS original_date, b.invoice_date AS suspect_date,
       'Same vendor, amount and normalized invoice number' AS rule
FROM OPS.AP_INVOICES a JOIN OPS.AP_INVOICES b
  ON a.vendor_id = b.vendor_id AND a.amount_usd = b.amount_usd AND a.invoice_id < b.invoice_id
 AND REGEXP_REPLACE(a.vendor_invoice_no, '[^0-9]', '') = REGEXP_REPLACE(b.vendor_invoice_no, '[^0-9]', '');

-- Received, not invoiced at January 31 -> accrual candidates (amounts from receipts x PO price)
CREATE OR REPLACE VIEW OPS.V_GRNI_ACCRUAL_CANDIDATES AS
SELECT p.po_id, p.vendor_id, v.vendor_name, p.account_id, p.dept_id, p.description, r.receipt_date, r.qty_received,
       ROUND(r.qty_received * p.unit_price_usd, 2) AS accrual_usd
FROM OPS.PURCHASE_ORDERS p
JOIN OPS.GOODS_RECEIPTS r USING (po_id)
JOIN OPS.VENDORS v USING (vendor_id)
WHERE r.receipt_date <= '2027-01-31'
  AND NOT EXISTS (SELECT 1 FROM OPS.AP_INVOICES i WHERE i.po_id = p.po_id);

-- AI_EXTRACT on invoice text, then tie back to the ERP invoice record
CREATE OR REPLACE TABLE OPS.AP_INVOICE_EXTRACT AS
SELECT d.invoice_id,
       AI_EXTRACT(
         text => d.document_text,
         responseFormat => {'vendor_name': 'Name of the vendor issuing the invoice',
                            'vendor_invoice_no': 'The invoice number printed on the invoice',
                            'invoice_date': 'Invoice date in YYYY-MM-DD',
                            'po_number': 'Purchase order reference, or None',
                            'total_due_usd': 'Total amount due in USD as a number',
                            'payment_terms_days': 'Payment terms in days as a number'}
       ) AS extracted,
       CURRENT_TIMESTAMP() AS ai_generated_at
FROM OPS.AP_INVOICE_DOCUMENTS d;

CREATE OR REPLACE VIEW OPS.V_AP_EXTRACT_TIEOUT AS
SELECT x.invoice_id, x.extracted:response:vendor_name::STRING AS extracted_vendor,
       x.extracted:response:vendor_invoice_no::STRING AS extracted_invoice_no,
       x.extracted:response:po_number::STRING AS extracted_po,
       TRY_TO_NUMBER(REPLACE(x.extracted:response:total_due_usd::STRING, ',', ''), 18, 2) AS extracted_total_usd,
       i.amount_usd AS erp_amount_usd, i.po_id AS erp_po_id,
       ABS(COALESCE(extracted_total_usd, -1) - i.amount_usd) <= 0.01 AS total_ties
FROM OPS.AP_INVOICE_EXTRACT x JOIN OPS.AP_INVOICES i USING (invoice_id);

INSERT INTO CTRL.AGENT_AUDIT_LOG (agent_name, action, object_ref, invoked_by_user, invoked_role, model, outcome, detail)
SELECT 'AP_EXTRACTOR', 'AI_EXTRACT_INVOICE', invoice_id, CURRENT_USER(), CURRENT_ROLE(), 'AI_EXTRACT', 'WROTE_EXTRACT', NULL FROM OPS.AP_INVOICE_EXTRACT;

-- ================================================================ 5) collections
CREATE OR REPLACE VIEW OPS.V_AR_AGING AS
WITH paid AS (SELECT ar_invoice_id, SUM(amount_usd) AS paid_usd FROM OPS.AR_PAYMENTS GROUP BY 1)
SELECT i.ar_invoice_id, i.customer_id, i.invoice_date, i.due_date, i.amount_usd, i.billing_type, COALESCE(p.paid_usd, 0) AS paid_usd, i.amount_usd - COALESCE(p.paid_usd, 0) AS open_usd,
       GREATEST(DATEDIFF('day', i.due_date, '2027-01-31'::DATE), 0) AS days_past_due,
       CASE WHEN i.due_date >= '2027-01-31' THEN 'Current'
            WHEN DATEDIFF('day', i.due_date, '2027-01-31') <= 30 THEN '1-30'
            WHEN DATEDIFF('day', i.due_date, '2027-01-31') <= 60 THEN '31-60'
            WHEN DATEDIFF('day', i.due_date, '2027-01-31') <= 90 THEN '61-90' ELSE '90+' END AS aging_bucket,
       COALESCE(p.paid_usd, 0) > 0 AND COALESCE(p.paid_usd, 0) < i.amount_usd AS partially_paid
FROM OPS.AR_INVOICES i LEFT JOIN paid p USING (ar_invoice_id)
WHERE i.amount_usd - COALESCE(p.paid_usd, 0) > 0.005;

-- Score 0-100: lateness 40, size 30, renewal within 6 months 15, partial-payment history 15
CREATE OR REPLACE VIEW OPS.V_COLLECTIONS_PRIORITY AS
SELECT a.ar_invoice_id, a.customer_id, c.size_tier, c.billing_model, a.billing_type, a.due_date, a.days_past_due, a.aging_bucket, a.open_usd,
       b.months_to_renewal,
       ROUND(40 * LEAST(a.days_past_due / 90, 1) + 30 * LEAST(a.open_usd / 250000, 1)
             + 15 * IFF(COALESCE(b.months_to_renewal, 99) <= 6, 1, 0) + 15 * IFF(a.partially_paid, 1, 0), 1) AS priority_score,
       CASE WHEN a.days_past_due = 0 THEN 'Monitor' WHEN a.days_past_due <= 30 THEN 'Friendly reminder'
            WHEN a.days_past_due <= 60 THEN 'Call AP contact' ELSE 'Escalate to account owner' END AS next_action
FROM OPS.V_AR_AGING a
JOIN CORE.DIM_CUSTOMER c USING (customer_id)
LEFT JOIN CORE.FCT_CAPACITY_BALANCES b USING (customer_id);

-- Agent-drafted dunning emails for the top 5 past-due invoices. Stored as DRAFT only:
-- there is no email integration in this project, so nothing can be sent.
CREATE OR REPLACE TABLE OPS.DUNNING_DRAFTS AS
SELECT ar_invoice_id, customer_id, open_usd, days_past_due, priority_score,
       AI_COMPLETE($llm_model,
         'Draft a short, polite collections email (subject line, then under 110 words) from the Accounts Receivable team of '
         || 'Snowflake Jr. (Demo), a fictional company, to the accounts payable team of customer ' || customer_id || '. Invoice '
         || ar_invoice_id || ' has ' || TO_VARCHAR(open_usd, '999,999,990.00') || ' USD open and is ' || days_past_due || ' days past due. '
         || 'Tone: ' || IFF(days_past_due > 60, 'firm but courteous; ask for a payment date this week', 'friendly reminder') || '. '
         || 'Do not threaten, do not mention legal action, do not invent any other amounts. Sign as "Accounts Receivable".',
         {'temperature': 0.2, 'max_tokens': 300}) AS draft_text,
       $llm_model AS ai_model, 'DRAFT' AS status, 'AR / collections analyst' AS reviewer_role, CURRENT_TIMESTAMP() AS ai_generated_at
FROM OPS.V_COLLECTIONS_PRIORITY WHERE days_past_due > 0
QUALIFY ROW_NUMBER() OVER (ORDER BY priority_score DESC, ar_invoice_id) <= 5;

INSERT INTO CTRL.AGENT_AUDIT_LOG (agent_name, action, object_ref, invoked_by_user, invoked_role, model, outcome, detail)
SELECT 'COLLECTIONS_DRAFTER', 'DRAFT_DUNNING_EMAIL', ar_invoice_id, CURRENT_USER(), CURRENT_ROLE(), ai_model, 'DRAFT_ONLY_NOT_SENT', customer_id
FROM OPS.DUNNING_DRAFTS;

-- ================================================================ 6) revenue (ASC 606 framing, light)
-- Capacity contracts: consideration is a stand-ready obligation to provide platform usage; revenue is recognized as
-- credits are consumed (usage-based, not ratable). Prepaid capacity is a contract liability (deferred revenue). Unused
-- capacity that expires without rollover is recognized when the right lapses; here we only flag the expected amount.
CREATE OR REPLACE VIEW OPS.V_CAPACITY_DRAWDOWN AS
WITH t3m AS (
  SELECT customer_id, AVG(product_rev_usd) AS avg_monthly_consumption_usd
  FROM CORE.FCT_CONSUMPTION WHERE month BETWEEN '2026-11-01' AND '2027-01-01' GROUP BY 1)
SELECT b.customer_id, b.contract_id, b.remaining_commit_usd, b.prepaid_balance_usd, b.months_to_renewal,
       ROUND(COALESCE(t.avg_monthly_consumption_usd, 0), 2) AS avg_monthly_consumption_usd,
       ROUND(COALESCE(t.avg_monthly_consumption_usd, 0) * b.months_to_renewal, 2) AS projected_consumption_to_renewal_usd,
       ROUND(GREATEST(b.remaining_commit_usd - COALESCE(t.avg_monthly_consumption_usd, 0) * b.months_to_renewal, 0), 2) AS expected_unused_capacity_usd,
       ROUND(GREATEST(COALESCE(t.avg_monthly_consumption_usd, 0) * b.months_to_renewal - b.remaining_commit_usd, 0), 2) AS expected_overage_usd
FROM CORE.FCT_CAPACITY_BALANCES b LEFT JOIN t3m t USING (customer_id);

-- ================================================================ 7) process mining lite (procure to pay)
CREATE OR REPLACE VIEW OPS.V_P2P_TRANSITIONS AS
SELECT case_id, activity,
       LAG(activity) OVER (PARTITION BY case_id ORDER BY event_ts) AS previous_activity,
       ROUND(DATEDIFF('hour', LAG(event_ts) OVER (PARTITION BY case_id ORDER BY event_ts), event_ts) / 24, 1) AS wait_days
FROM OPS.P2P_EVENT_LOG;

CREATE OR REPLACE VIEW OPS.V_P2P_BOTTLENECKS AS
SELECT previous_activity || ' -> ' || activity AS step, COUNT(*) AS cases,
       ROUND(AVG(wait_days), 1) AS avg_wait_days, ROUND(MEDIAN(wait_days), 1) AS median_wait_days, MAX(wait_days) AS max_wait_days
FROM OPS.V_P2P_TRANSITIONS WHERE previous_activity IS NOT NULL GROUP BY 1;

CREATE OR REPLACE VIEW OPS.V_P2P_CASES AS
SELECT case_id,
       MIN(event_ts) AS started_at, MAX(event_ts) AS last_event_at,
       ROUND(DATEDIFF('hour', MIN(event_ts), MAX(event_ts)) / 24, 1) AS cycle_days,
       LISTAGG(activity, ' > ') WITHIN GROUP (ORDER BY event_ts) AS variant,
       COUNT_IF(activity = 'Resolve match exception') > 0 AS had_exception,
       COUNT_IF(activity = 'Pay invoice') > 0 AS paid
FROM OPS.P2P_EVENT_LOG GROUP BY case_id;

CREATE OR REPLACE VIEW OPS.V_P2P_KPIS AS
SELECT COUNT(*) AS cases, COUNT_IF(paid) AS paid_cases,
       ROUND(AVG(IFF(paid, cycle_days, NULL)), 1) AS avg_req_to_pay_days,
       ROUND(COUNT_IF(paid AND NOT had_exception) / NULLIF(COUNT_IF(paid), 0), 3) AS touchless_rate,
       COUNT(DISTINCT variant) AS variants
FROM OPS.V_P2P_CASES;

-- quick look
SELECT * FROM OPS.V_CLOSE_KPIS;
SELECT * FROM OPS.V_RECON_SUMMARY;
SELECT match_status, COUNT(*) FROM OPS.V_AP_THREE_WAY_MATCH GROUP BY 1 ORDER BY 2 DESC;
SELECT * FROM OPS.V_P2P_BOTTLENECKS ORDER BY avg_wait_days DESC LIMIT 5;
