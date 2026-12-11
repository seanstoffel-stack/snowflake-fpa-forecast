# Snowflake FP&A Forecast: consumption-model plan + ML + Cortex AI

Author: Sean Stoffel, 20/20 Solutions ([2020solutions.ai](https://2020solutions.ai))

> **All data is synthetic.** "Snowflake Jr. (Demo)" is a fictional ~100-person company, modeled on the
> consumption business model Snowflake describes in its public filings; all numbers are synthetic.
> Customers, contracts, order forms and employees are invented (Microsoft-style sample names).
>
> Snowflake Jr. is a fictional demo company modeled on Snowflake's publicly described business model; all data is synthetic and it is not affiliated with or endorsed by Snowflake Inc.

## The business story
Snowflake Jr. (Demo) sells a cloud data platform with **consumption-based pricing**, the way Snowflake
describes its own model in its 10-K and 10-Q filings:

* **Capacity contracts.** Most customers sign 1–4 year capacity commitments, invoiced **annually in
  advance**. The prepaid amount sits in **deferred revenue**; it is drawn down as the customer consumes.
* **Product revenue is recognized on consumption** of compute (credits), storage (per TB) and data
  transfer, not ratably. Consumption above the commitment is billed in arrears; unused capacity can
  **roll over** only if the customer renews with an equal or larger commitment.
* **On-demand** customers pay list price monthly in arrears (a few percent of revenue).
* **Professional services** are a small line (about 4% here).
* **Price per credit** depends on edition (Standard / Enterprise / Business Critical) and cloud region.
* **Cost of product revenue** is mostly hyperscaler hosting (AWS, Azure, GCP), plus GPU inference for AI
  services and support/SRE people.
* Opex is Sales & Marketing, R&D and G&A for ~100 people; stock-based compensation is shown separately
  and excluded from non-GAAP operating income.

The CFO wants a FY2027–FY2029 plan that answers: *what happens to product revenue, NRR, gross margin and
free cash flow if customers optimize, if pricing or edition mix shifts, if hosting gets more expensive,
if AI usage ramps faster, or if our largest customer downsells?* This repo builds the whole answer inside
Snowflake: data load, governed model, a Snowpark driver model, ML forecasts, AI commentary, a semantic
layer, search, an agent and an app.

| Size (kept small on purpose) | |
|---|---|
| Employees | 100 (Sales 22, Marketing 8, R&D 38, Support/SRE 10, Prof. services 6, G&A 16) |
| Customers | 386 ever, 319 active at Dec 2026 (274 capacity, 45 on-demand) |
| History | 48 months (Jan 2023 – Dec 2026) |
| Largest table | 10,277 customer-month consumption rows |
| Revenue | FY2026 $48.3M (product $46.5M) |
| Total data | ~1 MB of CSV |

Fiscal years are calendar years for simplicity (Snowflake's fiscal year ends January 31).

### Public sources used for the business model (definitions only; no numbers are copied)
| Source | What it was used for |
|---|---|
| Snowflake Inc. Form 10-K for fiscal 2026 (filed 2026-03-20): <https://www.sec.gov/Archives/edgar/data/1640147/000164014726000008/snow-20260131.htm> | Product revenue on consumption; capacity contracts of 1–4 years billed annually in advance; rollover; on-demand in arrears; NRR, $1M-customer and Forbes Global 2000 definitions; RPO definition; cost of revenue = third-party cloud infrastructure + support personnel |
| Snowflake Inc. Form 10-Q for the quarter ended 2026-10-31 (filed 2026-12-04): <https://www.sec.gov/Archives/edgar/data/1640147/000164014726000051/snow-20261031.htm> | Current RPO (portion expected in the next 12 months) and weighted remaining life; AI/GPU costs in cost of revenue; free cash flow definition |
| Snowflake Inc. Form 10-K for fiscal 2025: <https://www.sec.gov/Archives/edgar/data/1640147/000164014725000052/snow-20250131.htm> | Consumption optimization and seasonality (holiday consumption dip, FCF highest in Q1/Q4) |
| Snowflake Service Consumption Table: <https://www.snowflake.com/legal-files/CreditConsumptionTable.pdf> | Shape of the price list: on-demand price per credit by edition and region, storage per TB per month |

How the demo applies those definitions:
* **NRR** = this year's product revenue from capacity customers active at the start of the prior year,
  divided by their prior-year product revenue; churned customers count as zero (the 10-K uses the same
  cohort logic over a trailing two-year window).
* **Customers > $1M** = capacity customers with trailing-12-month product revenue above $1M.
* **G2000 customers** = customers flagged as (fictional) Forbes Global 2000 members.
* **RPO** = deferred revenue + committed capacity not yet invoiced (on-demand excluded). **cRPO** = the
  part expected to be consumed in the next 12 months.
* **FCF** = operating cash flow − capital expenditures.

## Architecture
```mermaid
flowchart LR
  subgraph Repo[GitHub repo]
    CSV[data/*.csv] --- PY[snowpark/fpa_model.py] --- APPSRC[streamlit/fpa_app.py]
  end
  CSV -->|Git clone + COPY FILES| STG[(RAW.LANDING stage)]
  STG -->|COPY INTO| RAW[(RAW tables)]
  RAW --> CORE[(CORE facts & dims)]
  RAW -->|stream + task MERGE| CORE
  CORE -->|dynamic table| DT[(DT_PNL_MONTHLY)]
  CORE --> GOV[[masking + row access + secure views]]
  CORE --> PLAN[(PLAN drivers / opening customers)]
  PLAN --> SP{{Snowpark proc FORECAST_SCENARIO}}
  SP --> FB[(FORECAST_BASE)]
  PLAN -. clone / time travel .-> SNAP[(plan snapshots)]
  CORE --> ML{{ML FORECAST + ANOMALY_DETECTION}}
  DT --> AIF{{AI_COMPLETE / AI_CLASSIFY / AI_EXTRACT / AI_AGG}}
  FB --> SV[[Semantic view]]
  DT --> SV
  DOCS[(pricing, contract and consumption docs)] --> CS{{Cortex Search}}
  SV --> AG((Cortex Agent))
  CS --> AG
  SP --> AG
  AG --> APP[Streamlit app]
  SP --> APP
  ML --> APP
```

## Snowflake features map
| Feature | File | FP&A use case |
|---|---|---|
| Roles, least privilege, managed-access schemas | `sql/00`, `sql/01` | Builder vs read-only guest vs app owner |
| Warehouse X-Small, 60 s suspend, resource monitor | `sql/00` | Cost guardrail for a demo |
| File format, internal stage, Git repository, COPY FILES, COPY INTO | `sql/02` | Load GL, budget, customers, consumption, capacity contracts, price list, roster |
| Views over consumption and contracts | `sql/03` | Price per credit, T12M revenue per customer, RPO / cRPO / deferred revenue |
| Stream + task (MERGE) | `sql/04` | Month-end actuals refresh (December close) |
| Dynamic table | `sql/04` | Actual vs budget P&L always current |
| Masking policy, row access policy, secure views | `sql/05` | Payroll detail restricted; budget owners see their region in bands |
| Snowpark Python UDF + table procedure | `sql/06`, `snowpark/fpa_model.py` | Consumption forecast by customer, price per credit, billings, deferred revenue, RPO, cash |
| Zero-copy clone, time travel, UNDROP | `sql/07` | Snapshot the plan before the reforecast |
| `SNOWFLAKE.ML.FORECAST` | `sql/08` | Statistical product-revenue forecast by customer tier vs driver plan |
| `SNOWFLAKE.ML.ANOMALY_DETECTION` | `sql/08` | Flag unusual daily hosting spend by cloud |
| `AI_COMPLETE` (structured output) | `sql/09` | CFO variance commentary, grounded in numbers |
| `AI_CLASSIFY` (+ answer key) | `sql/09` | Which documents move revenue, hosting cost or contract terms |
| `AI_EXTRACT` | `sql/09` | Capacity commitment, term, edition, rollover and overage terms from order forms |
| `AI_AGG` | `sql/09` | One consumption-risk memo across documents |
| Semantic view (Cortex Analyst) | `sql/10` | Ask plan-vs-actual, consumption and KPI questions in English |
| Cortex Search | `sql/11` | Find the pricing policy, contract term or optimization note behind an answer |
| Cortex Agent with Analyst, Search and a **procedure tool** | `sql/12` | "If customers optimize 15%, what happens to product revenue and NRR?" |
| Streamlit in Snowflake | `sql/13`, `streamlit/` | Scenario sliders, P&L/RPO/cash, ML vs plan, chat |
| Marketplace (optional note) | below | Public macro data to enrich drivers |

**Trial notes.** Built for an Enterprise-edition trial in AWS US West (Oregon). Masking and row access
policies need Enterprise. Cortex AI features need a payment method on trial accounts, and
`claude-sonnet-4-5` needs cross-region inference (`CORTEX_ENABLED_CROSS_REGION`); swap in
`llama3.3-70b` if it is off. Resource-monitor e-mail notices need a verified e-mail.

## Run it (about 20 minutes)
1. `sql/00_bootstrap_accountadmin.sql` as ACCOUNTADMIN (only file that needs it). Replace `<github-owner>`.
2. Files `01` to `14` in order as **FPA_ADMIN** (each starts with `USE ROLE`).
   If the repo is private, upload `data/` to `@FPA_LAB.RAW.LANDING` in Snowsight instead of the Git steps.
3. Open **Projects › Streamlit › FP&A Copilot**.
4. `sql/99_teardown.sql` removes everything.

Local: `python3 scripts/generate_data.py` (rebuild CSVs), `python3 scripts/verify_local.py` (expected
numbers), `python3 -m unittest discover -s snowpark` (model tests), `python3 scripts/build_snowpark_sql.py`
(re-embed the model in `sql/06`).

## Scenarios (inputs to `PLAN.FORECAST_SCENARIO` / `SCENARIO_SUMMARY`, the app and the agent)
| Input | Meaning | Plan value |
|---|---|---|
| `optimization_pct` | Consumption optimization or slowdown: cut to compute credits, phased over 3 months (negative = faster consumption) | 0 |
| `price_change` | Price per credit change at renewal | 0 |
| `bc_mix_shift` | Share of Enterprise consumption moving to Business Critical pricing over 12 months | 0 |
| `hosting_cost_change` | Hyperscaler cost per credit and per TB | 0 |
| `ai_ramp` | Speed of the AI services (Cortex-style) usage ramp toward 8% of compute; 2 = twice as fast | 1 |
| `top_customer_downsell` | Largest customer's consumption lost from month 7 of FY2027 (1 = churn) | 0 |

## Run it (about 20 minutes)
1. `sql/00_bootstrap_accountadmin.sql` as ACCOUNTADMIN (only file that needs it). Replace `<github-owner>`.
2. Files `01` to `14` in order as **FPA_ADMIN** (each starts with `USE ROLE`).
   If the repo is private, upload `data/` to `@FPA_LAB.RAW.LANDING` in Snowsight instead of the Git steps.
3. Open **Projects › Streamlit › FP&A Copilot**.
4. `sql/99_teardown.sql` removes everything.

Local: `python3 scripts/generate_data.py` (rebuild CSVs), `python3 scripts/verify_local.py` (expected
numbers), `python3 -m unittest discover -s snowpark` (model tests), `python3 scripts/build_snowpark_sql.py`
(re-embed the model in `sql/06`).

## 10-minute demo script
1. **(1 min) Story.** Read the business story; show how capacity prepayments become deferred revenue,
   consumption becomes revenue, and commitments become RPO.
2. **(1 min) Governance.** In `sql/05`, query `CORE.V_ROSTER` as FPA_ADMIN, FPA_VIEWER and FPA_EMEA_OWNER:
   full salaries, NULLs, then 35 EMEA rows in 10K bands.
3. **(1 min) Close refresh.** In `sql/04`, load the December file, `EXECUTE TASK`, show 48 periods.
4. **(2 min) Scenario app.** Set optimization to 15%: FY2027 product revenue falls about $7.0M and NRR
   drops from 122% to 107%. Reset, then raise hosting cost 10%: revenue is unchanged but product gross
   margin falls from 70.7% to 68.3%. Set the AI ramp to 2: AI revenue rises about $0.7M in FY2027.
5. **(1 min) Snapshot.** `sql/07`: clone the drivers, change price, read the old value with time travel.
6. **(1 min) ML vs plan.** ML tab: is the bottom-up plan inside the 90% statistical band? Hosting anomalies.
7. **(1 min) AI commentary.** `AI.VARIANCE_COMMENTARY`: product revenue shortfall (largest customer
   optimized in July), hosting overrun (Azure repricing), R&D under-hiring, marketing overspend, each
   marked PENDING_REVIEW. `AI.CONTRACT_TERMS`: commitments and rollover terms pulled from order forms.
8. **(2 min) Agent.** Ask: "If customers optimize 15% of compute, what happens to FY2027 product revenue
   and NRR, and what does our playbook say about optimization?" It should call the procedure and cite CON-OPT-001.

## Verify (expected numbers)
From `scripts/verify_local.py`; `sql/14_verify.sql` checks them in Snowflake.

| Check | Expected |
|---|---|
| GL rows after December close / periods | 2,064 / 48 |
| Consumption rows / active customers at Dec 2026 | 10,277 / 319 (274 capacity) |
| Deferred revenue / RPO / cRPO at Dec 2026 (SQL snapshot) | $5,214,344.21 / $37,715,139.22 / $18,407,037.99 |
| FY2025 / FY2026 actual revenue | $35,748,685.51 / $48,345,103.53 |
| FY2025 / FY2026 actual product gross margin | 70.6% / 70.8% |
| FY2026 variance lines > 2.5% and > $100K | Product revenue −$1,244,816; Cost of product revenue +$516,947; People cost −$633,307; Other opex +$358,108 |
| FY2027 base: product revenue / total revenue | $57,107,686 / $59,391,993 |
| FY2027 base: AI services revenue | $1,897,054 |
| FY2027 base: product GM / non-GAAP operating margin | 70.66% / 20.75% |
| FY2027 base: NRR / customers > $1M / G2000 | 122.1% / 8.8 / 13.4 (expected values) |
| FY2027 base: RPO / cRPO (model) | $75,625,610 / $47,579,270 |
| FY2027 base: FCF / FY2029 ending cash | $17,731,791 / $100,207,605 |
| FY2027 product revenue, 15% optimization | $50,104,677 (NRR 107.2%) |
| FY2027 product revenue, price +5% and BC mix +20% | $59,535,536 (NRR 127.3%) |
| FY2027 product GM, hosting cost +10% | 68.32% |
| FY2027 AI revenue, AI ramp 2x | $2,600,797 |
| FY2027 product revenue, top customer downsell 50% | $56,340,785 (NRR 120.4%) |
| `PRICE_PER_CREDIT('ENTERPRISE','EU',0.15)` | 3.315 |
| ML forecast rows | 36 (3 tiers × 12 months) |
| Seeded hosting spikes | 2026-08-14 AWS, 2026-10-02 Azure, 2026-11-20 GCP |
| AI_EXTRACT commitments | 3,600,000; 420,000; 150,000; 250,000 (amendment); 8,000,000; 90,000 |
| AI outputs (commentary, classes, memo) | Probabilistic: review by eye; classifier graded against `AI.EVAL_DOC_KEY` |

The SQL cRPO at Dec 2026 caps each customer's remaining commitment at 12 × December consumption; the
model's forward cRPO uses the projected next-12-month consumption, so the two methods differ by design.

## Estimated cost to run once
| Item | Estimate |
|---|---|
| Warehouse (X-Small = 1 credit/hour; ~20–30 min active incl. ML training and search build) | 0.4–0.6 credits |
| Cortex AI functions (~10 AI_COMPLETE calls, 12 classify, 6 extract, 1 AI_AGG) | < 0.2 credits |
| Cortex Search (tiny index; suspend with `99`) | < 0.1 credits |
| Agent (per question) | ~0.05–0.2 credits |
| Storage (< 10 MB) | negligible |
| **Total for one full run + a few agent questions** | **about 1–2 credits** |

## Optional: Marketplace data
Free public listings (for example, macroeconomic or exchange-rate data sets) can be added from
**Data Products › Marketplace** and joined to drivers (e.g., FX for EU price-per-credit uplift). This repo does not
depend on any listing.

## Forecasting approach
`snowpark/fpa_model.py` is one pure-Python module used locally and inside Snowflake. It projects each
active customer from its December 2026 consumption (compute credits × price per credit, storage TB,
transfer, AI share) with tier growth and churn, plus new-logo vintages by tier with a 12-month ramp
curve. Scenario levers apply optimization, price and edition-mix changes, AI ramp speed and a
largest-customer downsell. Contracts: each capacity customer is invoiced its annual commitment on its
anniversary and renews at term end (95% of next-12-month consumption × 3 years); deferred revenue draws
down with consumption, overage is billed in arrears, and RPO/cRPO roll forward. COGS: credits × hosting
cost per credit by cloud, TB × storage cost, GPU cost for AI, support/SRE people. Opex: headcount by
department × loaded cost with merit, plus revenue- and head-driven costs; SBC is a labeled, separate line.
Cash: billings collected with a one-month lag − cash opex − capex.

## License
MIT. See `LICENSE`. Security: see `SECURITY.md`.
