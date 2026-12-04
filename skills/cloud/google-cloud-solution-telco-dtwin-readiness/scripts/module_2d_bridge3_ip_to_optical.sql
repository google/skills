-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 2D (Pillar 2)
-- Bridge 3 Stitchability Audit: IP/MPLS Links <-> Optical DWDM Trail / SRLG
-- ============================================================================
-- Purpose:
--   Evaluates whether Core IP/MPLS links carry valid IETF RFC 8345
--   `supporting-link` underlay references (verified against `optical_trails`)
--   or non-empty IETF RFC 9552 BGP-LS `SRLG` (Shared Risk Link Group) IDs to
--   correlate multi-link fiber cuts.
--
-- Deduplication & Schema Safeguards:
--   * Deduplicates repeated BGP-LS speaker / collection snapshots to the
--     latest row per `link_id` (`collected_at DESC` via JSON fallback so
--     tables lacking `collected_at` still execute cleanly).
--   * Handles both repeated `srlg_list`/`srlg_id` ARRAY columns and scalar
--     `srlg_id` columns safely via JSON inspection -- never applies raw
--     `IS NOT NULL` to repeated fields (where BigQuery stores NULL as `[]`),
--     and excludes sentinel placeholders (`''`, `'0'`, `'N/A'`, `'UNKNOWN'`).
--   * Joins `supporting_optical_trail_id` against `optical_trails.id` so
--     dangling or deleted trail references never score as mapped. For
--     SRLG-only estates without an `optical_trails` table, replace the
--     `valid_optical_trails` CTE body with `SELECT CAST(NULL AS STRING) AS trail_id`.
--   * Scan Cost Note: `TO_JSON_STRING(l)` disables BigQuery column pruning;
--     on multi-TB tables, replace JSON probes with direct column references
--     once Module 0B confirms your exact schema.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0%)           : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)  : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)          : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH latest_ip_links AS (
  SELECT
    TRIM(CAST(l.link_id AS STRING)) AS link_id,
    l.local_router,
    l.local_interface,
    l.remote_router,
    CASE
      WHEN NULLIF(UPPER(TRIM(CAST(l.supporting_optical_trail_id AS STRING))), '')
        IN ('0', 'N/A', 'NA', 'UNKNOWN', 'NONE', 'NULL')
        THEN NULL
      ELSE NULLIF(TRIM(CAST(l.supporting_optical_trail_id AS STRING)), '')
    END AS clean_optical_trail_id,
    -- Safely inspect `srlg_list` or `srlg_id` whether staged as ARRAY or scalar.
    COALESCE(
      JSON_QUERY(TO_JSON_STRING(l), '$.srlg_list'),
      JSON_QUERY(TO_JSON_STRING(l), '$.srlg_id')
    ) AS raw_srlg_json
  FROM `{project_id}.{dataset_id}.transport_bgpls_links` AS l
  WHERE NULLIF(TRIM(CAST(l.link_id AS STRING)), '') IS NOT NULL
  -- Deduplicate multi-speaker / historical BGP-LS snapshots to latest `collected_at`.
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TRIM(CAST(l.link_id AS STRING))
    ORDER BY
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(l), '$.collected_at') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(l), '$.event_timestamp') AS TIMESTAMP),
        TIMESTAMP '1970-01-01 00:00:00 UTC'
      ) DESC
  ) = 1
),
valid_optical_trails AS (
  SELECT DISTINCT TRIM(CAST(id AS STRING)) AS trail_id
  FROM `{project_id}.{dataset_id}.optical_trails`
  WHERE NULLIF(TRIM(CAST(id AS STRING)), '') IS NOT NULL
),
evaluated_links AS (
  SELECT
    ip.link_id,
    ip.clean_optical_trail_id,
    ot.trail_id IS NOT NULL AS has_valid_optical_trail,
    CASE
      WHEN ip.raw_srlg_json IS NULL THEN FALSE
      WHEN STARTS_WITH(TRIM(ip.raw_srlg_json), '[') THEN
        EXISTS(
          SELECT 1
          FROM UNNEST(JSON_QUERY_ARRAY(ip.raw_srlg_json)) AS elem
          WHERE NULLIF(UPPER(TRIM(JSON_VALUE(elem))), '') IS NOT NULL
            AND UPPER(TRIM(JSON_VALUE(elem))) NOT IN ('0', 'N/A', 'NA', 'UNKNOWN', 'NONE', 'NULL')
        )
      ELSE
        NULLIF(UPPER(TRIM(JSON_VALUE(ip.raw_srlg_json))), '') IS NOT NULL
        AND UPPER(TRIM(JSON_VALUE(ip.raw_srlg_json))) NOT IN ('0', 'N/A', 'NA', 'UNKNOWN', 'NONE', 'NULL')
    END AS has_valid_srlg
  FROM latest_ip_links AS ip
  LEFT JOIN valid_optical_trails AS ot
    ON ip.clean_optical_trail_id = ot.trail_id
)
SELECT
  'Bridge 3: IP/MPLS Link <-> Optical DWDM Trail / SRLG' AS bridge_name,
  COUNT(*) AS total_core_ip_links,
  COUNTIF(has_valid_optical_trail OR has_valid_srlg) AS optically_mapped_links,
  COUNTIF(clean_optical_trail_id IS NOT NULL AND NOT has_valid_optical_trail) AS dangling_optical_trail_refs,
  ROUND(
    SAFE_DIVIDE(
      COUNTIF(has_valid_optical_trail OR has_valid_srlg) * 100.0,
      COUNT(*)
    ),
    2
  ) AS match_pct,
  CASE
    WHEN COUNT(*) = 0 THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN SAFE_DIVIDE(COUNTIF(has_valid_optical_trail OR has_valid_srlg) * 100.0, COUNT(*)) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN SAFE_DIVIDE(COUNTIF(has_valid_optical_trail OR has_valid_srlg) * 100.0, COUNT(*)) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM evaluated_links;
