# Account attributes: type, direction and non-GAAP tags

All data is synthetic. Everything below is in `sql/32_account_attributes.sql` (objects), `sql/account_checks.sql` (verify checks) and
Admin > Master data (the edit form).

| Attribute | Values | Drives |
|---|---|---|
| `account_type` | REVENUE, CONTRA_REVENUE, COGS, OPEX, OTHER_INCOME, OTHER_EXPENSE, TAX, ASSET, LIABILITY, EQUITY | `normal_balance` and `favorable_when` through `ADM.ACCOUNT_TYPES` |
| `favorable_when` | ACTUAL_ABOVE_PLAN (revenue-type), ACTUAL_BELOW_PLAN (expense-type) | Every variance direction: app, verified queries, agent |
| `non_gaap_adjustment` | Y / N | Whether the account is excluded from the non-GAAP basis |
| `non_gaap_category` | SBC, Amortization of acquired intangibles, Acquisition-related, Restructuring, Other | Which bridge line the account feeds |

One source: `ADM.V_ACCOUNT_ATTR`. One rule: `PLAN.UDF_VARIANCE_DIRECTION(favorable_when, actual, plan)` returns FAVORABLE, UNFAVORABLE or
ON PLAN; the app mirrors it in `theme.variance_direction`. `PLAN.FCT_PNL.signed_amount` is the amount signed by that attribute (income-positive).
`PLAN.FCT_PNL`, `PLAN.FCT_PNL_ADJUSTMENT` and `PLAN.PNL_RECON` are views over the tags (they were tables in `sql/09b`); the forecast branch still maps the
forecast columns through `PLAN.MAP_FORECAST_ADJUSTMENT`.

Edits: `FPA_LAB.ADM.SP_APP_WRITE('UPDATE_ACCOUNT_ATTRS', ...)`, FINANCE_ADMIN only, validated (an adjustment must be a COGS, OPEX or OTHER_EXPENSE account
with a category), audited including rejected calls. A type change recomputes `normal_balance` and `favorable_when`.

Units: the app, board pack and agent show every amount in $K (one decimal for the agent). Stored amounts stay in dollars.

Footing: every variance shown in $K is the rounded actual minus the rounded comparator (`ROUND(ROUND(actual/1000,1) - ROUND(comparator/1000,1),1)` in the semantic view; `theme.foot_var()` in the app, at the page's own precision), so the numbers on a page always add up. Example: revenue $48,329.3K against Base $49,572.8K shows -$1,243.5K, although the exact difference rounds to -$1,243.4K. The exact values stay in the `_usd` columns and in the stored data. The `*_direction` columns are still decided on the exact values. The verify suite checks the rule (`ACCT displayed variances = rounded actual minus rounded ...`).
