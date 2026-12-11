# Snowflake FP&A Forecast: driver-based plan + ML + Cortex AI

<!-- AUTHOR LINE: pending owner approval. Optional: "Sean Stoffel, 20/20 Solutions (2020solutions.ai)" -->

> **All data is synthetic.** "Fabrikam Simulation" is a fictional ~100-person company. Customers,
> suppliers, employees, salaries, contracts and tariff notices are invented for this demo.

## The business story
Fabrikam Simulation sells a **cloud engineering-simulation platform** (annual core-hour commits, usage
overage, implementation services) and some **hardware**: an on-prem *Edge Simulation Appliance* and a
*Sensor Validation Kit*, built by a contract manufacturer in "lane A" and imported under an additional
duty that rose from 7.5% to 25% (Apr 2025) and to 35% (Jul 2026). An alternate manufacturer ("lane B")
is duty-free but costs 7% more FOB, needs a one-time setup and adds 45 days of lead time.

The CFO wants a FY2027–FY2029 plan that answers: *what does the tariff do to margin and cash, when does
lane B pay off, and how do price, hiring and churn change the picture?* This repo builds the whole
answer inside Snowflake: data load, governed model, a Snowpark driver model, ML forecasts, AI commentary,
a semantic layer, search, an agent and an app.

| Size (kept small on purpose) | |
|---|---|
| Employees | 100 |
| Customers | 344 active at Dec 2026 (ARR $22.7M) |
| History | 48 months (Jan 2023 – Dec 2026) |
| Largest table | 48.5K weekly usage rows |
| Total data | ~2 MB of CSV |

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
  CORE --> PLAN[(PLAN drivers / opening balances)]
  PLAN --> SP{{Snowpark proc FORECAST_SCENARIO}}
  SP --> FB[(FORECAST_BASE)]
  PLAN -. clone / time travel .-> SNAP[(plan snapshots)]
  CORE --> ML{{ML FORECAST + ANOMALY_DETECTION}}
  DT --> AIF{{AI_COMPLETE / AI_CLASSIFY / AI_EXTRACT / AI_AGG}}
  FB --> SV[[Semantic view]]
  DT --> SV
  DOCS[(notices + policies)] --> CS{{Cortex Search}}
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
| File format, internal stage, Git repository, COPY FILES, COPY INTO | `sql/02` | Load GL, budget, subscriptions, usage, roster |
| Stream + task (MERGE) | `sql/04` | Month-end actuals refresh (December close) |
| Dynamic table | `sql/04` | Actual vs budget P&L always current |
| Masking policy, row access policy, secure views | `sql/05` | Payroll detail restricted; budget owners see their region in bands |
| Snowpark Python UDF + table procedure | `sql/06`, `snowpark/fpa_model.py` | Driver-based forecast, tariff landed cost, breakeven tariff |
| Zero-copy clone, time travel, UNDROP | `sql/07` | Snapshot the plan before the reforecast |
| `SNOWFLAKE.ML.FORECAST` | `sql/08` | Statistical subscription-revenue forecast vs driver plan |
| `SNOWFLAKE.ML.ANOMALY_DETECTION` | `sql/08` | Flag unusual daily spend |
| `AI_COMPLETE` (structured output) | `sql/09` | CFO variance commentary, grounded in numbers |
| `AI_CLASSIFY` (+ answer key) | `sql/09` | Which tariff notices raise our cost |
| `AI_EXTRACT` | `sql/09` | ACV, term, escalator, churn risk from contracts |
| `AI_AGG` | `sql/09` | One tariff-exposure memo across notices |
| Semantic view (Cortex Analyst) | `sql/10` | Ask plan-vs-actual questions in English |
| Cortex Search | `sql/11` | Find the notice or pricing policy behind an answer |
| Cortex Agent with Analyst, Search and a **procedure tool** | `sql/12` | "If the tariff hits 50%, what happens to EBITDA?" |
| Streamlit in Snowflake | `sql/13`, `streamlit/` | Scenario sliders, P&L/cash, ML vs plan, chat |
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

## 10-minute demo script
1. **(1 min) Story.** Read the business story; show the architecture diagram.
2. **(1 min) Governance.** In `sql/05`, query `CORE.V_ROSTER` as FPA_ADMIN, FPA_VIEWER and FPA_EMEA_OWNER:
   full salaries, NULLs, then 24 EMEA rows in 10K bands.
