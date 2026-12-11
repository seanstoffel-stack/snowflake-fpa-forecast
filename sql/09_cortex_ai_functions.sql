/* =====================================================================
   09_cortex_ai_functions.sql  --  run as FPA_ADMIN
   Cortex AI SQL functions on FP&A work:
     AI_COMPLETE : CFO-ready variance commentary (structured output) for
                   FY2026 actual vs budget, grounded only in the numbers.
     AI_CLASSIFY : which tariff notices affect our hardware cost.
     AI_EXTRACT  : ACV, term, escalator from contract text.
     AI_AGG      : one tariff-exposure memo across all notices.
   Controls: AI output lands in its own tables with model + timestamp and
   status PENDING_REVIEW; facts are never overwritten (POL-FPA-001).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.AI;

-- claude-sonnet-4-5 needs cross-region inference from us-west-2; fallback: 'llama3.3-70b'
SET llm_model = 'claude-sonnet-4-5';
SELECT AI_COMPLETE($llm_model, 'Reply with the single word: ready') AS smoke_test;

-- Documents into AI (search corpus) -------------------------------------
CREATE OR REPLACE TABLE AI.FPA_DOCUMENTS CHANGE_TRACKING = TRUE AS SELECT * FROM FPA_LAB.RAW.FPA_DOCUMENTS;
CREATE OR REPLACE TABLE AI.CONTRACTS AS SELECT * FROM FPA_LAB.RAW.CONTRACTS;

-- 1) Variance table (deterministic) ------------------------------------
CREATE OR REPLACE TABLE AI.VARIANCE_FY2026 AS
SELECT pnl_line, account_type,
       ROUND(SUM(actual_usd), 2) AS actual_usd,
       ROUND(SUM(budget_usd), 2) AS budget_usd,
       ROUND(SUM(actual_usd) - SUM(budget_usd), 2) AS variance_usd,
       ROUND((SUM(actual_usd) - SUM(budget_usd)) / NULLIF(SUM(budget_usd), 0), 4) AS variance_pct
FROM FPA_LAB.CORE.DT_PNL_MONTHLY
WHERE fiscal_year = 2026
GROUP BY pnl_line, account_type;

SELECT * FROM AI.VARIANCE_FY2026 ORDER BY ABS(variance_usd) DESC;

-- 2) AI_COMPLETE: commentary for material lines (>2.5% and >100K, per POL-FPA-001) -> 5 lines
CREATE OR REPLACE TABLE AI.VARIANCE_COMMENTARY AS
WITH material AS (
  SELECT * FROM AI.VARIANCE_FY2026 WHERE ABS(variance_pct) > 0.025 AND ABS(variance_usd) > 100000
),
notices AS (
  SELECT LISTAGG(doc_id || ': ' || title, '; ') AS tariff_context FROM AI.FPA_DOCUMENTS WHERE doc_type = 'TARIFF_NOTICE'
)
SELECT m.pnl_line, m.actual_usd, m.budget_usd, m.variance_usd, m.variance_pct,
       AI_COMPLETE(
         model => $llm_model,
         prompt => 'You are an FP&A director writing FY2026 actual-vs-budget commentary for the CFO of a fictional '
                || 'simulation software company that also sells hardware. Use ONLY the facts given; do not invent numbers. '
                || 'Revenue lines: positive variance is favorable. Cost lines (COGS, OPEX): positive variance is unfavorable. '
                || 'Line: ' || m.pnl_line || ' (' || m.account_type || '). Actual USD ' || TO_VARCHAR(m.actual_usd)
                || '; Budget USD ' || TO_VARCHAR(m.budget_usd) || '; Variance USD ' || TO_VARCHAR(m.variance_usd)
                || '; Variance pct ' || TO_VARCHAR(ROUND(m.variance_pct * 100, 1)) || '. '
                || 'Context available: ' || n.tariff_context,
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

-- 3) AI_CLASSIFY: tariff notice impact -----------------------------------
CREATE OR REPLACE TABLE AI.TARIFF_NOTICE_CLASS AS
SELECT doc_id, title,
       AI_CLASSIFY(
         body,
         [
           {'label': 'Raises our hardware cost',   'description': 'Increases duty or cost on edge computing units or sensor modules we import from lane A'},
           {'label': 'Could lower our hardware cost', 'description': 'Exclusion, exemption or duty-free route we might use'},
           {'label': 'Compliance only',            'description': 'Documentation or process change without a direct rate change'},
           {'label': 'Not applicable',             'description': 'Does not affect hardware imports, for example software or services'}
         ],
         {'task_description': 'Classify how a trade notice affects the landed cost of imported hardware'}
       ):labels[0]::STRING AS impact,
       CURRENT_TIMESTAMP() AS ai_generated_at
FROM AI.FPA_DOCUMENTS WHERE doc_type = 'TARIFF_NOTICE';

CREATE OR REPLACE TABLE AI.EVAL_TARIFF_KEY (doc_id VARCHAR, expected_impact VARCHAR);
INSERT INTO AI.EVAL_TARIFF_KEY VALUES
 ('TN-2025-014','Raises our hardware cost'), ('TN-2026-031','Raises our hardware cost'),
 ('TN-2026-044','Could lower our hardware cost'), ('TN-2026-052','Could lower our hardware cost'),
 ('TN-2026-058','Raises our hardware cost'), ('TN-2026-061','Not applicable');

SELECT COUNT(*) AS graded, COUNT_IF(c.impact = k.expected_impact) AS correct,
       ROUND(100 * correct / NULLIF(graded, 0), 1) AS accuracy_pct
FROM AI.TARIFF_NOTICE_CLASS c JOIN AI.EVAL_TARIFF_KEY k USING (doc_id);

-- 4) AI_EXTRACT: contract terms -----------------------------------------
CREATE OR REPLACE TABLE AI.CONTRACT_TERMS AS
SELECT contract_id, counterparty,
       AI_EXTRACT(
         text => contract_text,
         responseFormat => {'acv_usd': 'Annual contract value in USD as a number, or None',
                            'term_months': 'Contract term in months as a number, or None',
                            'start_date': 'Start or effective date in YYYY-MM-DD, or None',
                            'escalator_pct': 'Annual price escalator percent as a number, or None',
                            'plan': 'Plan tier: SMB, Mid-market or Enterprise',
                            'churn_risk': 'Yes if this is a non-renewal or termination right, else No'}
       ) AS extracted,
       CURRENT_TIMESTAMP() AS ai_generated_at
FROM AI.CONTRACTS;

SELECT contract_id, counterparty,
       extracted:response:acv_usd::STRING       AS acv_usd,
       extracted:response:term_months::STRING   AS term_months,
       extracted:response:escalator_pct::STRING AS escalator_pct,
       extracted:response:churn_risk::STRING    AS churn_risk
FROM AI.CONTRACT_TERMS ORDER BY contract_id;
-- Expected ACVs: CTR-0001 214000, 0002 81500, 0003 26400, 0004 102700, 0005 189000, 0006 23900; churn_risk Yes on 0002 and 0006

-- 5) AI_AGG: one memo across all notices --------------------------------
SELECT AI_AGG(
         title || ': ' || body,
         'Write a 5-bullet tariff exposure memo for the CFO of a company that imports edge computing units and '
         || 'sensor modules from lane A and could move production to lane B. Cite notice ids. Plain language.'
       ) AS tariff_memo
FROM AI.FPA_DOCUMENTS WHERE doc_type = 'TARIFF_NOTICE';
