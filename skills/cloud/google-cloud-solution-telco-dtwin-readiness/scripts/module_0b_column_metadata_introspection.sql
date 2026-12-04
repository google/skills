-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 0B
-- Column & Nested Field-Path Metadata Introspection (Read-Only Templated SQL)
-- ============================================================================
-- Purpose:
--   Single-statement read-only templated diagnostic SQL query for Brownfield
--   Raw (Posture B) and Brownfield Curated (Posture C) Google Cloud telco
--   estates. Uses `INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` to expose nested
--   `STRUCT` leaves (required for TMF639, 3GPP TS 28.541, and TS 29.510
--   schemas) while excluding hidden BigQuery pseudo-columns.
--
-- Safe Identifier Substitution:
--   BigQuery @parameters cannot parameterize project or dataset identifiers.
--   Validate `{project_id}` and `{dataset_id}` against `^[a-zA-Z0-9_-]+$`
--   before substituting them into this template.
-- ============================================================================

-- Inspect top-level columns and nested STRUCT leaves while hiding pseudo-columns.
SELECT
  cfp.table_name,
  cfp.column_name,
  cfp.field_path,
  cfp.data_type,
  c.is_nullable,
  c.is_partitioning_column
FROM `{project_id}.{dataset_id}.INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` AS cfp
LEFT JOIN `{project_id}.{dataset_id}.INFORMATION_SCHEMA.COLUMNS` AS c
  ON cfp.table_name = c.table_name
  AND cfp.column_name = c.column_name
WHERE COALESCE(c.is_hidden, 'NO') = 'NO'
  AND cfp.field_path NOT IN ('_PARTITIONTIME', '_PARTITIONDATE', '_FILE_NAME')
ORDER BY cfp.table_name, c.ordinal_position, cfp.field_path;
