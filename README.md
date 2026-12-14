# Snowflake Jr. Finance & Accounting Suite

*Planning, close, reconciliations, AP/AR and reporting on Snowflake.*

Snowflake FP&A Forecast: consumption-model plan + ML + Cortex AI

Author: Sean Stoffel (personal project)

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
* Opex is Sales & Marketing, R&D and G&A for ~100 people.
* **GAAP and non-GAAP** are reported the way Snowflake does it. SBC-related charges (stock comp plus employer
  payroll tax on equity) run about 27% of revenue; amortization of acquired intangibles comes from one fictional
  acquisition (Litware AI Labs, Feb 2025); there is one small restructuring and office-exit impairment (Aug 2025).
  Non-GAAP excludes those five adjustment types, so Snowflake Jr. runs a GAAP operating loss with a ~15–17%
  non-GAAP operating margin, the same shape as Snowflake's Q3 FY27 results.

The CFO wants a FY2028–FY2030 plan that answers: *what happens to product revenue, NRR, gross margin and
free cash flow if customers optimize, if pricing or edition mix shifts, if hosting gets more expensive,
if AI usage ramps faster, or if our largest customer downsells?* This repo builds the whole answer inside
Snowflake: data load, governed model, a Snowpark driver model, ML forecasts, AI commentary, a semantic
layer, search, an agent and an app.

| Size (kept small on purpose) | |
|---|---|
| Employees | 100 (Sales 22, Marketing 8, R&D 38, Support/SRE 10, Prof. services 6, G&A 16) |
| Customers | 386 ever, 319 active at Jan 2027 (274 capacity, 45 on-demand) |
| History | 48 months (Feb 2023 – Jan 2027) |
| Largest table | 10,277 customer-month consumption rows |
| Revenue | FY2027 $48.3M (product $46.5M); non-GAAP operating margin 15.7%, GAAP −15.7% |
| Total data | ~1 MB of CSV |

**Fiscal calendar matches Snowflake's: the fiscal year ends January 31** (FY2027 = Feb 2026 – Jan 2027; Q3 = Aug – Oct,
the quarter in Snowflake's Q3 FY27 release). History is Feb 2023 – Jan 2027 (FY2024–FY2027); the forecast is Feb 2027 – Jan 2030 (FY2028–FY2030).

### How the KPIs are defined
Definitions follow Snowflake's public filings (listed under [Sources](#sources) at the end).
* **NRR** = this year's product revenue from capacity customers active at the start of the prior year,
  divided by their prior-year product revenue; churned customers count as zero (the 10-K uses the same
  cohort logic over a trailing two-year window).
* **Customers > $1M** = capacity customers with trailing-12-month product revenue above $1M.
* **G2000 customers** = customers flagged as (fictional) Forbes Global 2000 members.
* **RPO** = deferred revenue + committed capacity not yet invoiced (on-demand excluded). **cRPO** = the
  part expected to be consumed in the next 12 months.
* **FCF** = operating cash flow − capital expenditures.

## GAAP vs non-GAAP and the bridge
Non-GAAP adjustment types (from the Q3 FY27 release): **SBC-related charges**, **amortization of acquired intangibles**,
**expenses (benefits) associated with acquisitions and strategic investments**, **restructuring (recoveries), net**, and **asset
impairment related to office facility exits**. SBC is spread by function (cost of product revenue, cost of professional services,
S&M, R&D, G&A) at about the release's mix (R&D 15%, S&M 6%, G&A 3%, cost of revenue 2.6% of revenue). Simplifications: no income-tax
effect on adjustments, no debt (so no debt-cost adjustments), and the free-cash-flow bridge exists for forecast and scenario versions only
(adjusted FCF = FCF + employer payroll tax on equity).

| Object | Purpose |
|---|---|
| `PLAN.FCT_PNL` | P&L fact by version, month, line and **basis** (`GAAP` / `NON_GAAP`) |
| `PLAN.FCT_PNL_ADJUSTMENT` | One row per version × month × adjustment type × P&L line |
| `PLAN.V_RECON` / `PLAN.PNL_RECON` | Release-format reconciliation: GAAP → adjustments → non-GAAP for product gross profit, operating income, net income, FCF |
| `PLAN.V_PNL_MARGINS` | Annual GAAP and non-GAAP margins |
| Semantic view | Same objects, so Cortex Analyst can answer "what was the GAAP to non-GAAP bridge in Q3?" |

The app's *GAAP vs non-GAAP* report and *Non-GAAP bridge* (below) show the same reconciliation with filters.

## FY2027 budget cases and forecast snapshots

