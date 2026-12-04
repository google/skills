-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 3C (Pillar 7)
-- Bitemporal Topology (`SCD Type-2`) & `ITU-T G.8275.1` PTP Phase Lock Telemetry
-- ============================================================================
-- Purpose:
--   Audits presence of `valid_from` / `valid_to` bitemporal SCD Type-2 history
--   and fresh (non-stale) `ITU-T G.8275.1` PTP timing telemetry sourced from
--   `ieee1588-ptp-tt` (IEEE 1588e-2024, root `/ptp/instances/instance/`),
--   `ietf-ptp` (RFC 8575, root `/ptp/instance-list[instance-number]/`),
--   O-RAN `o-ran-sync`, or draft/vendor `openconfig-ptp`:
--     * `default-ds/clock-quality/clock-class` (6 = PRTC-locked T-GM;
--       7 T-GM / 135 T-BC = in-spec holdover; 140/150/160/165/248 = degraded/free-run;
--       0 is invalid per IEEE 1588 / ITU-T G.8275.1 and excluded)
--     * `parent-ds/grandmaster-clock-quality/clock-class`
--     * `time-properties-ds/time-traceable` & `frequency-traceable`
--     * `current-ds/offset-from-master`
--   Note: `pillar7_readiness_pct` measures fresh PTP telemetry + SCD Type-2
--   coverage; `prtc_locked_sites` and `in_spec_holdover_sites` report lock
--   quality separately (degraded/free-run class 248 clocks appear in telemetry
--   coverage but NOT in `prtc_locked_sites`).
--
-- Join, Freshness & Atomicity Safeguards:
--   * Correlates RAN TDD sites to PTP telemetry either directly on
--     `managed_element_id` (O-RAN `o-ran-sync` DU/RU feed) or via TMF674
--     `site_id` (CSR / Boundary Clock PTP feed: uses an anti-join against
--     distinct `ran_cm_managed_elements` IDs so CSR/T-BC rows with NULL or
--     router IDs populate site fallback while neighboring RAN DUs are
--     excluded; PTP and CM `managed_element_id` formats must be normalized).
--   * Uses a 45-minute freshness window (covering a 15-minute PM/ROP interval
--     plus batch load lag; adjust `INTERVAL 45 MINUTE` to match your ingestion
--     cadence) and rejects future-skewed rows (`> NOW() + 5 MINUTE`).
--   * Selects ONE winning PTP record atomically via a typed `STRUCT` `CASE`
--     (preferring fresh & complete element PTP -> fresh & complete site PTP ->
--     element PTP -> site PTP) so `clock_class`, `time_traceable`, and
--     `is_fresh_ptp` always come from the same row without column splicing or
--     dropping fresh site telemetry behind a stale element row.
--   * Reads `valid_from` / `valid_to` via `JSON_VALUE(TO_JSON_STRING(me), ...)`
--     so tables lacking SCD2 columns or storing DATE/DATETIME sentinels degrade
--     gracefully to RED instead of crashing with schema/type errors.
--   * Scan Cost Note: `TO_JSON_STRING(me)` disables BigQuery column pruning;
--     on multi-TB tables, replace JSON probes with direct column references
--     once Module 0B confirms your exact schema.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0% or 0 rows) : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)  : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)          : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH raw_ran_stats AS (
  SELECT COUNT(*) AS unfiltered_ran_rows
  FROM `{project_id}.{dataset_id}.ran_cm_managed_elements`
),
parsed_ptp AS (
  SELECT
    NULLIF(TRIM(CAST(managed_element_id AS STRING)), '') AS managed_element_id,
    NULLIF(TRIM(CAST(site_id AS STRING)), '') AS site_id,
    -- ITU-T G.8275.1 valid clock_class range is 1..255 (0 is reserved/invalid).
    IF(
      SAFE_CAST(clock_class AS INT64) BETWEEN 1 AND 255,
      SAFE_CAST(clock_class AS INT64),
      NULL
    ) AS clock_class,
    SAFE_CAST(time_traceable AS BOOL) AS time_traceable,
    SAFE_CAST(event_timestamp AS TIMESTAMP) AS event_ts
  FROM `{project_id}.{dataset_id}.transport_ptp_state`
),
latest_ptp_by_element AS (
  SELECT
    managed_element_id,
    site_id,
    clock_class,
    time_traceable,
    event_ts,
    COALESCE(
      event_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 45 MINUTE),
      FALSE
    ) AS is_fresh_ptp
  FROM parsed_ptp
  WHERE managed_element_id IS NOT NULL
    -- Guard against future-skewed timestamps pinning "latest" forever.
    AND (
      event_ts IS NULL
      OR event_ts <= TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 5 MINUTE)
    )
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY managed_element_id
    ORDER BY event_ts DESC NULLS LAST, clock_class DESC NULLS LAST
  ) = 1
),
ran_me_ids AS (
  SELECT DISTINCT TRIM(CAST(managed_element_id AS STRING)) AS managed_element_id
  FROM `{project_id}.{dataset_id}.ran_cm_managed_elements`
  WHERE NULLIF(TRIM(CAST(managed_element_id AS STRING)), '') IS NOT NULL
),
latest_ptp_by_site AS (
  SELECT
    p.site_id,
    p.clock_class,
    p.time_traceable,
    p.event_ts,
    COALESCE(
      p.event_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 45 MINUTE),
      FALSE
    ) AS is_fresh_ptp
  FROM parsed_ptp AS p
  -- Anti-join against RAN managed_element_ids (equality LEFT JOIN, BigQuery-safe):
  -- allows site-level CSR / T-BC clocks while blocking neighboring RAN DUs.
  -- Note: PTP and CM `managed_element_id` formats must be normalized to match.
  LEFT JOIN ran_me_ids AS r
    ON p.managed_element_id = r.managed_element_id
  WHERE p.site_id IS NOT NULL
    AND (p.managed_element_id IS NULL OR r.managed_element_id IS NULL)
    AND (
      p.event_ts IS NULL
      OR p.event_ts <= TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 5 MINUTE)
    )
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY p.site_id
    ORDER BY p.event_ts DESC NULLS LAST, p.clock_class DESC NULLS LAST
  ) = 1
),
current_tdd_sites AS (
  SELECT
    TRIM(CAST(me.managed_element_id AS STRING)) AS managed_element_id,
    NULLIF(TRIM(CAST(me.site_id AS STRING)), '') AS site_id,
    SAFE_CAST(JSON_VALUE(TO_JSON_STRING(me), '$.valid_from') AS TIMESTAMP) AS valid_from
  FROM `{project_id}.{dataset_id}.ran_cm_managed_elements` AS me
  WHERE UPPER(TRIM(CAST(me.duplex_mode AS STRING))) = 'TDD'
    AND NULLIF(TRIM(CAST(me.managed_element_id AS STRING)), '') IS NOT NULL
    -- Active SCD Type-2 rows have valid_to IS NULL or future, and valid_from not in future.
    AND (
      SAFE_CAST(JSON_VALUE(TO_JSON_STRING(me), '$.valid_to') AS TIMESTAMP) IS NULL
      OR SAFE_CAST(JSON_VALUE(TO_JSON_STRING(me), '$.valid_to') AS TIMESTAMP) > CURRENT_TIMESTAMP()
    )
    AND (
      SAFE_CAST(JSON_VALUE(TO_JSON_STRING(me), '$.valid_from') AS TIMESTAMP) IS NULL
      OR SAFE_CAST(JSON_VALUE(TO_JSON_STRING(me), '$.valid_from') AS TIMESTAMP) <= CURRENT_TIMESTAMP()
    )
),
resolved_site_ptp AS (
  SELECT
    gnb.managed_element_id,
    gnb.valid_from,
    -- Select ONE winning PTP source row atomically so freshness and clock state
    -- always come from the exact same record (never spliced across rows).
    CASE
      WHEN ptp_el.is_fresh_ptp
        AND ptp_el.clock_class IS NOT NULL
        AND ptp_el.time_traceable IS NOT NULL
        THEN STRUCT(
          ptp_el.clock_class AS clock_class,
          ptp_el.time_traceable AS time_traceable,
          TRUE AS is_fresh_ptp
        )
      WHEN ptp_site.is_fresh_ptp
        AND ptp_site.clock_class IS NOT NULL
        AND ptp_site.time_traceable IS NOT NULL
        THEN STRUCT(
          ptp_site.clock_class AS clock_class,
          ptp_site.time_traceable AS time_traceable,
          TRUE AS is_fresh_ptp
        )
      WHEN ptp_el.managed_element_id IS NOT NULL
        THEN STRUCT(
          ptp_el.clock_class AS clock_class,
          ptp_el.time_traceable AS time_traceable,
          ptp_el.is_fresh_ptp AS is_fresh_ptp
        )
      ELSE STRUCT(
        ptp_site.clock_class AS clock_class,
        ptp_site.time_traceable AS time_traceable,
        COALESCE(ptp_site.is_fresh_ptp, FALSE) AS is_fresh_ptp
      )
    END AS ptp
  FROM current_tdd_sites AS gnb
  LEFT JOIN latest_ptp_by_element AS ptp_el
    ON gnb.managed_element_id = ptp_el.managed_element_id
  LEFT JOIN latest_ptp_by_site AS ptp_site
    ON gnb.site_id = ptp_site.site_id
),
ptp_agg AS (
  SELECT
    COUNT(DISTINCT managed_element_id) AS total_5g_tdd_sites,
    COUNT(DISTINCT CASE WHEN ptp.clock_class IS NOT NULL AND ptp.time_traceable IS NOT NULL AND ptp.is_fresh_ptp AND valid_from IS NOT NULL THEN managed_element_id ELSE NULL END) AS fresh_ptp_and_scd2_sites,
    COUNT(DISTINCT CASE WHEN ptp.clock_class IS NOT NULL AND NOT ptp.is_fresh_ptp THEN managed_element_id ELSE NULL END) AS stale_ptp_sites,
    COUNT(DISTINCT CASE WHEN ptp.is_fresh_ptp AND ptp.clock_class = 6 AND ptp.time_traceable = TRUE THEN managed_element_id ELSE NULL END) AS prtc_locked_sites,
    COUNT(DISTINCT CASE WHEN ptp.is_fresh_ptp AND ptp.clock_class IN (7, 135) AND ptp.time_traceable = TRUE THEN managed_element_id ELSE NULL END) AS in_spec_holdover_sites
  FROM resolved_site_ptp
)
SELECT
  'Pillar 7: ITU-T G.8275.1 Fresh PTP Phase Sync & SCD Type-2 Coverage' AS audit_check,
  agg.total_5g_tdd_sites,
  agg.fresh_ptp_and_scd2_sites,
  agg.stale_ptp_sites,
  agg.prtc_locked_sites,
  agg.in_spec_holdover_sites,
  ROUND(
    SAFE_DIVIDE(
      agg.fresh_ptp_and_scd2_sites * 100.0,
      agg.total_5g_tdd_sites
    ),
    2
  ) AS pillar7_readiness_pct,
  CASE
    WHEN agg.total_5g_tdd_sites = 0 AND raw.unfiltered_ran_rows > 0
      THEN 'RED (0 Active TDD Sites Matched - Check duplex_mode/valid_to Values)'
    WHEN agg.total_5g_tdd_sites = 0
      THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN SAFE_DIVIDE(agg.fresh_ptp_and_scd2_sites * 100.0, agg.total_5g_tdd_sites) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN SAFE_DIVIDE(agg.fresh_ptp_and_scd2_sites * 100.0, agg.total_5g_tdd_sites) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM ptp_agg AS agg
CROSS JOIN raw_ran_stats AS raw;
