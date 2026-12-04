-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 0A
-- Table & Partition Introspection (Read-Only Templated SQL)
-- ============================================================================
-- Purpose:
--   Single-statement read-only templated diagnostic SQL query for Brownfield
--   Raw (Posture B) and Brownfield Curated (Posture C) Google Cloud telco
--   estates. Inspects table sizes, true partition counts (excluding BigQuery
--   pseudo-partitions), staleness, and storage economics.
--
-- Safe Identifier Substitution:
--   BigQuery @parameters cannot parameterize project or dataset identifiers.
--   Validate `{project_id}` and `{dataset_id}` against `^[a-zA-Z0-9_-]+$`
--   before substituting them into this template.
--
-- Scale Limit (> 1,000 Tables):
--   BigQuery `INFORMATION_SCHEMA.PARTITIONS` rejects queries scanning more
--   than 1,000 tables in a single dataset ("attempted to read too many
--   tables"). On large Tier-1 data lakes (> 1,000 tables), add a prefix filter
--   (e.g., `WHERE table_name LIKE 'ran_%'` or `WHERE table_name IN (...)`) to
--   both `TABLES` and `PARTITIONS`, or fall back to
--   `INFORMATION_SCHEMA.TABLE_STORAGE` for dataset-wide storage introspection.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0%)           : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)  : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)          : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Table-level size, row count, staleness, and partition summary.
WITH partitioned_tables AS (
  SELECT DISTINCT table_name
  FROM `{project_id}.{dataset_id}.INFORMATION_SCHEMA.COLUMNS`
  WHERE is_partitioning_column = 'YES'
),
partition_summary AS (
  SELECT
    p.table_name,
    -- Exclude BigQuery pseudo-partitions (__NULL__, __UNPARTITIONED__, __STREAMING_UNPARTITIONED__).
    COUNT(DISTINCT IF(p.partition_id NOT LIKE '\\_\\_%', p.partition_id, NULL)) AS partition_count,
    MIN(IF(p.partition_id NOT LIKE '\\_\\_%', p.partition_id, NULL)) AS earliest_partition_id,
    MAX(IF(p.partition_id NOT LIKE '\\_\\_%', p.partition_id, NULL)) AS latest_partition_id,
    COALESCE(SUM(p.total_rows), 0) AS total_rows,
    COALESCE(SUM(p.total_logical_bytes), 0) AS total_logical_bytes,
    MAX(p.last_modified_time) AS last_modified_time
  FROM `{project_id}.{dataset_id}.INFORMATION_SCHEMA.PARTITIONS` AS p
  GROUP BY p.table_name
)
SELECT
  t.table_name,
  t.table_type,
  (pt.table_name IS NOT NULL OR COALESCE(p.partition_count, 0) > 0) AS is_partitioned,
  COALESCE(p.partition_count, 0) AS partition_count,
  p.earliest_partition_id,
  p.latest_partition_id,
  p.last_modified_time,
  COALESCE(p.total_rows, 0) AS total_rows,
  ROUND(COALESCE(p.total_logical_bytes, 0) / POW(1024, 3), 2) AS logical_gb,
  CASE
    WHEN t.table_type IN ('VIEW', 'MATERIALIZED VIEW', 'EXTERNAL')
      THEN 'INFO (View/External Table - Inspect Underlying Source)'
    WHEN COALESCE(p.total_rows, 0) = 0
      THEN 'RED (0 rows - Stale/Empty Table)'
    WHEN p.last_modified_time < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
      THEN 'WARNING (Not Modified in 7+ Days)'
    WHEN NOT (pt.table_name IS NOT NULL OR COALESCE(p.partition_count, 0) > 0)
      AND COALESCE(p.total_rows, 0) > 10000000
      THEN 'WARNING (Unpartitioned High-Volume Table)'
    ELSE 'OK'
  END AS table_hygiene_note
FROM `{project_id}.{dataset_id}.INFORMATION_SCHEMA.TABLES` AS t
LEFT JOIN partition_summary AS p
  USING (table_name)
LEFT JOIN partitioned_tables AS pt
  USING (table_name)
ORDER BY logical_gb DESC, t.table_name;
