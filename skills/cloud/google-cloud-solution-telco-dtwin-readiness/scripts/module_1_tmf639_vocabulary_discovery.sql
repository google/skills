-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 1 (Pillar 1)
-- TMF639 Resource Relationship Vocabulary Discovery (Read-Only)
-- ============================================================================
-- Purpose:
--   In TMF639 v4/v5, `resourceRelationship[].relationshipType` is an open
--   string (NOT a fixed enum). Always run this read-only vocabulary discovery
--   query before writing graph edge filters in BigQuery or Spanner.
--
-- Deduplication & Isolated Resource Note:
--   Deduplicates `tmf639_resource_inventory` to the latest row per resource
--   `id` via `QUALIFY ROW_NUMBER()` using JSON-extracted `valid_to`,
--   `lastUpdate`, or `valid_from` timestamps when present (replace with your
--   explicit snapshot/timestamp column if available for scan efficiency).
--   Retains resources with empty/NULL `resourceRelationship` arrays under
--   `'(none)'` so isolated inventory is never silently confused with an empty
--   table.
--
-- BigQuery Identifier & JSON Note:
--   BigQuery forbids '@' in column/STRUCT field identifiers. Land TMF639
--   `resourceRelationship[].resource` as a JSON column (queried via
--   `JSON_VALUE`) or rename `@referredType` to `_referredType` during staging.
--   If `resourceRelationship` itself is staged as a raw `JSON` column instead
--   of a repeated `STRUCT`, replace `UNNEST(r.resourceRelationship)` with
--   `UNNEST(JSON_QUERY_ARRAY(r.resourceRelationship))`.
--
-- Scan Cost Note:
--   `TO_JSON_STRING(r)` disables BigQuery column pruning; on multi-TB tables,
--   replace JSON probes with direct column references once Module 0B confirms
--   your exact schema.
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH latest_resources AS (
  SELECT
    TRIM(CAST(r.id AS STRING)) AS id,
    r.resourceRelationship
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
)
SELECT
  COALESCE(NULLIF(TRIM(rel.relationshipType), ''), '(none)') AS discovered_relationship_type,
  LOWER(COALESCE(NULLIF(TRIM(rel.relationshipType), ''), '(none)')) AS normalized_relationship_type,
  -- If `rel.resource` is a JSON or JSON-encoded STRING column, extract `@referredType` safely.
  -- If staged as a STRUCT with `_referredType`, replace with `rel.resource._referredType`.
  COALESCE(NULLIF(TRIM(JSON_VALUE(rel.resource, '$."@referredType"')), ''), '(none)') AS target_referred_type,
  COUNTIF(rel IS NOT NULL AND NULLIF(TRIM(rel.relationshipType), '') IS NOT NULL) AS edge_count,
  COUNT(DISTINCT r.id) AS source_resource_count,
  COUNT(DISTINCT IF(rel IS NULL, r.id, NULL)) AS isolated_resources
FROM latest_resources AS r
LEFT JOIN UNNEST(r.resourceRelationship) AS rel
GROUP BY 1, 2, 3
ORDER BY edge_count DESC, source_resource_count DESC;
