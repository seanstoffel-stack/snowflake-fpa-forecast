/* =====================================================================
   12_agent.sql  --  run as FPA_ADMIN
   Cortex Agent "FP&A Copilot" with three tools:
     fpa_analyst    cortex_analyst_text_to_sql -> AI.FPA_SEMANTIC_VIEW
     doc_search     cortex_search              -> AI.FPA_DOC_SEARCH
     scenario_model generic (stored procedure) -> PLAN.SCENARIO_SUMMARY
   Read-only: no tool can write. Viewer gets USAGE.
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.AI;

CREATE OR REPLACE AGENT FPA_LAB.AI.FPA_AGENT
  COMMENT = 'FP&A copilot (read-only): plan vs actuals, tariff scenarios, policy (synthetic company)'
  PROFILE = '{"display_name": "FP&A Copilot", "color": "blue"}'
  FROM SPECIFICATION
  $$
  models:
    orchestration: claude-sonnet-4-5

  orchestration:
    budget:
      seconds: 90
      tokens: 20000

  instructions:
    orchestration: >
      You support the FP&A team of a fictional simulation software company that also sells
      edge appliances and sensor kits. For historical actuals, the FY2026 budget, variances,
      ARR or the base FY2027-FY2029 forecast use fpa_analyst. For tariff notices, pricing
      rules or FP&A policy use doc_search. For any what-if (different tariff rate, price change,
      extra headcount, churn rate, or moving hardware to sourcing lane B) call scenario_model and
      compare to the base case (call it once with the plan values: tariff_rate 0.35, price_change 0,
      headcount_change 0, churn_rate 0.08, sourcing_lane 0). Always pass all five inputs. Rates are decimals: 50% = 0.5.
    response: >
      Lead with the answer and the dollar impact, then a short table. Say which tool each number came
      from and cite doc_id for any policy or notice. All data is synthetic. Never claim to have changed
      a plan or data; you can only analyze and recommend.
    sample_questions:
      - question: "What was the FY2026 hardware COGS variance to budget, and why?"
      - question: "If the tariff goes to 50%, what happens to FY2027 EBITDA and gross margin?"
      - question: "At what tariff rate does moving hardware to lane B break even, and what does policy require to approve it?"
      - question: "How did ARR by segment change during 2026?"

  tools:
    - tool_spec:
        type: "cortex_analyst_text_to_sql"
        name: "fpa_analyst"
        description: "Text-to-SQL over governed P&L data: actuals 2023-2026, FY2026 budget, FY2027-2029 base forecast, and ARR and customers by segment."
    - tool_spec:
        type: "cortex_search"
        name: "doc_search"
        description: "Searches synthetic tariff notices and the company's pricing and FP&A policies."
    - tool_spec:
        type: "generic"
        name: "scenario_model"
        description: "Runs the driver-based forecast for a what-if and returns FY2027-FY2029 revenue, gross margin, EBITDA, tariff cost, ending ARR and cash, plus the breakeven tariff for lane B. Always pass all five inputs; use the plan value for any input the user did not change."
        input_schema:
          type: "object"
          properties:
            tariff_rate:
              type: "number"
              description: "Lane A tariff as a decimal, e.g. 0.5 for 50%. Plan value 0.35."
            price_change:
              type: "number"
              description: "Price change on new subscriptions and hardware as a decimal, e.g. 0.05. Plan value 0."
            headcount_change:
              type: "number"
              description: "Extra heads versus plan from January FY2027, e.g. 5 or -5. Plan value 0."
            churn_rate:
              type: "number"
              description: "Annual logo churn on opening ARR as a decimal. Plan value 0.08."
            sourcing_lane:
              type: "number"
              description: "0 = lane A (current contract manufacturer), 1 = lane B (alternate). Plan value 0."
          required: ["tariff_rate", "price_change", "headcount_change", "churn_rate", "sourcing_lane"]

  tool_resources:
    fpa_analyst:
      semantic_view: "FPA_LAB.AI.FPA_SEMANTIC_VIEW"
      execution_environment:
        type: "warehouse"
        warehouse: "FPA_WH"
    doc_search:
      search_service: "FPA_LAB.AI.FPA_DOC_SEARCH"
      max_results: 4
      id_column: "doc_id"
      title_column: "title"
    scenario_model:
      type: "procedure"
      identifier: "FPA_LAB.PLAN.SCENARIO_SUMMARY"
      execution_environment:
        type: "warehouse"
        warehouse: "FPA_WH"
  $$;

DESCRIBE AGENT FPA_LAB.AI.FPA_AGENT;
GRANT USAGE ON AGENT FPA_LAB.AI.FPA_AGENT TO ROLE FPA_VIEWER;

WITH r AS (
  SELECT TRY_PARSE_JSON(SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'FPA_LAB.AI.FPA_AGENT',
    $${"messages": [{"role": "user", "content": [{"type": "text",
        "text": "If the tariff goes to 50%, what happens to FY2027 EBITDA versus the base plan?"}]}]}$$
  )) AS resp
)
SELECT c.value:text::STRING AS answer
FROM r, LATERAL FLATTEN(input => r.resp:content) c
WHERE c.value:type::STRING = 'text';
-- Expected: FY2027 EBITDA about -2.64M at 50% vs about -2.27M base (about 368K worse); tariff cost 1.23M vs 0.86M.
