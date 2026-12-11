/* =====================================================================
   08_ml_forecast_anomaly.sql  --  run as FPA_ADMIN
   Snowflake ML functions (SNOWFLAKE.ML):
     * FORECAST: 48 months of product revenue by customer size tier
       (multi-series) -> 12-month statistical forecast vs the driver plan.
     * ANOMALY_DETECTION: daily hyperscaler hosting spend by cloud
       (AWS/AZURE/GCP), trained on 2023-2025, scored on 2026
       (3 spikes are seeded in the synthetic data).
   ===================================================================== */
USE ROLE FPA_ADMIN;
USE WAREHOUSE FPA_WH;
USE SCHEMA FPA_LAB.ML;

-- ---------------- FORECAST ----------------
CREATE OR REPLACE VIEW ML.V_PRODUCT_REVENUE_HISTORY AS
SELECT size_tier, month::TIMESTAMP_NTZ AS ts, SUM(product_rev_usd)::FLOAT AS revenue_usd
FROM FPA_LAB.CORE.V_CONSUMPTION_MONTHLY
GROUP BY size_tier, month;

CREATE OR REPLACE SNOWFLAKE.ML.FORECAST ML.PRODUCT_REVENUE_FORECASTER(
  INPUT_DATA        => TABLE(ML.V_PRODUCT_REVENUE_HISTORY),
  SERIES_COLNAME    => 'size_tier',
  TIMESTAMP_COLNAME => 'ts',
  TARGET_COLNAME    => 'revenue_usd',
  CONFIG_OBJECT     => {'ON_ERROR': 'SKIP'}
);

CALL ML.PRODUCT_REVENUE_FORECASTER!SHOW_EVALUATION_METRICS();
CALL ML.PRODUCT_REVENUE_FORECASTER!SHOW_TRAINING_LOGS();

CREATE OR REPLACE TABLE ML.PRODUCT_REVENUE_FORECAST AS
SELECT series::STRING AS size_tier, ts::DATE AS period, forecast, lower_bound, upper_bound
FROM TABLE(ML.PRODUCT_REVENUE_FORECASTER!FORECAST(FORECASTING_PERIODS => 12, CONFIG_OBJECT => {'prediction_interval': 0.9}));

-- ML (top-down, statistical) vs driver plan (bottom-up) for FY2028 product revenue
CREATE OR REPLACE VIEW ML.V_ML_VS_PLAN AS
SELECT p.period,
       p.product_rev                                     AS plan_product_rev,
       SUM(f.forecast)                                        AS ml_forecast,
       SUM(f.lower_bound)                                     AS ml_lower_90,
       SUM(f.upper_bound)                                     AS ml_upper_90,
       p.product_rev - SUM(f.forecast)                   AS plan_minus_ml,
       IFF(p.product_rev BETWEEN SUM(f.lower_bound) AND SUM(f.upper_bound), 'WITHIN BAND', 'OUTSIDE BAND') AS check_flag
FROM FPA_LAB.PLAN.FORECAST_BASE p
JOIN ML.PRODUCT_REVENUE_FORECAST f ON f.period = p.period
GROUP BY p.period, p.product_rev;

SELECT * FROM ML.V_ML_VS_PLAN ORDER BY period;

-- ---------------- ANOMALY_DETECTION ----------------
CREATE OR REPLACE VIEW ML.V_SPEND_TRAIN AS
SELECT cloud, spend_date::TIMESTAMP_NTZ AS ts, amount_usd::FLOAT AS amount_usd
FROM FPA_LAB.CORE.FCT_DAILY_HOSTING_SPEND WHERE spend_date < '2026-01-01';
CREATE OR REPLACE VIEW ML.V_SPEND_SCORE AS
SELECT cloud, spend_date::TIMESTAMP_NTZ AS ts, amount_usd::FLOAT AS amount_usd
FROM FPA_LAB.CORE.FCT_DAILY_HOSTING_SPEND WHERE spend_date >= '2026-01-01';

CREATE OR REPLACE SNOWFLAKE.ML.ANOMALY_DETECTION ML.HOSTING_ANOMALY_DETECTOR(
  INPUT_DATA        => TABLE(ML.V_SPEND_TRAIN),
  SERIES_COLNAME    => 'cloud',
  TIMESTAMP_COLNAME => 'ts',
  TARGET_COLNAME    => 'amount_usd',
  LABEL_COLNAME     => ''
);

CREATE OR REPLACE TABLE ML.HOSTING_ANOMALIES AS
SELECT series::STRING AS cloud, ts::DATE AS spend_date, y AS amount_usd, forecast, lower_bound, upper_bound,
       is_anomaly, percentile, distance
FROM TABLE(ML.HOSTING_ANOMALY_DETECTOR!DETECT_ANOMALIES(
  INPUT_DATA        => TABLE(ML.V_SPEND_SCORE),
  SERIES_COLNAME    => 'cloud',
  TIMESTAMP_COLNAME => 'ts',
  TARGET_COLNAME    => 'amount_usd',
  CONFIG_OBJECT     => {'prediction_interval': 0.995}
));

-- Expected to include the 3 seeded spikes: 2026-08-14 AWS, 2026-10-02 AZURE, 2026-11-20 GCP
SELECT cloud, spend_date, ROUND(amount_usd, 2) AS amount_usd, ROUND(upper_bound, 2) AS upper_bound
FROM ML.HOSTING_ANOMALIES WHERE is_anomaly AND amount_usd > upper_bound ORDER BY distance DESC LIMIT 10;
