# Verify a change

How a coding agent proves a change to this repo works. All data is synthetic. Deterministic code and SQL do 100% of the financial math; an LLM never computes a figure.

Run every command from the repo root. Do not connect to Snowflake for the local section.

## Local checks (no Snowflake)

### 1. Install

```bash
python3 -m pip install pandas numpy streamlit sqlfluff
# gitleaks (SECURITY.md). Example for linux x64:
# curl -sSL -o /tmp/gitleaks.tgz https://github.com/gitleaks/gitleaks/releases/download/v8.24.3/gitleaks_8.24.3_linux_x64.tar.gz
# tar -xzf /tmp/gitleaks.tgz -C /tmp gitleaks && sudo mv /tmp/gitleaks /usr/local/bin/
```

Expected: `python3`, `sqlfluff`, and `gitleaks` run. `pandas` and `streamlit` import.

### 2. Parse Python

```bash
python3 -m py_compile snowpark/*.py scripts/*.py streamlit/*.py streamlit/sys_pages/*.py streamlit/ops_pages/*.py tools/local_mock/snowflake/__init__.py tools/local_mock/snowflake/snowpark/__init__.py tools/local_mock/snowflake/snowpark/context.py
```

Expected: exit 0, no output.

### 3. Forecast and helper tests

```bash
python3 -m unittest snowpark/test_fpa_model.py -v
python3 -m unittest snowpark/test_pnl_helpers.py -v
```

Expected: `Ran 7 tests` / `OK`, then `Ran 2 tests` / `OK`. The helper tests skip only if Streamlit is missing.

### 4. Local forecast, P&L, and headcount figures

Same model code as Snowflake (`snowpark/fpa_model.py`).

```bash
python3 scripts/verify_local.py
python3 scripts/headcount_local.py
```

Expected `verify_local.py` lines (exit 0):

- `Opening (Jan 2027): active customers 319 (capacity 274), Jan product rev 4481631.61, deferred rev 5202900.48, RPO 37699489.55, HC 100`
- `FY2027 actual rev 48329344.52 prodGM gaap 0.6900 ng 0.7246 | op margin gaap -0.1569 ng 0.1571`
- `Q3 FY2027 operating income bridge: GAAP -1882120.56 + {'SBC': 3622921.03, 'AMORT': 290160.0, 'ACQ': 20801.52} = non-GAAP 2051761.99`
- BASE `FY2028 prodRev 60691716.15` … `totRev 63119384.80` … `NRR 1.3006` … `cash 45553944.95 HC 125.0`
- BASE `FY2030` … `cash 84111488.28`

Expected `headcount_local.py` lines (exit 0):

- `FY2027 roster 21076957.37 gl 21117399.89 diff_pct 0.0019`
- `HC Jan27 100 Jan28 125 FY27 hires 14 FY28 hires 25 FY28 people cost 26223253.60`
- `SBC run-rate Jan27 1264784.92 vs GL Jan27 SBC 1365967.72`
- `FY27 planned hires 17`

### 5. Offline app mock (forecast frame)

```bash
PYTHONPATH=tools/local_mock python3 -c "
from snowflake.snowpark.context import get_active_session
import sys; sys.path.insert(0, 'streamlit')
import fpa_data as Q
s = get_active_session()
assert len(s.sql(Q.Q_FORECAST).to_pandas()) == 36
print('forecast rows 36')
"
```

Expected: `forecast rows 36` and exit 0. Needs pandas and Streamlit.

### 6. Static app and SQL checks

```bash
python3 scripts/check_app_static.py
python3 scripts/build_answer_layer.py --check
```

Expected: every `check_app_static.py` line starts with `PASS`, last line `FAILS 0`. `--check` prints `PASS sql/10_semantic_view.sql is exactly what this script generates` and `PASS no duplicate synonym or alias...`.

### 7. Generated Snowpark SQL matches the model

```bash
python3 scripts/build_snowpark_sql.py
git diff --exit-code -- sql/06_snowpark_forecast.sql
```

Expected: `wrote sql/06_snowpark_forecast.sql` and `git diff` exit 0.

### 8. Parse SQL that sqlfluff can parse

`.sqlfluff` sets dialect `snowflake`. Full `sqlfluff lint sql/` currently fails on this tree; do not use lint as the pass gate. These files parse:

