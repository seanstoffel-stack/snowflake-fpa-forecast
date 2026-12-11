/* =====================================================================
   08_ml_forecast_anomaly.sql  --  run as FPA_ADMIN
   Snowflake ML functions (SNOWFLAKE.ML):
     * FORECAST: 48 months of subscription revenue by segment (multi-series)
       -> 12-month statistical forecast, compared to the driver plan.
     * ANOMALY_DETECTION: daily spend by category, trained on 2023-2025,
       scored on 2026 (3 spikes are seeded in the synthetic data).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.ML;

-- ---------------- FORECAST ----------------
CREATE OR REPLACE VIEW ML.V_SUB_REVENUE_HISTORY AS
SELECT segment, month::TIMESTAMP_NTZ AS ts, SUM(mrr_usd) AS revenue_usd
FROM FPA_LAB.CORE.FCT_SUBSCRIPTIONS
GROUP BY segment, month;

CREATE OR REPLACE SNOWFLAKE.ML.FORECAST ML.SUB_REVENUE_FORECASTER(
  INPUT_DATA        => TABLE(ML.V_SUB_REVENUE_HISTORY),
  SERIES_COLNAME    => 'segment',
  TIMESTAMP_COLNAME => 'ts',
  TARGET_COLNAME    => 'revenue_usd',
  CONFIG_OBJECT     => {'ON_ERROR': 'SKIP'}
);

CALL ML.SUB_REVENUE_FORECASTER!SHOW_EVALUATION_METRICS();
CALL ML.SUB_REVENUE_FORECASTER!SHOW_TRAINING_LOGS();

CREATE OR REPLACE TABLE ML.SUB_REVENUE_FORECAST AS
SELECT series::STRING AS segment, ts::DATE AS period, forecast, lower_bound, upper_bound
FROM TABLE(ML.SUB_REVENUE_FORECASTER!FORECAST(FORECASTING_PERIODS => 12, CONFIG_OBJECT => {'prediction_interval': 0.9}));

-- ML (top-down, statistical) vs driver plan (bottom-up) for FY2027 subscription revenue
CREATE OR REPLACE VIEW ML.V_ML_VS_PLAN AS
SELECT p.period,
       p.subscription_rev                                     AS plan_subscription_rev,
       SUM(f.forecast)                                        AS ml_forecast,
       SUM(f.lower_bound)                                     AS ml_lower_90,
       SUM(f.upper_bound)                                     AS ml_upper_90,
       p.subscription_rev - SUM(f.forecast)                   AS plan_minus_ml,
       IFF(p.subscription_rev BETWEEN SUM(f.lower_bound) AND SUM(f.upper_bound), 'WITHIN BAND', 'OUTSIDE BAND') AS check_flag
FROM FPA_LAB.PLAN.FORECAST_BASE p
JOIN ML.SUB_REVENUE_FORECAST f ON f.period = p.period
GROUP BY p.period, p.subscription_rev;

SELECT * FROM ML.V_ML_VS_PLAN ORDER BY period;

-- ---------------- ANOMALY_DETECTION ----------------
CREATE OR REPLACE VIEW ML.V_SPEND_TRAIN AS
SELECT category, spend_date::TIMESTAMP_NTZ AS ts, amount_usd::FLOAT AS amount_usd
FROM FPA_LAB.CORE.FCT_DAILY_SPEND WHERE spend_date < '2026-01-01';
CREATE OR REPLACE VIEW ML.V_SPEND_SCORE AS
SELECT category, spend_date::TIMESTAMP_NTZ AS ts, amount_usd::FLOAT AS amount_usd
FROM FPA_LAB.CORE.FCT_DAILY_SPEND WHERE spend_date >= '2026-01-01';

CREATE OR REPLACE SNOWFLAKE.ML.ANOMALY_DETECTION ML.SPEND_ANOMALY_DETECTOR(
  INPUT_DATA        => TABLE(ML.V_SPEND_TRAIN),
  SERIES_COLNAME    => 'category',
  TIMESTAMP_COLNAME => 'ts',
  TARGET_COLNAME    => 'amount_usd',
  LABEL_COLNAME     => ''
);

CREATE OR REPLACE TABLE ML.SPEND_ANOMALIES AS
SELECT series::STRING AS category, ts::DATE AS spend_date, y AS amount_usd, forecast, lower_bound, upper_bound,
       is_anomaly, percentile, distance
FROM TABLE(ML.SPEND_ANOMALY_DETECTOR!DETECT_ANOMALIES(
  INPUT_DATA        => TABLE(ML.V_SPEND_SCORE),
  SERIES_COLNAME    => 'category',
  TIMESTAMP_COLNAME => 'ts',
  TARGET_COLNAME    => 'amount_usd',
  CONFIG_OBJECT     => {'prediction_interval': 0.995}
));

-- Expected to include the 3 seeded spikes: 2026-08-14 CLOUD_COMPUTE, 2026-10-02 SAAS_TOOLS, 2026-11-20 CONTRACTORS
SELECT category, spend_date, ROUND(amount_usd, 2) AS amount_usd, ROUND(upper_bound, 2) AS upper_bound
FROM ML.SPEND_ANOMALIES WHERE is_anomaly AND amount_usd > upper_bound ORDER BY distance DESC LIMIT 10;