3. **(1 min) Close refresh.** In `sql/04`, load the December file, `EXECUTE TASK`, show 48 periods.
4. **(2 min) Scenario app.** Move the tariff to 50%: FY2027 EBITDA drops about $368K and gross margin about
   1.1 points. Switch to lane B: tariff cost goes to zero and EBITDA improves about $565K vs base.
   Point out the breakeven tariff (6.9% excluding setup, 12.0% including it).
5. **(1 min) Snapshot.** `sql/07`: clone the drivers, change price, read the old value with time travel.
6. **(1 min) ML vs plan.** ML tab: is the bottom-up plan inside the 90% statistical band? Spend anomalies.
7. **(1 min) AI commentary.** `AI.VARIANCE_COMMENTARY`: tariff overrun on hardware COGS, subscription
   shortfall, R&D under-hiring, each marked PENDING_REVIEW.
8. **(2 min) Agent.** Ask: "At what tariff does lane B break even, and what does policy require to approve
   it?" It should call the procedure and cite POL-FPA-002.

## Verify (expected numbers)
From `scripts/verify_local.py`; `sql/14_verify.sql` checks them in Snowflake.

| Check | Expected |
|---|---|
| GL rows after December close / periods | 1,728 / 48 |
| Opening ARR at Dec 2026 | $22,702,500.84 (344 customers, 100 employees) |
| FY2025 / FY2026 actual revenue | $23,917,793.85 / $29,283,202.00 |
| FY2026 tariff cost actual vs budget | +$128,022.94 over (budget assumed 25% would hold) |
| FY2026 variance lines > 2.5% and > $100K | Subscription rev −$727,896; Hardware rev +$152,213; Hardware COGS +$128,023; People cost −$590,649; Other opex +$122,404 |
| FY2027 base: revenue / EBITDA | $32,432,425 / −$2,269,954 |
| FY2027 base: tariff cost / ending ARR | $858,215 / $26,279,908 |
| FY2029 base ending cash | $10,909,375 |
| FY2027 EBITDA at 50% tariff | −$2,637,760 |
| FY2027 EBITDA on lane B | −$1,705,190 |
| Breakeven tariff (ex / incl setup) | 6.87% / 11.97% |
| Extra working capital on lane B | $237,572 |
| `LANDED_COST(10000,180,0.35,45)` | 13,788 |
| ML forecast rows | 36 (3 segments × 12 months) |
| Seeded spend spikes | 2026-08-14 cloud, 2026-10-02 SaaS tools, 2026-11-20 contractors |
| AI_EXTRACT ACVs | 214,000; 81,500; 26,400; 102,700; 189,000; 23,900 |
| AI outputs (commentary, classes, memo) | Probabilistic: review by eye; classifier graded against `AI.EVAL_TARIFF_KEY` |

## Estimated cost to run once
| Item | Estimate |
|---|---|
| Warehouse (X-Small = 1 credit/hour; ~20–30 min active incl. ML training and search build) | 0.4–0.6 credits |
| Cortex AI functions (~10 AI_COMPLETE calls, 6 classify, 6 extract, 1 AI_AGG) | < 0.2 credits |
| Cortex Search (tiny index; suspend with `99`) | < 0.1 credits |
| Agent (per question) | ~0.05–0.2 credits |
| Storage (< 10 MB) | negligible |
| **Total for one full run + a few agent questions** | **about 1–2 credits** |

## Optional: Marketplace data
Free public listings (for example, macroeconomic or exchange-rate data sets) can be added from
**Data Products › Marketplace** and joined to drivers (e.g., FX for EMEA pricing). This repo does not
depend on any listing.

## Forecasting approach
`snowpark/fpa_model.py` is one pure-Python module used locally and inside Snowflake. Software: opening
ARR by segment, new logos × ACV with quarterly weights, expansion/contraction/churn (price-elastic churn),
commit plus overage, implementation services, compute COGS from core-hours. Hardware: list → channel net
price, FOB backed into the target margin at the contract tariff, landed cost = (FOB + freight) × (1 +
tariff) + fees, alternate lane with premium, duty, setup and longer lead time, algebraic breakeven tariff.
Opex: headcount by department × loaded cost with merit, plus revenue- and head-driven costs. Cash: EBITDA −
capex − ΔAR (collection lag) − Δinventory (lead time).

## License
MIT. See `LICENSE`. Security: see `SECURITY.md`.
