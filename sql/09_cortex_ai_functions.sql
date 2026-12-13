/* =====================================================================
   09_cortex_ai_functions.sql  --  run as FPA_ADMIN
   Cortex AI SQL functions on FP&A work:
     AI_COMPLETE : CFO-ready variance commentary (structured output) for
                   FY2027 actual vs budget, grounded only in the numbers.
     AI_CLASSIFY : which documents change revenue, hosting cost or neither.
     AI_EXTRACT  : capacity commitment, term, edition, rollover and overage
                   terms from order-form text.
     AI_AGG      : one consumption-risk memo across pricing, contract and
                   consumption notes.
   Controls: AI output lands in its own tables with model + timestamp and
   status PENDING_REVIEW; facts are never overwritten (FPA-001).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.AI;

-- claude-sonnet-4-5 needs cross-region inference from us-west-2; fallback: 'llama3.3-70b'
SET llm_model = 'claude-sonnet-4-5';
SELECT AI_COMPLETE($llm_model, 'Reply with the single word: ready') AS smoke_test;

-- Documents into AI (search corpus) -------------------------------------
CREATE OR REPLACE TABLE AI.FPA_DOCUMENTS CHANGE_TRACKING = TRUE AS SELECT doc_id, doc_type, published_date, title, body FROM FPA_LAB.RAW.FPA_DOCUMENTS;
CREATE OR REPLACE TABLE AI.CONTRACTS AS SELECT contract_id, counterparty, contract_text FROM FPA_LAB.RAW.CONTRACTS;

-- 1) Variance table (deterministic) ------------------------------------
-- Make sure the dynamic table includes the January 2027 close before the variance is materialized.
ALTER DYNAMIC TABLE FPA_LAB.CORE.DT_PNL_MONTHLY REFRESH;
CREATE OR REPLACE TABLE AI.VARIANCE_FY2027 AS
SELECT pnl_line, account_type,
       ROUND(SUM(actual_usd), 2) AS actual_usd,
       ROUND(SUM(budget_usd), 2) AS budget_usd,
       ROUND(SUM(actual_usd) - SUM(budget_usd), 2) AS variance_usd,
       ROUND((SUM(actual_usd) - SUM(budget_usd)) / NULLIF(SUM(budget_usd), 0), 4) AS variance_pct
FROM FPA_LAB.CORE.DT_PNL_MONTHLY
WHERE fiscal_year = 2027
GROUP BY pnl_line, account_type;

SELECT * FROM AI.VARIANCE_FY2027 ORDER BY ABS(variance_usd) DESC;

-- 2) AI_COMPLETE: commentary for material lines (>2.5% and >100K, per FPA-001) -> 4 lines
CREATE OR REPLACE TABLE AI.VARIANCE_COMMENTARY AS
WITH material AS (
  SELECT pnl_line, account_type, actual_usd, budget_usd, variance_usd, variance_pct FROM AI.VARIANCE_FY2027 WHERE ABS(variance_pct) > 0.025 AND ABS(variance_usd) > 100000
),
notices AS (
  SELECT LISTAGG(doc_id || ': ' || title || ' - ' || body, ' | ') AS doc_context
  FROM AI.FPA_DOCUMENTS WHERE doc_type = 'CONSUMPTION_NOTE'
)
SELECT m.pnl_line, m.actual_usd, m.budget_usd, m.variance_usd, m.variance_pct,
       AI_COMPLETE(
         model => $llm_model,
         prompt => 'You are an FP&A director writing FY2027 actual-vs-budget commentary for the CFO of a fictional '
                || 'consumption-priced cloud data platform company. Revenue is recognized as customers consume credits; '
                || 'cost of revenue is mostly hyperscaler hosting. Use ONLY the facts given; do not invent numbers. '
                || 'Revenue lines: positive variance is favorable. Cost lines (COGS, OPEX): positive variance is unfavorable. '
                || 'Line: ' || m.pnl_line || ' (' || m.account_type || '). Actual USD ' || TO_VARCHAR(m.actual_usd)
                || '; Budget USD ' || TO_VARCHAR(m.budget_usd) || '; Variance USD ' || TO_VARCHAR(m.variance_usd)
                || '; Variance pct ' || TO_VARCHAR(ROUND(m.variance_pct * 100, 1)) || '. '
                || 'Context available: ' || n.doc_context,
         model_parameters => {'temperature': 0, 'max_tokens': 600},
         response_format => TYPE OBJECT(
           favorable BOOLEAN, headline STRING, driver STRING, recommended_action STRING, confidence STRING)
       ) AS ai_output,
       $llm_model AS ai_model, CURRENT_TIMESTAMP() AS ai_generated_at, 'PENDING_REVIEW' AS review_status
FROM material m CROSS JOIN notices n;

SELECT pnl_line, variance_usd,
       TO_VARIANT(ai_output):favorable::BOOLEAN AS favorable,
       TO_VARIANT(ai_output):headline::STRING   AS headline,
       TO_VARIANT(ai_output):driver::STRING     AS driver,
       TO_VARIANT(ai_output):recommended_action::STRING AS action
FROM AI.VARIANCE_COMMENTARY ORDER BY ABS(variance_usd) DESC;

-- 3) AI_CLASSIFY: what does each document move? ------------------------
CREATE OR REPLACE TABLE AI.DOC_IMPACT_CLASS AS
SELECT doc_id, title,
       AI_CLASSIFY(
         body,
         [
           {'label': 'Changes product revenue',  'description': 'Affects consumption, credits, price per credit, edition mix or AI usage revenue'},
           {'label': 'Changes hosting cost',     'description': 'Affects cloud infrastructure cost per credit or storage cost'},
           {'label': 'Contract or billing terms','description': 'Capacity commitments, billing, rollover, renewals, RPO or revenue recognition'},
           {'label': 'Internal policy only',     'description': 'Finance process, access control or definitions without a direct financial effect'}
         ],
         {'task_description': 'Classify which part of a consumption-priced data platform P&L a finance document affects'}
       ):labels[0]::STRING AS impact,
       CURRENT_TIMESTAMP() AS ai_generated_at
FROM AI.FPA_DOCUMENTS;

CREATE OR REPLACE TABLE AI.EVAL_DOC_KEY (doc_id VARCHAR, expected_impact VARCHAR);
INSERT INTO AI.EVAL_DOC_KEY VALUES
 ('PRC-001','Changes product revenue'), ('CON-OPT-001','Changes product revenue'),
 ('CON-OPT-002','Changes product revenue'), ('CON-OPT-003','Changes hosting cost'),
 ('CAP-001','Contract or billing terms'), ('CAP-002','Contract or billing terms'),
 ('FIN-003','Internal policy only');

SELECT COUNT(*) AS graded, COUNT_IF(c.impact = k.expected_impact) AS correct,
       ROUND(100 * correct / NULLIF(graded, 0), 1) AS accuracy_pct
FROM AI.DOC_IMPACT_CLASS c JOIN AI.EVAL_DOC_KEY k USING (doc_id);

-- 4) AI_EXTRACT: capacity order-form terms -------------------------------
CREATE OR REPLACE TABLE AI.CONTRACT_TERMS AS
SELECT contract_id, counterparty,
       AI_EXTRACT(
         text => contract_text,
         responseFormat => {'capacity_commitment_usd': 'Total capacity commitment in USD as a number (for an amendment, the added amount), or None',
                            'annual_invoice_usd': 'Amount invoiced each year in advance in USD as a number, or None',
                            'term_months': 'Contract term in months as a number, or None',
                            'start_date': 'Start or effective date in YYYY-MM-DD, or None',
                            'edition': 'Edition: Standard, Enterprise or Business Critical',
                            'cloud_region': 'Cloud provider and region',
                            'rollover_allowed': 'Yes if unused capacity can roll over, else No',
                            'overage_terms': 'How usage above the capacity is billed',
                            'churn_risk': 'Yes if this is a non-renewal or move to on-demand, else No'}
       ) AS extracted,
       CURRENT_TIMESTAMP() AS ai_generated_at
FROM AI.CONTRACTS;

SELECT contract_id, counterparty,
       extracted:response:capacity_commitment_usd::STRING AS capacity_commitment_usd,
       extracted:response:term_months::STRING             AS term_months,
       extracted:response:edition::STRING                 AS edition,
       extracted:response:rollover_allowed::STRING        AS rollover_allowed,
       extracted:response:overage_terms::STRING           AS overage_terms,
       extracted:response:churn_risk::STRING              AS churn_risk
FROM AI.CONTRACT_TERMS ORDER BY contract_id;
-- Expected commitments: OF-0001 3600000 (36 mo, Business Critical, rollover Yes), 0002 420000 (12, Enterprise, No),
-- 0003 150000 (24, Standard, Yes), 0004 250000 (amendment, Enterprise, Yes), 0005 8000000 (48, Business Critical, Yes),
-- 0006 90000 (12, Standard, No); churn_risk Yes on OF-0006 only

-- 5) AI_AGG: one consumption-risk memo -----------------------------------
SELECT AI_AGG(
         doc_id || ' ' || title || ': ' || body,
         'Write a 5-bullet memo for the CFO of a fictional consumption-priced data platform on the biggest risks and '
         || 'upsides to next year''s product revenue and product gross margin: consumption optimization, price per '
         || 'credit, hosting cost and AI usage. Cite document ids. Plain language.'
       ) AS consumption_memo
FROM AI.FPA_DOCUMENTS WHERE doc_type IN ('PRICING_POLICY', 'CONTRACT_TERMS', 'CONSUMPTION_NOTE');