`data/plan_versions_fy2027.csv` (built by `scripts/generate_plan_versions.py`, loaded into `RAW.PLAN_VERSIONS_FY2027` → `CORE.FCT_PLAN_VERSIONS`
→ `CORE.V_GL_PNL`) adds four FY2027 versions at GL-account grain. Each gets GAAP and non-GAAP rows and its own bridge through `sql/09b`.
The Base budget `BUDGET_FY2027` and the actuals are unchanged.

| Version | What it is | Drivers |
|---|---|---|
| `BUDGET_FY2027_LOW` | Low budget case | Base × product revenue and commissions 0.91, professional services 0.95, hosting 0.93, salaries 0.97, support staff 0.98, PS delivery 0.97, marketing programs 0.90, other opex 0.97, SBC 0.97; rent, amortization, acquisition costs, interest and taxes unchanged |
| `BUDGET_FY2027` | Base budget (unchanged) | — |
| `BUDGET_FY2027_HIGH` | High budget case | the mirror of Low: 1.09 / 1.05 / 1.07 / 1.03 / 1.02 / 1.03 / 1.10 / 1.03 / 1.03 |
| `FCST_Q2_FY2027` | Forecast taken at the Q2 close | actuals Feb – Jul 2026 + Base budget Aug 2026 – Jan 2027, product revenue and commissions at 0.99 × budget; SBC and amortization on budget (too optimistic) |
| `FCST_Q3_FY2027` | Forecast taken at the Q3 close (latest) | actuals Feb – Oct 2026 + Base budget Nov 2026 – Jan 2027 × each account's year-to-date actual/budget ratio, plus 1% holiday consumption uplift on product revenue, hosting and commissions |

FY2027 results (USD):

| Version | Revenue | Non-GAAP operating income | GAAP operating income |
|---|---|---|---|
| Low | 45,186,104 | 6,522,071 (14.4%) | −7,439,037 (−16.5%) |
| Base | 49,572,760 | 9,029,643 (18.2%) | −5,327,163 (−10.7%) |
| High | 53,959,416 | 11,537,215 (21.4%) | −3,215,290 (−6.0%) |
| Forecast at Q2 close | 48,739,018 | 8,134,729 (16.7%) | −6,527,843 (−13.4%) |
| Forecast at Q3 close | 48,456,807 | 7,686,572 (15.9%) | −7,319,239 (−15.1%) |
| Actual | 48,329,345 | 7,594,608 (15.7%) | −7,584,598 (−15.7%) |

Actual revenue and non-GAAP operating income land between Low and Base. GAAP operating income lands slightly below Low (−$146K), because
actual SBC ran over budget and the $185K restructuring was not budgeted in any case.

Forecast change, Q2 close → Q3 close (effect on FY2027 operating income, USD): product revenue −282,210; cost of product revenue −281,525;
sales and marketing −216,743; R&D +332,322 → non-GAAP −448,157. On GAAP add SBC-related −330,219 and amortization −13,020 (cost of
product revenue −310,652, S&M −296,859, R&D +147,054, G&A −36,130, cost of PS −12,599 at the line level) → GAAP −791,396. The June
restructuring was already booked at the Q2 close, so it is in both forecasts and not a change driver.

In the app: **Reports › Budget cases & forecasts** (views *Budget cases* and *Forecast vs prior forecast*, with a change waterfall),
and every new version in the sidebar Version filter. Agent: verified queries `vq_budget_cases` and `vq_forecast_change_*`.

