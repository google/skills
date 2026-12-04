-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 2C (Pillar 2)
-- Bridge 2 Stitchability Audit: CSR VRF <-> Core PE VRF Route Targets
-- ============================================================================
-- Purpose:
--   Audits bidirectional VRF Route Target stitching between CSRs and Core PE
--   routers using OpenConfig XPaths:
--     * `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/export-route-target`
--     * `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/import-route-target`
--   A CSR VRF is considered stitched only when BOTH directions resolve:
--     1. At least one valid CSR `export_route_targets` entry matches a Core PE
--        `import_route_targets` entry, AND
--     2. At least one valid Core PE `export_route_targets` entry matches a CSR
--        `import_route_targets` entry.
--
-- Schema & Hygiene Notes:
--   * Global `DEFAULT` / `DEFAULT_INSTANCE` routing tables (which carry no VRF
--     route targets) are excluded by OpenConfig identityref suffix and name
--     while preserving L3VRF, L2VSI/EVPN, and NULL-type VRF instances. Reads
--     `network_instance_type` or `type` safely via JSON so tables omitting
--     that column still execute cleanly.
--   * Route targets are normalized on both sides (trim, uppercase, strip
--     optional RFC/OpenConfig `target:` prefix). Literal `'AUTO'` and empty RTs
--     are neutralized to NULL before joining (never filtered out via WHERE) so
--     AUTO-only and RT-less VRFs remain in the denominator as unstitched.
--   * Deduplicates snapshot/history rows to the latest row per
--     `(router_hostname, network_instance_name)`.
--   * Scan Cost Note: `TO_JSON_STRING(instances)` disables BigQuery column
--     pruning; on multi-TB tables, replace JSON probes with direct column
--     references once Module 0B confirms your exact schema.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0%)           : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)  : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)          : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH raw_inventory_stats AS (
  SELECT COUNT(*) AS unfiltered_network_instances
  FROM `{project_id}.{dataset_id}.transport_openconfig_network_instances`
),
latest_vrf_instances AS (
  SELECT
    TRIM(CAST(instances.router_hostname AS STRING)) AS router_hostname,
    TRIM(CAST(instances.network_instance_name AS STRING)) AS network_instance_name,
    UPPER(TRIM(CAST(instances.role AS STRING))) AS role,
    instances.export_route_targets,
    instances.import_route_targets
  FROM `{project_id}.{dataset_id}.transport_openconfig_network_instances` AS instances
  WHERE NULLIF(TRIM(CAST(instances.router_hostname AS STRING)), '') IS NOT NULL
    AND NULLIF(TRIM(CAST(instances.network_instance_name AS STRING)), '') IS NOT NULL
    -- Exclude OpenConfig global default routing instance (handles 'DEFAULT',
    -- 'DEFAULT_INSTANCE', 'oc-ni-types:DEFAULT_INSTANCE', etc.) without
    -- allowlisting L3VRF only (so L2 EVPN instances remain in scope).
    AND NOT REGEXP_CONTAINS(
      UPPER(
        TRIM(
          COALESCE(
            JSON_VALUE(TO_JSON_STRING(instances), '$.network_instance_type'),
            JSON_VALUE(TO_JSON_STRING(instances), '$.type'),
            ''
          )
        )
      ),
      r'(^|:)DEFAULT(_INSTANCE)?$'
    )
    AND UPPER(TRIM(CAST(instances.network_instance_name AS STRING))) != 'DEFAULT'
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY
      UPPER(TRIM(CAST(instances.router_hostname AS STRING))),
      UPPER(TRIM(CAST(instances.network_instance_name AS STRING)))
    ORDER BY
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(instances), '$.valid_to') AS TIMESTAMP),
        TIMESTAMP '9999-12-31 23:59:59 UTC'
      ) DESC,
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(instances), '$.collected_at') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(instances), '$.event_timestamp') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(instances), '$.valid_from') AS TIMESTAMP),
        TIMESTAMP '1970-01-01 00:00:00 UTC'
      ) DESC
  ) = 1
),
csr_vrfs AS (
  SELECT
    router_hostname AS csr_hostname,
    network_instance_name AS csr_vrf,
    export_route_targets,
    import_route_targets
  FROM latest_vrf_instances
  WHERE role = 'CSR'
),
csr_export_rts AS (
  SELECT
    c.csr_hostname,
    c.csr_vrf,
    -- Neutralize 'AUTO' and empty RTs to NULL (never filter in WHERE so
    -- AUTO-only and no-RT VRFs stay in the CSR denominator).
    CASE
      WHEN NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '') = 'AUTO'
        THEN NULL
      ELSE NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '')
    END AS norm_export_rt
  FROM csr_vrfs AS c
  LEFT JOIN UNNEST(c.export_route_targets) AS raw_rt
),
csr_import_rts AS (
  SELECT
    c.csr_hostname,
    c.csr_vrf,
    CASE
      WHEN NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '') = 'AUTO'
        THEN NULL
      ELSE NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '')
    END AS norm_import_rt
  FROM csr_vrfs AS c
  LEFT JOIN UNNEST(c.import_route_targets) AS raw_rt
),
pe_distinct_import_rts AS (
  SELECT DISTINCT
    CASE
      WHEN NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '') = 'AUTO'
        THEN NULL
      ELSE NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '')
    END AS norm_import_rt
  FROM latest_vrf_instances AS pe
  INNER JOIN UNNEST(pe.import_route_targets) AS raw_rt
  WHERE pe.role = 'PE'
),
pe_distinct_export_rts AS (
  SELECT DISTINCT
    CASE
      WHEN NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '') = 'AUTO'
        THEN NULL
      ELSE NULLIF(UPPER(TRIM(REGEXP_REPLACE(raw_rt, r'(?i)^\s*target:', ''))), '')
    END AS norm_export_rt
  FROM latest_vrf_instances AS pe
  INNER JOIN UNNEST(pe.export_route_targets) AS raw_rt
  WHERE pe.role = 'PE'
),
csr_export_matches AS (
  SELECT
    c.csr_hostname,
    c.csr_vrf,
    LOGICAL_OR(p.norm_import_rt IS NOT NULL) AS has_export_to_pe_match
  FROM csr_export_rts AS c
  LEFT JOIN pe_distinct_import_rts AS p
    ON c.norm_export_rt IS NOT NULL
    AND c.norm_export_rt = p.norm_import_rt
  GROUP BY c.csr_hostname, c.csr_vrf
),
csr_import_matches AS (
  SELECT
    c.csr_hostname,
    c.csr_vrf,
    LOGICAL_OR(p.norm_export_rt IS NOT NULL) AS has_import_from_pe_match
  FROM csr_import_rts AS c
  LEFT JOIN pe_distinct_export_rts AS p
    ON c.norm_import_rt IS NOT NULL
    AND c.norm_import_rt = p.norm_export_rt
  GROUP BY c.csr_hostname, c.csr_vrf
),
bridge2_matches AS (
  SELECT
    c.csr_hostname,
    c.csr_vrf,
    (
      COALESCE(exp_m.has_export_to_pe_match, FALSE)
      AND COALESCE(imp_m.has_import_from_pe_match, FALSE)
    ) AS is_stitched_to_pe_vrf
  FROM csr_vrfs AS c
  LEFT JOIN csr_export_matches AS exp_m
    USING (csr_hostname, csr_vrf)
  LEFT JOIN csr_import_matches AS imp_m
    USING (csr_hostname, csr_vrf)
),
bridge2_agg AS (
  SELECT
    COUNT(*) AS total_csr_vrfs,
    COUNTIF(is_stitched_to_pe_vrf) AS stitched_csr_vrfs
  FROM bridge2_matches
)
SELECT
  'Bridge 2: CSR VRF <-> Core PE VRF Bidirectional Route Targets' AS bridge_name,
  agg.total_csr_vrfs,
  agg.stitched_csr_vrfs,
  ROUND(SAFE_DIVIDE(agg.stitched_csr_vrfs * 100.0, agg.total_csr_vrfs), 2) AS match_pct,
  CASE
    WHEN agg.total_csr_vrfs = 0 AND raw.unfiltered_network_instances > 0
      THEN 'RED (0 CSR VRFs Matched - Check role/network_instance_type Values)'
    WHEN agg.total_csr_vrfs = 0
      THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN SAFE_DIVIDE(agg.stitched_csr_vrfs * 100.0, agg.total_csr_vrfs) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN SAFE_DIVIDE(agg.stitched_csr_vrfs * 100.0, agg.total_csr_vrfs) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM bridge2_agg AS agg
CROSS JOIN raw_inventory_stats AS raw;