```bash
for f in \
  sql/00_bootstrap_accountadmin.sql sql/01_schemas_and_grants.sql \
  sql/03_core_model.sql sql/04_monthly_refresh.sql sql/05_governance.sql \
  sql/06_snowpark_forecast.sql sql/07_snapshot_time_travel.sql \
  sql/09_cortex_ai_functions.sql sql/09b_pnl_gaap_nongaap.sql sql/09c_headcount.sql \
  sql/10_semantic_view.sql sql/11_cortex_search.sql sql/11b_account_search.sql \
  sql/14_verify.sql sql/20_ops_roles_accountadmin.sql sql/21_ops_load.sql \
  sql/22_ops_modules.sql sql/23_ops_controls.sql sql/24_verify_ops.sql \
  sql/30_full_system.sql sql/31_polish.sql sql/32_account_attributes.sql \
  sql/99_teardown.sql
do
  sqlfluff parse "$f" >/dev/null || { echo "PARSE_FAIL $f"; exit 1; }
done
echo PARSE_OK
```

Expected: `PARSE_OK` and exit 0.

sqlfluff currently cannot parse `sql/02_stage_and_load.sql`, `sql/08_ml_forecast_anomaly.sql`, `sql/12_agent.sql`, `sql/13_streamlit.sql`, `sql/account_checks.sql`, `sql/semantic_checks.sql`, `sql/system_checks.sql`, and `sql/patches/2026-12-11_refresh_dt_and_recreate_app.sql`. Those stay Snowflake-validated.

### 9. Secret and identifier scans

```bash
gitleaks detect --no-banner
python3 -c "
import pathlib, re, sys
at = chr(64)
email = re.compile(r'[A-Za-z0-9._%+-]+' + at + r'[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
host = 'snowflake' + 'computing.com'
keys = ('BEGIN ' + 'PRIVATE KEY', 'BEGIN RSA ' + 'PRIVATE KEY')
allowed = at + 'snowflakejr.example'
bad = []
for p in pathlib.Path('.').rglob('*'):
    if '.git' in p.parts or not p.is_file():
        continue
    try:
        text = p.read_text(encoding='utf-8')
    except Exception:
        continue
    if host in text or any(k in text for k in keys):
        bad.append(str(p))
    for m in email.findall(text):
        if not m.endswith(allowed):
            bad.append(f'{p}: {m}')
print('PASS' if not bad else 'FAIL')
if bad:
    print('\n'.join(bad)); sys.exit(1)
"
```

Expected: gitleaks `no leaks found`; identifier scan prints `PASS`. Synthetic app-user emails in `data/system/app_users.csv` use the `snowflakejr.example` domain.

Do not treat a fresh run of `scripts/generate_*.py` as a pass gate: regenerating CSVs currently dirties several committed data files.

## Requires a live Snowflake account (not run in this PR)

Needs a Snowflake account, the roles in `sql/00`, and the CSVs on `@FPA_LAB.RAW.LANDING` (`sql/02` lists Git clone, Snowsight upload, or `snow stage copy`). ACCOUNTADMIN is used only in `sql/00` and `sql/20`. Everything else runs as `FPA_ADMIN` unless a file says otherwise. Do not re-run `sql/09b` after `sql/32` (`sql/32` header).

### Deploy order

1. `sql/00_bootstrap_accountadmin.sql` as ACCOUNTADMIN
2. `sql/01` through `sql/09`, then `sql/09b` (after 06 and 08), then `sql/09c` (after 05 and 09b), as FPA_ADMIN
3. `sql/11b_account_search.sql` before `sql/10_semantic_view.sql` (`sql/11b` header)
4. `sql/10`, `sql/11`, `sql/12`, `sql/13` (app created as FPA_APP)
5. `sql/20_ops_roles_accountadmin.sql` as ACCOUNTADMIN, then `sql/21`, `sql/22`, `sql/23`
6. `sql/30_full_system.sql`, `sql/31_polish.sql`, `sql/32_account_attributes.sql`
7. `sql/14_verify.sql` — header says after 00-13; the file also contains SYS checks (need 30), ACCT checks (need 32), and SEM checks (need 10)
8. `sql/24_verify_ops.sql` after 20-23

`sql/99_teardown.sql` drops the demo objects. `sql/patches/2026-12-11_refresh_dt_and_recreate_app.sql` is only for an account built from older commits.

### Smoke queries and expected results the repo records