## The app: Snowflake Jr. Finance & Accounting Suite (modeled on Workday Adaptive Planning)
Streamlit in Snowflake, installed from this repo through a Git repository object (`sql/13`). Code: `streamlit/fpa_app.py` (pages),
`streamlit/sys_pages/` and `streamlit/ops_pages/` (system and finance-operations pages), `streamlit/theme.py` (layout, number
formatting, filters, tables), `streamlit/fpa_data.py` (every query, cached, with bind parameters; no SQL is shown in the UI).
An offline copy that runs without Snowflake is in [snowflake-jr-demo](https://github.com/seanstoffel-stack/snowflake-jr-demo)
(live at <https://jr-fpa-demo.streamlit.app/>).

**Filters (one bar at the top of every page, kept as you move around):** Version (Actual, FY2027 budget with Low and High cases,
forecasts taken at the Q2 and Q3 close, the working forecast, a scenario), Fiscal year (Feb-Jan; the year ends Jan 31),
Time (month, quarter or year), Department, and Basis (GAAP, non-GAAP or side by side). Amounts are in $K; negatives show in
parentheses; subtotals are bold. Use **Menu: jump to any page** to move between pages.

**How the tables work:** statements read like a planning system. Click a ▸ line to open it and ▾ to close it, or switch on
*Show account detail*. The line column stays pinned when you scroll sideways. Statements can show months, quarters and the
year together (each quarter after its three months, the year last, totals shaded). Clicking an account opens the GL lines behind it.

| Section | Page | What it shows |
|---|---|---|
| Reporting | Executive dashboard | KPI tiles (revenue, product revenue growth, NRR, GAAP and non-GAAP operating margin, FCF, ending headcount, revenue per employee); revenue actual vs budget vs forecast; budget-to-actual operating income bridge |
| Reporting | Income statement | Revenue, cost of revenue, gross profit, opex, EBITDA and operating income, expandable to accounts; months, quarters and year side by side; drill to GL lines; CSV export |
| Reporting | Statements explorer & drill | Pivot of any statement by line, account and department with budget comparison, favorable/unfavorable variance and drill to transactions |
| Reporting | GAAP vs non-GAAP | GAAP, adjustments and non-GAAP side by side for a quarter or year, with margins on both bases |
| Reporting | Non-GAAP bridge | Waterfall from GAAP to non-GAAP by adjustment type (SBC, amortization, acquisition, restructuring, impairment); drill to GL lines |
| Reporting | Cash & balance sheet | Balance sheet built from the subledgers (cash, investments, AR, prepaids, fixed assets, leases, AP, deferred revenue) by month, quarter or year, each line opening to its records; cash flow with FCF, collections and ending RPO/cRPO |
| Reporting | Revenue | Customers by size, industry and region with drill to each (fictional) customer; revenue drivers (credits, storage, price per credit); NRR and gross retention |
| Finance | Budget cases & forecasts | FY2027 Low / Base / High budget and the Q2 vs Q3 forecast, as expandable P&Ls with a change waterfall |
| Finance | Line-item planning | Plan by P&L line, account and department; click a department to edit its splits (positions, vendors, cloud, programs, customer cohorts): add, copy, or copy to other months. Writes go through one audited procedure that rejects locked versions |
| Finance | Scenarios | Six forecast levers (optimization, price, edition mix, hosting cost, AI ramp, top-customer downsell) with base vs scenario P&L |
| Finance | Headcount | Workforce plan by month, quarter or year (actuals, to-be-hired or both), roster, open reqs, hires vs plan, attrition, a hiring-freeze what-if, and the payroll-to-GL tie-out (within 0.19%) |
| Finance | Headcount detail | Headcount by department, level and location with employee lists; fully loaded cost; span of control |
| Finance | Opex | Department x account tree (Payroll > Salaries, Bonus, Benefits, ...) vs budget, with drill to GL lines |
| Finance | Cloud spend | Hosting cost by vendor and cost category, consolidated by default |
| Finance | Fixed assets | Asset classes opening to assets, depreciation schedules and net book value |
| Finance | Assumptions | Planning assumptions grouped by area (revenue, pricing, hosting, people, opex, SBC, cash) |
| Finance | ML forecast & anomalies | `ML.FORECAST` band vs the driver plan; hosting-spend anomaly detection |
| Accounting | Close & controls | Close checklist grouped by phase with late tasks flagged; SOX controls matrix with automated tests |
| Accounting | Reconciliations | Bank-to-GL auto-match, exceptions with AI root cause, intercompany matching |
| Accounting | Payables & P2P | Three-way match, duplicate invoices, AI invoice capture, GRNI accruals, process mining |
| Accounting | Collections & revenue | AR aging, collection priority, AI dunning drafts (never sent), capacity drawdown |
| Accounting | Journal entries | JE anomaly flags with AI review notes; agent-drafted accruals awaiting a separate approver |
| Accounting | Revenue recognition, Leases & prepaids, Tax, Treasury, Consolidation | Rollforwards and schedules for each area; consolidation by entity with eliminations |
| Admin | Master data | Chart of accounts as a tree (assets through memo), account attributes that drive variance direction and the non-GAAP bridge |
| Admin | Versions | Version status, locks and copies |
| Admin | Roles, users & SOX | App roles, segregation of duties, access review, ITGCs grouped by domain |
| Admin | Comments & mentions | Cell-level comments with @mentions |
| Assistant | Ask the agent | Cortex Agent chat over the semantic view, Cortex Search and the scenario procedure; any SQL it ran sits in a collapsed "How this was calculated" expander |

### Headcount planning (`sql/09c_headcount.sql`, `data/headcount/`)
* `CORE.HC_ROSTER` (100 employees: department, role, level, location, start date, salary, bonus, 22% benefits load, SBC grant)
  has the same masking and row-access policies as `CORE.EMPLOYEES`; the app reads `CORE.V_HC_ROSTER` and sees pay as NULL.
* `PLAN.HC_OPEN_REQS` (25 reqs, Feb 2027 – Jan 2028) takes headcount from 100 to 125, matching the base forecast's FY2028 ending headcount.
* `PLAN.HC_MONTHLY` (department × month, aggregated by FPA_ADMIN) and views `V_HC_MONTHLY_HEADCOUNT`, `V_HC_PEOPLE_COST`,
  `V_HC_HIRES_VS_PLAN`, `V_HC_ATTRITION`, `V_HC_GL_RECON`.
* People cost ties to GL accounts 6000 (S&M, R&D, G&A), 5100 (Support) and 5200 (Professional services): FY2027 roster
  $21,076,957 vs GL $21,117,400 (+0.19%; every fiscal year and department within ±0.6%). The roster's SBC run-rate (January 2027: $1,264,785) is 8% below
  January 2027 GL SBC ($1,365,968), because actual Q4 FY2027 SBC is 8% over budget after the accuracy overlay. `sql/14_verify.sql` checks all of this.
* Planned attrition uses department rates (9–18%, backfilled). The synthetic roster has current employees only, so recorded attrition is zero.

Local smoke test (no Snowflake): `PYTHONPATH=tools/local_mock streamlit run streamlit/fpa_app.py` builds every query result
from `data/` and the Python model.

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
| Stream + task (MERGE) | `sql/04` | Month-end actuals refresh (January 2027 close) |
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
| GAAP / non-GAAP P&L fact, adjustment table, reconciliation view | `sql/09b` | Basis dimension, bridge by adjustment type, margins on both bases |
| Semantic view (Cortex Analyst) | `sql/10` | Ask plan-vs-actual, GAAP vs non-GAAP, bridge, consumption and KPI questions in English |
| Cortex Search | `sql/11` | Find the pricing policy, contract term or optimization note behind an answer |
| Account-name search | `sql/11b` | Cortex Search on the 43 account names so Analyst matches loose wording to the exact account; run before `sql/10`. Best-practice notes: `docs/snowflake_best_practices.md` |
| Cortex Agent with Analyst, Search and a **procedure tool** | `sql/12` | "If customers optimize 15%, what happens to product revenue and NRR?" |
| Workforce planning tables, governed roster, GL tie-out | `sql/09c` | Headcount, people cost, hires vs plan, attrition |
| Streamlit in Snowflake | `sql/13`, `streamlit/` | Adaptive-style planning app: dashboards, reports, sheets, scenarios, headcount, agent |
| Polish layer | `sql/31_polish.sql` | Cloud-spend view for the semantic view (the `cloud` logical table and its verified query) and attrition from actual leavers; run after `sql/30_full_system.sql` and before `sql/10_semantic_view.sql` |
| Account attributes | `sql/32_account_attributes.sql`, `sql/account_checks.sql` | Account type drives direction (`ADM.ACCOUNT_TYPES`, `PLAN.UDF_VARIANCE_DIRECTION`: revenue above plan is favorable, expense above plan is unfavorable) and the non-GAAP adjustment and category are tags on the account (`ADM.V_ACCOUNT_ATTR`); `PLAN.FCT_PNL`, `FCT_PNL_ADJUSTMENT` and `PNL_RECON` are views over the tags, so a tag edit on Admin > Master data moves the bridge. Every amount in the app, agent and board pack is in $K, and every displayed variance is the rounded actual minus the rounded comparator so pages foot (the exact value stays in the `_usd` columns). |
| Marketplace (optional note) | below | Public macro data to enrich drivers |

**Trial notes.** Built for an Enterprise-edition trial in AWS US West (Oregon). Masking and row access
policies need Enterprise. Cortex AI features need a payment method on trial accounts, and
`claude-sonnet-4-5` needs cross-region inference (`CORTEX_ENABLED_CROSS_REGION`); swap in
`llama3.3-70b` if it is off. Resource-monitor e-mail notices need a verified e-mail.

## Run it (about 20 minutes)
1. `sql/00_bootstrap_accountadmin.sql` as ACCOUNTADMIN (only file that needs it). If you fork, change the GitHub owner in 00 and 02.
2. Files `01` to `14` in order (including `09b` and `09c`) as **FPA_ADMIN** (each starts with `USE ROLE`).
   If the repo is private, upload `data/` to `@FPA_LAB.RAW.LANDING` in Snowsight instead of the Git steps.
3. Open **Projects › Streamlit › FP&A Copilot (Snowflake Jr. Finance & Accounting Suite)**.
4. `sql/99_teardown.sql` removes everything.

Local: `python3 scripts/generate_data.py` (rebuild CSVs), `python3 scripts/verify_local.py` (expected
numbers), `python3 -m unittest discover -s snowpark -p 'test_*.py'` (model and app-helper tests), `python3 scripts/build_snowpark_sql.py`
(re-embed the model in `sql/06`).

## Scenarios (inputs to `PLAN.FORECAST_SCENARIO` / `SCENARIO_SUMMARY`, the app and the agent)
| Input | Meaning | Plan value |
|---|---|---|
| `optimization_pct` | Consumption optimization or slowdown: cut to compute credits, phased over 3 months (negative = faster consumption) | 0 |
| `price_change` | Price per credit change at renewal | 0 |
| `bc_mix_shift` | Share of Enterprise consumption moving to Business Critical pricing over 12 months | 0 |
| `hosting_cost_change` | Hyperscaler cost per credit and per TB | 0 |
| `ai_ramp` | Speed of the AI services (Cortex-style) usage ramp toward 8% of compute; 2 = twice as fast | 1 |
| `top_customer_downsell` | Largest customer's consumption lost from month 7 of FY2028 (1 = churn) | 0 |

## 10-minute demo script
1. **(1 min) Story.** Read the business story; show how capacity prepayments become deferred revenue, consumption
   becomes revenue, and commitments become RPO. Note the fiscal year ends Jan 31, like Snowflake's.
2. **(1 min) Governance.** In `sql/05`, query `CORE.V_ROSTER` as FPA_ADMIN, FPA_VIEWER and FPA_EMEA_OWNER:
   full salaries, NULLs, then 35 EMEA rows in 10K bands.
3. **(1 min) Close refresh.** In `sql/04`, load the January 2027 file, `EXECUTE TASK`, show 48 periods.
4. **(2 min) GAAP vs non-GAAP.** App page *Reports › GAAP vs non-GAAP*: Actual, FY2027, **Q3**. Product gross margin
   is lower on GAAP (SBC and amortization in cost of revenue); operating margin is −15.0% GAAP vs +16.4% non-GAAP. Switch to Fiscal
   year, then TTM; tick "% of revenue".
5. **(2 min) Bridge.** Page *Reports › Non-GAAP bridge*: operating income, Q3 FY2027. The waterfall goes from the GAAP operating loss of
   −$1.67M through SBC-related charges (+$3.42M), amortization (+$0.28M) and acquisition items (+$0.02M) to non-GAAP operating income
   of +$2.05M. Untick SBC to show what the bridge looks like without it; switch the measure to product gross profit.
6. **(1 min) Scenario.** Set optimization to 15% and the version to Scenario: FY2028 product revenue falls about $7.4M, NRR drops
   from 130% to 114%, non-GAAP operating margin from 15.4% to 8.3%, and the GAAP loss deepens because SBC does not shrink.
7. **(1 min) Snapshot, ML, AI.** `sql/07` clone and time travel; ML tab band vs plan and hosting anomalies; `AI.VARIANCE_COMMENTARY`
   and `AI.CONTRACT_TERMS`.
8. **(1 min) Agent.** Ask: "What was the GAAP to non-GAAP operating income bridge in Q3 FY2027?" and "If customers optimize 15% of
   compute, what happens to FY2028 product revenue and non-GAAP operating margin?"

## Verify (expected numbers)
From `scripts/verify_local.py`; `sql/14_verify.sql` checks them in Snowflake.

| Check | Expected |
|---|---|
| GL rows after January 2027 close / periods | 2,261 / 48 |
| Consumption rows / active customers at Jan 2027 | 10,277 / 319 (274 capacity) |
| Deferred revenue / RPO / cRPO at Jan 2027 (SQL snapshot) | $5,202,900.48 / $37,699,489.55 / $19,368,322.10 |
| FY2026 / FY2027 actual revenue | $35,670,881.14 / $48,329,344.52 |
| FY2027 variance lines > 2.5% and > $100K (vs budget) | Product revenue −$1,243,416; cost of product revenue +$468,353; people cost −$638,002; other opex +$361,269; stock-based compensation +$620,660; acquisition, restructuring and impairment +$185,000 |

**GAAP vs non-GAAP, actuals (from the GL, via `PLAN.V_PNL_MARGINS`)**

| Fiscal year | Product GM GAAP / non-GAAP | Operating margin GAAP / non-GAAP | SBC-related charges, % of revenue |
|---|---|---|---|
| FY2024 | 70.5% / 72.3% | −43.4% / −16.3% | 27.2% |
| FY2025 | 70.2% / 71.9% | −28.0% / −0.7% | 27.3% |
| FY2026 | 68.3% / 72.2% | −25.5% / +8.5% | 27.3% |
| FY2027 | 69.0% / 72.5% | −15.7% / +15.7% | 28.6% |

FY2027 operating-income bridge (USD): GAAP operating loss −7,584,598 + SBC-related 13,810,627 + amortization of acquired intangibles
1,132,740 + acquisition-related 50,839 + restructuring 185,000 + office impairment 0 = non-GAAP operating income 7,594,608. FY2026 carries the
acquisition (deal costs and small integration items 657,209), restructuring 460,000 and impairment 150,000.

**Q3 FY2027 (Aug – Oct 2026) operating income bridge:** revenue $12,531,777; GAAP operating loss −$1,882,121 (−15.0%) + SBC-related
$3,622,921 + amortization $290,160 + acquisition-related $20,802 = non-GAAP operating income $2,051,762 (+16.4%).
Against the FY2027 budget, Q3 non-GAAP operating income missed by −$373,621 (−15.4%; margin 16.4% vs 18.9%) and the GAAP operating loss
was −$589,852 worse (−$1,882,121 vs −$1,292,269), because actual SBC-related charges ran 6% over budget and amortization 4% over.
FY2027 actual adjustments differ from budget by design: SBC over budget from Q2 (4%, 6%, 8%), amortization 2% under in Q1 and 4% over
in Q3-Q4, and an unbudgeted $185,000 restructuring charge in June 2026 (Q2).

| Forecast (base) | FY2028 | FY2029 | FY2030 |
|---|---|---|---|
| Product revenue | $60,691,716 | $77,616,704 | $98,200,421 |
| Total revenue | $63,119,385 | $80,721,373 | $102,128,437 |
| Product GM, non-GAAP / GAAP | 72.69% / 69.70% | 72.16% / 69.44% | 72.10% / 69.56% |
| Operating margin, non-GAAP / GAAP | 15.38% / −13.66% | 15.69% / −12.97% | 17.48% / −10.88% |
| SBC-related charges, % of revenue | 27.27% | 27.27% | 27.27% |
| NRR / customers > $1M / G2000 (expected values) | 130.1% / 10.7 / 13.4 | 126.2% / 15.0 / 13.8 | 125.0% / 19.8 / 14.4 |
| RPO / cRPO (model) | $78,220,848 / $49,548,925 | $68,490,048 / $51,373,796 | $69,207,866 / $46,107,863 |
| FCF / adjusted FCF | $15,553,945 / $16,156,371 | $15,521,609 / $16,292,033 | $23,035,934 / $24,010,672 |
| Ending cash | $45,553,945 | $61,075,554 | $84,111,488 |

FY2028 base bridge (USD): GAAP operating loss −8,621,385 + SBC-related 17,212,171 + amortization 1,116,000 = non-GAAP operating income 9,706,786.
GAAP net loss −7,351,609, non-GAAP net income 10,976,562. FY2028 FCF 15,553,945 + employer payroll tax on equity 602,426 = adjusted FCF 16,156,371.

| Scenario (FY2028) | Result |
|---|---|
| 15% optimization | Product revenue $53,249,855; NRR 114.1%; non-GAAP operating margin 8.25%; GAAP −21.03% |
| Price +5% and Business Critical mix +20% | Product revenue $63,272,517; NRR 135.6%; non-GAAP operating margin 18.23% |
| Hosting cost +10% | Non-GAAP product GM 70.56%; GAAP 67.57%; non-GAAP operating margin 13.33% |
| AI ramp 2x | AI revenue $2,763,370; non-GAAP operating margin 15.61% |
| Top customer downsell 50% | Product revenue $59,875,864; NRR 128.3%; non-GAAP operating margin 14.70% |

| Other checks | Expected |
|---|---|
| `PRICE_PER_CREDIT('ENTERPRISE','EU',0.15)` | 3.315 |
| ML forecast rows | 36 (3 tiers × 12 months) |
| Seeded hosting spikes | 2026-08-14 AWS, 2026-10-02 Azure, 2026-11-20 GCP |
| AI_EXTRACT commitments | 3,600,000; 420,000; 150,000; 250,000 (amendment); 8,000,000; 90,000 |
| AI outputs (commentary, classes, memo) | Probabilistic: review by eye; classifier graded against `AI.EVAL_DOC_KEY` |

The SQL cRPO at Jan 2027 caps each customer's remaining commitment at 12 × January consumption; the
model's forward cRPO uses the projected next-12-month consumption, so the two methods differ by design.

## Estimated cost to run once
| Item | Estimate |
|---|---|
| Warehouse (X-Small = 1 credit/hour; ~20–30 min active incl. ML training and search build) | 0.4–0.6 credits |
| Cortex AI functions (~10 AI_COMPLETE calls, 14 classify, 6 extract, 1 AI_AGG) | < 0.2 credits |
| Cortex Search (tiny index; suspend with `99`) | < 0.1 credits |
| Agent (per question) | ~0.05–0.2 credits |
| Storage (< 10 MB) | negligible |
| **Total for one full run + a few agent questions** | **about 1–2 credits** |

## Finance applications add-on: close, reconciliations, JEs, AP, collections, SOX (files 20-24)
Synthetic Workday Financials-style extracts for the January 2027 close (`data/ops/`, built by `scripts/generate_ops_data.py`), loaded
and modeled in two new schemas: `OPS` (finance operations) and `CTRL` (SOX / ITGC evidence). Product roadmap: [`docs/roadmap.md`](docs/roadmap.md).

Run after 00-14: `sql/20_ops_roles_accountadmin.sql` as ACCOUNTADMIN, then `21`, `22`, `23`, `24` as FPA_ADMIN (23 switches to
FPA_OPS_PREPARER and FPA_OPS_APPROVER for the approval demo). Cortex use is about 40 short calls. The app shows four Operations pages.

### How separation of duties is enforced (design decision, sql/23 header)
Owner's-rights procedures cannot read the caller's role: inside them `CURRENT_ROLE()` returns the owner (FPA_ADMIN), and
`IS_ROLE_IN_SESSION()` / `INVOKER_ROLE()` also evaluate the owner. An earlier version checked `CURRENT_ROLE()` and blocked every call.
Three designs were weighed:

| Option | What it does | Why / why not |
|---|---|---|
| A. `EXECUTE AS CALLER` | `CURRENT_ROLE()` is the caller's primary role | The duty roles would need INSERT/UPDATE on `OPS.JE_PROPOSED`, so a preparer could insert an already-approved entry. The procedure would no longer be the only write path. Rejected |
| B. Caller's-rights wrapper that passes the role to an owner's-rights worker | Wrapper checks the role | The caller must hold USAGE on the worker to reach it, so the worker can be called directly with any role value. The check can be skipped. Rejected |
| **C. Owner's rights, grants and `CURRENT_USER()` (chosen)** | Role = who holds USAGE on the procedure; identity = the login | Snowflake checks USAGE before the body runs (with `USE SECONDARY ROLES NONE` that is the primary role and what it inherits). The procedure blocks the preparing user from deciding their own entry even when one login holds both duty roles. The duty roles hold no DML on any table, tested by control ITGC-AC-01 |

Residual limits: the role text in the logs is the duty the grant authorised (`FPA_OPS_APPROVER (by grant)`), not a value read from the
session; FPA_ADMIN owns the procedures and inherits both duty roles, so it can call them (it is still blocked from deciding its own entries);
two people colluding is out of scope. Approval checks in `sql/24` look at the current demo run only (JEP-PO-0014, JEP-PO-0028 and the
newest manual JE), so earlier BLOCKED log rows do not affect them.

### Job description to repo mapping
| Job description line | What is built here | Where |
|---|---|---|
| Own the roadmap, goals, success metrics, prioritized backlog | Roadmap with users, KPIs, value x effort ranking, staged rollout | `docs/roadmap.md` |
| AI and agentic products for **close automation** | Close calendar, checklist with owner roles, days-to-close KPI and trend | `sql/22` §1, app *Close & controls* |
| ... **reconciliations** | Bank-to-GL auto-match rules, exceptions queue, AI_CLASSIFY root cause + AI_COMPLETE suggested action, graded against an answer key; intercompany matching | `sql/22` §2, app *Reconciliations* |
| ... **journal entries** | Rule-based JE anomaly flags with AI review notes; flux review; agent-drafted accruals land in `OPS.JE_PROPOSED`; nothing posts | `sql/22` §3, `sql/23` A |
| ... **AP** | Three-way match (price and quantity), duplicate invoice detection, AI_EXTRACT invoice capture tied to the ERP record, GRNI accrual candidates | `sql/22` §4, app *Payables & P2P* |
| ... **collections** | AR aging, priority score, AI dunning emails stored as DRAFT only (no email integration exists) | `sql/22` §5, app *Collections & revenue* |
| ... **revenue** | Capacity drawdown, expected unused capacity and overage in ASC 606 framing (light) | `sql/22` §6 |
| ... **forecasting** | Driver model, ML forecast, scenarios (existing files 06-08) | `sql/06`-`08` |
| Cortex AI, Cortex Agents, Snowflake Intelligence | Cortex AI functions in 09 and 22-23; Cortex Agent in 12. Snowflake Intelligence is not configured | `sql/09`, `sql/12`, `sql/22` |
| Snowflake on Snowflake: finance data products, Streamlit apps | `OPS` / `CTRL` data products and Streamlit pages in Snowflake | `streamlit/ops_pages/` |
| SOX, ITGCs, segregation of duties, audit readiness, change management | Controls matrix (14 controls) with automated PASS/FAIL tests; preparer/approver roles; approval procedure that blocks self-approval by login and logs every attempt (duty roles hold no table writes); access review from SHOW GRANTS; Git change log and deployed-commit snapshot; agent audit log | `sql/20`, `sql/23` |
| Process transformation across O2C, P2P, R2R | Modules cover all three; process mining shows where P2P cases wait | `sql/22` §7 |
| KPIs: cycle time, automation rate, adoption, accuracy, control effectiveness | Days to close, auto-match rate, first-pass match, touchless rate, requisition-to-pay days, AI accuracy vs answer key, controls passing. Adoption is not measured (no real users) | `sql/22`, `sql/24` |
| Bonus: process mining, RPA, workflow orchestration | Process mining lite on a P2P event log; stream + task orchestration in 04. No RPA | `sql/22` §7, `sql/04` |
| Lead a team; manage ERP vendors and partners | Not demonstrable in a repo; the roadmap describes the operating model | `docs/roadmap.md` |

**Expected results (`sql/24_verify_ops.sql`):** every row PASS. Highlights: 43 of 49 bank items auto-matched with 6 exceptions; 10 AP
match exceptions and 3 duplicate pairs; 8 agent-drafted accruals totaling 425,687.96; one approved, one rejected, one self-approval
blocked; 9 of 14 controls pass and the 5 seeded failures are caught.

## Optional: Marketplace data
Free public listings (for example, macroeconomic or exchange-rate data sets) can be added from
**Data Products › Marketplace** and joined to drivers (e.g., FX for EU price-per-credit uplift). This repo does not
depend on any listing.

## Forecasting approach
`snowpark/fpa_model.py` is one pure-Python module used locally and inside Snowflake. It projects each
active customer from its January 2027 consumption (compute credits × price per credit, storage TB,
transfer, AI share) with tier growth and churn, plus new-logo vintages by tier with a 12-month ramp
curve. Scenario levers apply optimization, price and edition-mix changes, AI ramp speed and a
largest-customer downsell. Contracts: each capacity customer is invoiced its annual commitment on its
anniversary and renews at term end (95% of next-12-month consumption × 3 years); deferred revenue draws
down with consumption, overage is billed in arrears, and RPO/cRPO roll forward. COGS: credits × hosting
cost per credit by cloud, TB × storage cost, GPU cost for AI, support/SRE people. Opex: headcount by
department × loaded cost with merit, plus revenue- and head-driven costs; SBC-related charges (by function), amortization of acquired intangibles, acquisition and restructuring items are modeled explicitly, so every month has a GAAP and a non-GAAP P&L and a bridge.
Cash: billings collected with a one-month lag − cash opex − capex.

## Sources
Public documents used for the business model. Definitions only: no Snowflake numbers are copied, except the calibration targets noted below.

* **[Snowflake Form 10-K, fiscal 2026](https://www.sec.gov/Archives/edgar/data/1640147/000164014726000008/snow-20260131.htm)** (filed Mar 20, 2026)
  * Product revenue recognized on consumption; capacity contracts of 1-4 years billed annually in advance; rollover; on-demand billed in arrears
  * Definitions of NRR, $1M+ customers, Forbes Global 2000 customers and RPO
  * Cost of revenue = third-party cloud infrastructure plus support personnel
* **[Snowflake Form 10-Q, quarter ended Oct 31, 2026](https://www.sec.gov/Archives/edgar/data/1640147/000164014726000051/snow-20261031.htm)** (filed Dec 4, 2026)
  * Current RPO (portion expected in the next 12 months) and weighted remaining life
  * AI/GPU costs in cost of revenue; free cash flow definition
* **[Snowflake Form 10-K, fiscal 2025](https://www.sec.gov/Archives/edgar/data/1640147/000164014725000052/snow-20250131.htm)**
  * Consumption optimization and seasonality (holiday consumption dip; FCF highest in Q1 and Q4)
* **[Snowflake Q3 FY27 earnings release](https://www.sec.gov/Archives/edgar/data/1640147/000164014726000046/fy2027q3earnings.htm)** (Dec 2, 2026)
  * The five non-GAAP adjustment categories and the reconciliation format (product gross profit, operating income, net income, FCF, adjusted FCF)
  * Calibration targets: product gross margin 69.2% GAAP vs 72.6% non-GAAP; operating margin -12.9% vs 16.6%; SBC-related charges about 27% of revenue
* **[Snowflake Service Consumption Table](https://www.snowflake.com/legal-files/CreditConsumptionTable.pdf)**
  * Shape of the price list: on-demand price per credit by edition and region; storage per TB per month

## License
All rights reserved. See `LICENSE`. Security: see `SECURITY.md`.
