-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 3A (Pillar 3)
-- Active Alarm Clearance Hygiene (`TMF642` / `O1 VES` / `3GPP TS 28.111`)
-- ============================================================================
-- Purpose:
--   Deduplicates alarm lifecycles by composite key `(sourceName, alarmId)` to
--   the latest lifecycle event (so re-raised alarms are never masked by prior
--   clears) and verifies:
--     1. Unbounded/long-horizon active "phantom alarms" older than 7 days
--        across the ENTIRE table (not hidden by a 30-day WHERE clause).
--     2. 30-day and all-time alarm clearance hygiene graded strictly on
--        MATURED alarms (`alarm_raised_time < NOW() - 7 DAY`) so <7-day grace
--        alarms never auto-pass in both numerator and denominator.
--     3. Recognition of TMF642 (`state = 'CLEARED'`) and O1 VES clears
--        (`eventSeverity IN ('NORMAL', 'CLEARED')` or
--        `perceivedSeverity = 'CLEARED'`), plus timestamp sanity bounds
--        (`alarm_cleared_time BETWEEN alarm_raised_time AND CURRENT_TIMESTAMP()`)
--        to reject epoch-0 (`1970-01-01`) sentinels and future clock skew.
--     4. Explicit reporting of NULL/empty `alarmId` rows and NULL/future
--        `alarmRaisedTime` alarms outside the matured denominator.
--
-- Scan Cost Note:
--   `TO_JSON_STRING(a)` disables BigQuery column pruning; on multi-TB tables,
--   replace JSON probes with direct column references once Module 0B confirms
--   your exact schema.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0% or 0 matured/cleared alarms) : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)                    : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)                            : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH parsed_events AS (
  SELECT
    COALESCE(NULLIF(TRIM(JSON_VALUE(TO_JSON_STRING(a), '$.sourceName')), ''), 'UNKNOWN') AS source_name,
    NULLIF(TRIM(CAST(a.alarmId AS STRING)), '') AS alarm_id,
    IF(
      SAFE_CAST(a.alarmRaisedTime AS TIMESTAMP) <= CURRENT_TIMESTAMP(),
      SAFE_CAST(a.alarmRaisedTime AS TIMESTAMP),
      NULL
    ) AS valid_raised_time,
    SAFE_CAST(a.alarmClearedTime AS TIMESTAMP) AS raw_cleared_time,
    (
      UPPER(TRIM(COALESCE(CAST(a.state AS STRING), ''))) = 'CLEARED'
      OR UPPER(TRIM(COALESCE(JSON_VALUE(TO_JSON_STRING(a), '$.eventSeverity'), ''))) IN ('NORMAL', 'CLEARED')
      OR UPPER(TRIM(COALESCE(JSON_VALUE(TO_JSON_STRING(a), '$.perceivedSeverity'), ''))) = 'CLEARED'
    ) AS is_clear_signal,
    COALESCE(
      SAFE.TIMESTAMP_MICROS(
        NULLIF(SAFE_CAST(JSON_VALUE(TO_JSON_STRING(a), '$.lastEpochMicrosec') AS INT64), 0)
      ),
      SAFE_CAST(JSON_VALUE(TO_JSON_STRING(a), '$.event_time') AS TIMESTAMP),
      SAFE_CAST(JSON_VALUE(TO_JSON_STRING(a), '$.eventTime') AS TIMESTAMP),
      IF(
        SAFE_CAST(a.alarmClearedTime AS TIMESTAMP) > TIMESTAMP '1970-01-02 00:00:00 UTC'
        AND SAFE_CAST(a.alarmClearedTime AS TIMESTAMP) <= CURRENT_TIMESTAMP()
        AND (
          SAFE_CAST(a.alarmRaisedTime AS TIMESTAMP) IS NULL
          OR SAFE_CAST(a.alarmClearedTime AS TIMESTAMP) >= SAFE_CAST(a.alarmRaisedTime AS TIMESTAMP)
        ),
        SAFE_CAST(a.alarmClearedTime AS TIMESTAMP),
        NULL
      ),
      SAFE_CAST(a.alarmRaisedTime AS TIMESTAMP)
    ) AS lifecycle_event_time
  FROM `{project_id}.{dataset_id}.fm_alarms` AS a
),
null_key_stats AS (
  SELECT COUNTIF(alarm_id IS NULL) AS null_alarm_id_rows
  FROM parsed_events
),
latest_alarm_lifecycle AS (
  SELECT
    source_name,
    alarm_id,
    -- Carry latest valid raise time across paired raise/clear event rows.
    MAX(valid_raised_time) OVER (PARTITION BY source_name, alarm_id) AS alarm_raised_time,
    raw_cleared_time,
    is_clear_signal
  FROM parsed_events
  WHERE alarm_id IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY source_name, alarm_id
    -- On equal timestamps (e.g., VES clear repeating alarmRaisedTime), prefer clear signal;
    -- if your feed emits clear + re-raise in the same second, order by a monotonic sequence column first.
    ORDER BY lifecycle_event_time DESC NULLS LAST, is_clear_signal DESC
  ) = 1
),
distinct_alarms AS (
  SELECT
    source_name,
    alarm_id,
    alarm_raised_time,
    COALESCE(
      alarm_raised_time IS NOT NULL
      AND (
        (
          is_clear_signal
          AND (
            raw_cleared_time IS NULL
            OR raw_cleared_time BETWEEN alarm_raised_time AND CURRENT_TIMESTAMP()
          )
        )
        OR (raw_cleared_time BETWEEN alarm_raised_time AND CURRENT_TIMESTAMP())
      ),
      FALSE
    ) AS is_validly_cleared
  FROM latest_alarm_lifecycle
),
metrics AS (
  SELECT
    COUNT(*) AS total_distinct_alarms_all_time,
    COUNTIF(alarm_raised_time IS NULL) AS null_or_future_raised_time_alarms,
    COUNTIF(alarm_raised_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)) AS distinct_alarms_last_30d,
    -- Grade MATURED alarms only (< NOW() - 7 DAY) so <7d alarms do not auto-pass.
    COUNTIF(
      alarm_raised_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
      AND alarm_raised_time < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
    ) AS matured_alarms_last_30d,
    COUNTIF(
      alarm_raised_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
      AND alarm_raised_time < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
      AND is_validly_cleared
    ) AS cleared_alarms_last_30d,
    COUNTIF(
      alarm_raised_time < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
    ) AS matured_alarms_all_time,
    COUNTIF(
      alarm_raised_time < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
      AND is_validly_cleared
    ) AS cleared_alarms_all_time,
    -- Unbounded across all history: matured alarms older than 7 days with no valid clearance.
    COUNTIF(
      alarm_raised_time < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
      AND NOT is_validly_cleared
    ) AS unbounded_stale_phantom_alarms
  FROM distinct_alarms
)
SELECT
  'Pillar 3: Active Alarm Clearance Hygiene (TMF642 / O1 VES / TS 28.111)' AS audit_check,
  m.total_distinct_alarms_all_time,
  m.distinct_alarms_last_30d,
  m.matured_alarms_last_30d,
  m.cleared_alarms_last_30d,
  m.unbounded_stale_phantom_alarms,
  n.null_alarm_id_rows,
  m.null_or_future_raised_time_alarms,
  ROUND(SAFE_DIVIDE(m.cleared_alarms_last_30d * 100.0, m.matured_alarms_last_30d), 2) AS clearance_hygiene_30d_pct,
  ROUND(SAFE_DIVIDE(m.cleared_alarms_all_time * 100.0, m.matured_alarms_all_time), 2) AS all_time_non_phantom_pct,
  CASE
    WHEN m.total_distinct_alarms_all_time = 0 OR m.distinct_alarms_last_30d = 0
      THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN m.matured_alarms_last_30d = 0 OR m.cleared_alarms_last_30d = 0
      THEN 'RED (No Matured/Cleared Alarms Observed)'
    WHEN LEAST(
      SAFE_DIVIDE(m.cleared_alarms_last_30d * 100.0, m.matured_alarms_last_30d),
      SAFE_DIVIDE(m.cleared_alarms_all_time * 100.0, m.matured_alarms_all_time)
    ) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN LEAST(
      SAFE_DIVIDE(m.cleared_alarms_last_30d * 100.0, m.matured_alarms_last_30d),
      SAFE_DIVIDE(m.cleared_alarms_all_time * 100.0, m.matured_alarms_all_time)
    ) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM metrics AS m
CROSS JOIN null_key_stats AS n;