| Step | Command / query | Expected (from the repo) |
|---|---|---|
| Load / close | queries at the end of `sql/04_monthly_refresh.sql` | 48 periods, 2261 GL rows; January 2027 revenue present |
| Governance | `sql/05_governance.sql` roster reads | FPA_ADMIN: 100 rows, salary visible; FPA_VIEWER: 100 rows, salary NULL; FPA_EMEA_OWNER: EMEA only, banded |
| Viewer write | commented `UPDATE` in `sql/05` | `Insufficient privileges` |
| ML anomalies | query at the end of `sql/08` | seeded spikes 2026-08-14 AWS, 2026-10-02 AZURE, 2026-11-20 GCP |
| Doc classify | accuracy query in `sql/09_cortex_ai_functions.sql` | prints `graded`, `correct`, `accuracy_pct`; no target score is recorded |
| Contract extract | comments in `sql/09` | OF-0001 3600000 … OF-0006 90000; `churn_risk` Yes on OF-0006 only |
| Semantic view | `DESCRIBE` and the two `SEMANTIC_VIEW` queries at the end of `sql/10` | statement succeeds; FY2027 ACTUAL margins and Q3 FY27 operating-income bridge rows returned |
| Core verify | `sql/14_verify.sql` | every row `PASS`; then the two `CALL PLAN.SCENARIO_SUMMARY` lines. Comment: FY2028 product revenue 53,249,855 with 15% optimization; FY2028 non-GAAP operating margin 0.1333 and GAAP product GM 0.6757 with hosting cost +10% |
| System smoke | end of `sql/30_full_system.sql` | locked-version `SAVE_PLAN_LINES` rejected; system-check SELECT every row `PASS` |
| Ops demo | end of `sql/23_ops_controls.sql` | 8 accrual JEs proposed (0 on re-run); approve / reject / self-approval blocked as commented |
| Ops verify | `sql/24_verify_ops.sql` | 31 rows, 31 PASS |
| Controls | `CTRL.V_CONTROL_STATUS` after `sql/23` | `docs/roadmap.md`: 9 of 14 automated controls pass; 5 fail on seeded exceptions |
| App | Snowsight Streamlit `FPA_LAB.APP.FPA_COPILOT_APP` | app starts (`sql/13`) |

`sql/14_verify.sql` says ML / AI outputs are checked loosely or by eye. Cortex Analyst evaluation is documented as a live Snowsight step in `docs/snowflake_best_practices.md`; this repo does not record a post-fix score.

## Known-good figures already recorded

| Figure | Where |
|---|---|
| Cortex Analyst bp_37 evaluation scored **1/15** | `docs/snowflake_best_practices.md`, `scripts/build_answer_layer.py` |
| 15 verified queries | `docs/snowflake_best_practices.md`; `--check` reports 15 |
| FY2028 base product revenue **60691716.15** (±1) | `snowpark/test_fpa_model.py` (`test_base_numbers`); `sql/14_verify.sql` |
| FY2028 base total revenue 63119384.80, NRR 1.3006, FCF 15553944.95, RPO 78220847.51, FY2030 ending cash 84111488.28 | `sql/14_verify.sql` |
| FY2026 actual revenue 35670881.14; FY2027 actual revenue 48329344.52 | `sql/14_verify.sql`; patch comment in `sql/patches/2026-12-11_refresh_dt_and_recreate_app.sql` |
| FY2027 GAAP / non-GAAP product GM 0.6900 / 0.7246; operating margin -0.1569 / 0.1571 | `sql/14_verify.sql` |
| Q3 FY2027 GAAP operating loss -1882120.56; SBC add-back 3622921.03; amort 290160; acq 20801.52; non-GAAP OI 2051761.99 | `sql/14_verify.sql` |
| Jan 2027 deferred revenue 5202900.48; RPO 37699489.55; cRPO 19368322.10; 319 opening customers; 100 employees | `sql/14_verify.sql` |
| FY2027 product revenue variance vs budget -1243415.65 | `sql/14_verify.sql` |
| Scenario comments: FY2028 product revenue 53,249,855 (15% optimization); hosting +10% → non-GAAP OM 0.1333, GAAP product GM 0.6757 | `sql/14_verify.sql` |
| Headcount: Jan 2027 = 100; open reqs 25; FY2027 hires 14 actual / 17 planned; FY2028 people cost 26223253.60 | `sql/14_verify.sql` |
| Display figures Q12 / rev_fy (e.g. FY2027 revenue `$48,329.3K` vs Base `$49,572.8K` = `-$1,243.5K`) | `sql/14_verify.sql`, `sql/semantic_checks.sql`, `docs/account_attributes.md` |
| Ops: 31 PASS; AP invoices 61; close tasks 25; auto-match 43; controls 14 tested / 9 PASS / 5 seeded FAIL | `sql/24_verify_ops.sql`, `docs/roadmap.md` |
| Roadmap KPIs: plan 8 days to close; bank auto-match 43 of 49; AP first-pass 45 of 61 | `docs/roadmap.md` |
| Local script output matching the 14 expected values | `scripts/verify_local.py`, `scripts/headcount_local.py` |

`docs/account_attributes.md` cites `accuracy/vq_check.py` and `docs/job_req_coverage.md` cites `live-test/checklist.md`. Those paths are not in this repository.
