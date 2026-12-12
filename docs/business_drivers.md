# Business drivers from Snowflake's public filings

The app's data is synthetic (Snowflake Jr. runs at roughly 1% of Snowflake's scale). This page lists the real drivers that
shaped the model, each with its public source, and shows where each one lives in the app.

Sources:
- **[Q3-27]** Snowflake Q3 FY2027 earnings release, Form 8-K exhibit, filed Dec 2, 2026: https://www.sec.gov/Archives/edgar/data/1640147/000164014726000046/fy2027q3earnings.htm
- **[Q4-26]** Snowflake Q4 and full-year FY2026 earnings release, Feb 25, 2026 (snowflake.com investor press release)
- **[10-K]** Snowflake FY2026 Form 10-K, filed Mar 20, 2026: https://www.sec.gov/Archives/edgar/data/1640147/000164014726000008/snow-20260131.htm

| # | Driver | What the filing says | Where it lives in the app |
|---|---|---|---|
| 1 | Consumption-based product revenue | Q3 FY2027 product revenue $1,681.7M, up 45% year over year; total revenue $1.74B [Q3-27]. FY2026 product revenue $4,472.3M [Q4-26]. Revenue is recognized as customers consume credits. | Revenue & KPIs; Rev rec (consumption + on-demand = product revenue, tied to GL 4000–4030); line-item planning by customer cohort |
| 2 | Net revenue retention | 129% in Q3 FY2027 [Q3-27]; 125% at FY2026 year end [Q4-26] | KPI tiles on the executive dashboard; assumptions library (growth by tier) |
| 3 | Large-customer count | 906 customers with trailing-12-month product revenue above $1M, up 32% [Q3-27]; 733 at FY2026 year end [Q4-26]; 841 Forbes Global 2000 customers [Q3-27] | Dashboard KPI ($1M+ customers, scaled); customer-cohort plan lines |
| 4 | RPO and cRPO | RPO $9.57B, up 21%; about 55% expected to be recognized in the next 12 months [Q3-27] | Cash & balance sheet; deferred revenue rollforward (capacity billings → deferred → recognized) |
| 5 | Third-party cloud cost and commitments | A substantial majority of the business runs on AWS; the platform runs on AWS, Azure and GCP. FY2026 cost of product revenue rose $268.3M, of which $248.1M was third-party cloud infrastructure, including AI inference. Non-cancelable purchase commitments total $2,681.9M, including a cloud agreement of at least $1.0B (June 2023–May 2028, $530.5M remaining) and another of at least $530M (Nov 2025–Oct 2030, $518.0M remaining) [10-K] | Cloud spend (AWS 72% / Azure 18% / GCP 10%, top-10 billing categories, unit cost, GM impact, commitment burn-down) |
| 6 | Product gross margin | Q3 FY2027 product GM 69.2% GAAP / 72.6% non-GAAP [Q3-27]; FY2026 72% / 76% [Q4-26] | GAAP vs non-GAAP; Cloud spend "GM points from cloud" |
| 7 | GAAP vs non-GAAP gap (SBC and related) | FY2026 GAAP operating margin (31%) vs non-GAAP 10% [Q4-26] | Non-GAAP bridge; account flag NON_GAAP_EXCLUDED on the chart of accounts |
| 8 | Free cash flow, buybacks and net share settlement | FY2026 FCF $1,120.3M (24% margin), adjusted FCF $1,192.7M; $873.5M of share repurchases; $672.9M of employee payroll taxes on net share settlement [Q4-26] | Cash & balance sheet; treasury (13-week forecast, investments) |
| 9 | Guidance cadence | Q4 FY2027 product revenue guidance $1,719M–$1,724M [Q3-27]; FY2027 product revenue guidance $5,660M given in Feb 2026 [Q4-26] | Budget cases (Low / Base / High) and forecast versions with locks |

Not sourced here: headcount and SBC per head. The model uses synthetic values and does not claim filing numbers for them.

**Top 5 for the model:** consumption product revenue (1), cloud infrastructure cost and commitments (5), RPO/cRPO (4), NRR (2) and the $1M+ customer count (3).
