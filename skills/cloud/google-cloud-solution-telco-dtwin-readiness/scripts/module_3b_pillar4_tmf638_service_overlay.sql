-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 3B (Pillar 4)
-- Unidirectional TMF638 Service Hierarchy (CFS -> RFS -> Resource) & TMF657 SLOs
-- ============================================================================
-- Purpose:
--   Audits strict unidirectional traversal per Customer-Facing Service (CFS):
--   `CFS -> supportingService -> RFS (S-NSSAI) -> supportingResource -> TMF639 Resource`
--   and verifies quantitative `TMF657` Service Level Objective thresholds.
--
-- Integrity, Deduplication & BigQuery Planner Safeguards:
--   * Latest-version deduplication: Deduplicates `tmf638_service_inventory`
--     and `tmf639_resource_inventory` to the latest row per `id` via
--     `QUALIFY ROW_NUMBER()` BEFORE excluding `TERMINATED`/`INACTIVE` rows so
--     superseded active versions cannot mask a terminated service/resource or
--     falsely fail a newly remediated CFS.
--   * Existence check: Joins `rfs.supportingResource[].id` against active
--     `tmf639_resource_inventory` IDs so dangling/deleted resource references
--     never score as linked.
--   * All-links-valid per CFS: Aggregates per CFS via `LOGICAL_AND` over
--     non-NULL boolean predicates (`rfs.id IS NOT NULL AND res.id IS NOT NULL`)
--     so a CFS with even one broken RFS or dangling resource link fails.
--     Note: Strict 2-hop unidirectional traversal (`CFS -> RFS -> Resource`)
--     flags nested `CFS -> CFS` or `RFS -> RFS` chains as unlinked.
--   * BigQuery equi-join safe SLO check: Uses TWO equality `LEFT JOIN`s
--     (`slo_cfs` on `cfs.id` and `slo_rfs` on `rfs.id`) against deduplicated
--     quantitative TMF657 SLOs (inspecting `conformanceTarget`,
--     `thresholdTarget`, or `threshold_value` safely via JSON) -- avoiding
--     `LEFT OUTER JOIN ... ON a = b OR ...` which BigQuery rejects.
--   * Scan Cost Note: `TO_JSON_STRING(...)` disables BigQuery column pruning;
--     on multi-TB tables, replace JSON probes with direct column references
--     once Module 0B confirms your exact schema.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0%)           : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)  : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)          : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH raw_service_stats AS (
  SELECT COUNT(*) AS unfiltered_service_rows
  FROM `{project_id}.{dataset_id}.tmf638_service_inventory`
),
latest_services AS (
  SELECT
    TRIM(CAST(s.id AS STRING)) AS id,
    UPPER(TRIM(CAST(s.category AS STRING))) AS category,
    UPPER(TRIM(COALESCE(JSON_VALUE(TO_JSON_STRING(s), '$.state'), ''))) AS service_state,
    s.supportingService,
    s.supportingResource
  FROM `{project_id}.{dataset_id}.tmf638_service_inventory` AS s
  WHERE NULLIF(TRIM(CAST(s.id AS STRING)), '') IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TRIM(CAST(s.id AS STRING))
    ORDER BY
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(s), '$.valid_to') AS TIMESTAMP),
        TIMESTAMP '9999-12-31 23:59:59 UTC'
      ) DESC,
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(s), '$.lastUpdate') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(s), '$.valid_from') AS TIMESTAMP),
        TIMESTAMP '1970-01-01 00:00:00 UTC'
      ) DESC
  ) = 1
),
active_services AS (
  SELECT
    id,
    category,
    supportingService,
    supportingResource
  FROM latest_services
  WHERE service_state NOT IN ('TERMINATED', 'INACTIVE')
),
active_cfs AS (
  SELECT
    id,
    supportingService
  FROM active_services
  WHERE category = 'CFS'
),
active_rfs AS (
  SELECT
    id,
    supportingResource
  FROM active_services
  WHERE category = 'RFS'
),
latest_tmf639_resources AS (
  SELECT
    TRIM(CAST(r.id AS STRING)) AS id,
    UPPER(TRIM(COALESCE(JSON_VALUE(TO_JSON_STRING(r), '$.resourceStatus'), JSON_VALUE(TO_JSON_STRING(r), '$.state'), ''))) AS resource_state
  FROM `{project_id}.{dataset_id}.tmf639_resource_inventory` AS r
  WHERE NULLIF(TRIM(CAST(r.id AS STRING)), '') IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TRIM(CAST(r.id AS STRING))
    ORDER BY
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.valid_to') AS TIMESTAMP),
        TIMESTAMP '9999-12-31 23:59:59 UTC'
      ) DESC,
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.lastUpdate') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.valid_from') AS TIMESTAMP),
        TIMESTAMP '1970-01-01 00:00:00 UTC'
      ) DESC
  ) = 1
),
valid_tmf639_resources AS (
  SELECT id
  FROM latest_tmf639_resources
  WHERE resource_state NOT IN ('TERMINATED', 'INACTIVE', 'RETIRED')
),
slo_candidates AS (
  SELECT
    TRIM(CAST(slo.service_id AS STRING)) AS service_id,
    COALESCE(
      JSON_VALUE(TO_JSON_STRING(slo), '$.conformanceTarget'),
      JSON_VALUE(TO_JSON_STRING(slo), '$.thresholdTarget'),
      JSON_VALUE(TO_JSON_STRING(slo), '$.threshold_value')
    ) AS raw_target_scalar,
    COALESCE(
      JSON_QUERY(TO_JSON_STRING(slo), '$.conformanceTarget'),
      JSON_QUERY(TO_JSON_STRING(slo), '$.thresholdTarget'),
      JSON_QUERY(TO_JSON_STRING(slo), '$.threshold_value')
    ) AS raw_target_json
  FROM `{project_id}.{dataset_id}.tmf657_service_level_objectives` AS slo
  WHERE NULLIF(TRIM(CAST(slo.id AS STRING)), '') IS NOT NULL
    AND NULLIF(TRIM(CAST(slo.service_id AS STRING)), '') IS NOT NULL
),
slo_services AS (
  -- Deduplicate service IDs that carry at least one non-empty quantitative
  -- TMF657 SLO threshold (`conformanceTarget`, `thresholdTarget`, or
  -- `threshold_value`, rejecting empty strings and all-NULL STRUCTs).
  SELECT DISTINCT service_id
  FROM slo_candidates
  WHERE NULLIF(TRIM(raw_target_scalar), '') IS NOT NULL
    OR (
      raw_target_json IS NOT NULL
      AND REGEXP_CONTAINS(raw_target_json, r':\s*(-?[0-9]|"[^"]|true|false)')
    )
),
cfs_traversal AS (
  SELECT
    cfs.id AS cfs_id,
    -- All-links-valid: every supportingService -> RFS and supportingResource -> TMF639
    -- link under this CFS must resolve (only non-NULL IS NOT NULL predicates fed to LOGICAL_AND).
    COALESCE(
      LOGICAL_AND(rfs.id IS NOT NULL AND res.id IS NOT NULL),
      FALSE
    ) AS all_links_resolved,
    -- Quantitative TMF657 SLO attached at either CFS or RFS level via two equi-joins.
    COALESCE(
      LOGICAL_OR(slo_cfs.service_id IS NOT NULL OR slo_rfs.service_id IS NOT NULL),
      FALSE
    ) AS has_quantitative_slo
  FROM active_cfs AS cfs
  LEFT JOIN UNNEST(cfs.supportingService) AS rfs_ref
  LEFT JOIN active_rfs AS rfs
    ON NULLIF(TRIM(CAST(rfs_ref.id AS STRING)), '') = rfs.id
  LEFT JOIN UNNEST(rfs.supportingResource) AS res_ref
  LEFT JOIN valid_tmf639_resources AS res
    ON NULLIF(TRIM(CAST(res_ref.id AS STRING)), '') = res.id
  LEFT JOIN slo_services AS slo_cfs
    ON slo_cfs.service_id = cfs.id
  LEFT JOIN slo_services AS slo_rfs
    ON slo_rfs.service_id = rfs.id
  GROUP BY cfs.id
),
cfs_agg AS (
  SELECT
    COUNT(*) AS total_cfs_services,
    COUNTIF(all_links_resolved AND has_quantitative_slo) AS fully_linked_cfs_services
  FROM cfs_traversal
)
SELECT
  'Pillar 4: TMF638 Unidirectional CFS -> RFS -> TMF639 Resource & TMF657 SLOs' AS audit_check,
  agg.total_cfs_services,
  agg.fully_linked_cfs_services,
  ROUND(
    SAFE_DIVIDE(
      agg.fully_linked_cfs_services * 100.0,
      agg.total_cfs_services
    ),
    2
  ) AS service_overlay_readiness_pct,
  CASE
    WHEN agg.total_cfs_services = 0 AND raw.unfiltered_service_rows > 0
      THEN 'RED (0 Active CFS Rows Matched - Check category/state Values)'
    WHEN agg.total_cfs_services = 0
      THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN SAFE_DIVIDE(agg.fully_linked_cfs_services * 100.0, agg.total_cfs_services) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN SAFE_DIVIDE(agg.fully_linked_cfs_services * 100.0, agg.total_cfs_services) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM cfs_agg AS agg
CROSS JOIN raw_service_stats AS raw;
