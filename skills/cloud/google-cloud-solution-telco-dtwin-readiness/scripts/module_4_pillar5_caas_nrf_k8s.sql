-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 4 (Pillar 5)
-- 5GC NRF (`TS 29.510`) <-> Kubernetes `kube-state-metrics` v2
-- ============================================================================
-- Purpose:
--   Verifies that REGISTERED 5G Core CNF instances (`AMF`, `SMF`, `UPF`) in
--   NRF (`NFProfile.nfInstanceId` and SBI `NFProfile.ipv4Addresses`) join to
--   fresh, canonical `kube-state-metrics` `kube_pod_info` labels (`pod`,
--   `namespace`, `node`, `host_ip`, `pod_ip`, `uid`). Requires canonical
--   `kube-state-metrics` v2 labels (legacy cAdvisor/kubelet schemas using
--   `pod_name`, `container_name`, or `node_name` must be remapped first).
--
-- Multi-Cluster, Recycled IP & FQDN-Only Safeguards:
--   * Filters NRF profiles to latest snapshot per `nfInstanceId` with
--     `nfType IN ('AMF', 'SMF', 'UPF')` and `nfStatus = 'REGISTERED'`.
--   * Deduplicates `caas_kube_pod_info_v2` to the latest fresh row per pod
--     `uid` (`timestamp` within the last 60 minutes when present, guarding
--     against recycled pod IPs from weeks-old pods; adjust `INTERVAL 60 MINUTE`
--     for daily batch exports).
--   * Scopes the join by `cluster` when present on both tables (remove or
--     leave NULL on single-cluster estates).
--   * Guards against empty strings (`'' = ''`) and unscheduled pods (`node = ''`).
--   * Grades on ALL target REGISTERED CNFs (`COUNT(*)`) so FQDN-only NFs
--     cannot drop out of the denominator and cause a false GREEN; reports
--     `nf_without_ipv4` and `ipv4_only_mapping_pct` as informational columns.
--   * Scan Cost Note: `TO_JSON_STRING(...)` disables BigQuery column pruning;
--     on multi-TB tables, replace JSON probes with direct column references
--     once Module 0B confirms your exact schema.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0% or 0 rows) : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)  : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)          : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH latest_nrf_profiles AS (
  SELECT
    TRIM(CAST(nrf.nfInstanceId AS STRING)) AS nf_instance_id,
    UPPER(TRIM(CAST(nrf.nfType AS STRING))) AS nf_type,
    UPPER(TRIM(CAST(nrf.nfStatus AS STRING))) AS nf_status,
    NULLIF(TRIM(JSON_VALUE(TO_JSON_STRING(nrf), '$.cluster')), '') AS cluster,
    nrf.ipv4Addresses
  FROM `{project_id}.{dataset_id}.core_nrf_nfprofiles` AS nrf
  WHERE NULLIF(TRIM(CAST(nrf.nfInstanceId AS STRING)), '') IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TRIM(CAST(nrf.nfInstanceId AS STRING))
    ORDER BY
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(nrf), '$.lastUpdate') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(nrf), '$.collected_at') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(nrf), '$.valid_from') AS TIMESTAMP),
        TIMESTAMP '1970-01-01 00:00:00 UTC'
      ) DESC
  ) = 1
),
target_nrf_cnfs AS (
  SELECT
    nf_instance_id,
    cluster,
    ipv4Addresses
  FROM latest_nrf_profiles
  WHERE nf_type IN ('AMF', 'SMF', 'UPF')
    AND nf_status = 'REGISTERED'
),
latest_k8s_pods AS (
  SELECT
    NULLIF(TRIM(CAST(k8s.uid AS STRING)), '') AS uid,
    NULLIF(TRIM(CAST(k8s.pod AS STRING)), '') AS pod,
    NULLIF(TRIM(CAST(k8s.node AS STRING)), '') AS node,
    NULLIF(SPLIT(TRIM(k8s.pod_ip), '/')[SAFE_OFFSET(0)], '') AS pod_ip,
    NULLIF(TRIM(JSON_VALUE(TO_JSON_STRING(k8s), '$.cluster')), '') AS cluster,
    SAFE_CAST(
      COALESCE(
        JSON_VALUE(TO_JSON_STRING(k8s), '$.timestamp'),
        JSON_VALUE(TO_JSON_STRING(k8s), '$.event_timestamp')
      ) AS TIMESTAMP
    ) AS pod_ts
  FROM `{project_id}.{dataset_id}.caas_kube_pod_info_v2` AS k8s
  WHERE NULLIF(TRIM(CAST(k8s.uid AS STRING)), '') IS NOT NULL
    -- Enforce pod freshness window when timestamp is present to prevent
    -- stale/recycled pod IPs from matching active CNFs.
    AND (
      SAFE_CAST(
        COALESCE(
          JSON_VALUE(TO_JSON_STRING(k8s), '$.timestamp'),
          JSON_VALUE(TO_JSON_STRING(k8s), '$.event_timestamp')
        ) AS TIMESTAMP
      ) IS NULL
      OR (
        SAFE_CAST(
          COALESCE(
            JSON_VALUE(TO_JSON_STRING(k8s), '$.timestamp'),
            JSON_VALUE(TO_JSON_STRING(k8s), '$.event_timestamp')
          ) AS TIMESTAMP
        ) >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 60 MINUTE)
        AND SAFE_CAST(
          COALESCE(
            JSON_VALUE(TO_JSON_STRING(k8s), '$.timestamp'),
            JSON_VALUE(TO_JSON_STRING(k8s), '$.event_timestamp')
          ) AS TIMESTAMP
        ) <= TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 5 MINUTE)
      )
    )
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TRIM(CAST(k8s.uid AS STRING))
    ORDER BY pod_ts DESC NULLS LAST
  ) = 1
),
cnf_mapping AS (
  SELECT
    nrf.nf_instance_id,
    COALESCE(
      LOGICAL_OR(
        NULLIF(SPLIT(TRIM(nrf_pod_ip), '/')[SAFE_OFFSET(0)], '') IS NOT NULL
        AND NULLIF(SPLIT(TRIM(nrf_pod_ip), '/')[SAFE_OFFSET(0)], '') NOT IN ('0.0.0.0', '127.0.0.1')
      ),
      FALSE
    ) AS has_valid_ipv4,
    COALESCE(
      LOGICAL_OR(
        k8s.pod IS NOT NULL
        AND k8s.node IS NOT NULL
      ),
      FALSE
    ) AS is_mapped_to_worker_node
  FROM target_nrf_cnfs AS nrf
  LEFT JOIN UNNEST(nrf.ipv4Addresses) AS nrf_pod_ip
  LEFT JOIN latest_k8s_pods AS k8s
    ON NULLIF(SPLIT(TRIM(nrf_pod_ip), '/')[SAFE_OFFSET(0)], '') IS NOT NULL
    AND NULLIF(SPLIT(TRIM(nrf_pod_ip), '/')[SAFE_OFFSET(0)], '') NOT IN ('0.0.0.0', '127.0.0.1')
    AND NULLIF(SPLIT(TRIM(nrf_pod_ip), '/')[SAFE_OFFSET(0)], '') = k8s.pod_ip
    -- Scope join by cluster when both tables carry a `cluster` column (falls
    -- back cleanly when omitted on single-cluster estates).
    AND (nrf.cluster IS NULL OR k8s.cluster IS NULL OR UPPER(nrf.cluster) = UPPER(k8s.cluster))
  GROUP BY nrf.nf_instance_id
)
SELECT
  'Pillar 5: 5GC NRF nfInstanceId <-> Kubernetes Pod/Node Mapping' AS audit_check,
  COUNT(*) AS total_5gc_cnf_instances,
  COUNTIF(is_mapped_to_worker_node) AS mapped_to_k8s_worker_node,
  COUNTIF(NOT has_valid_ipv4) AS nf_without_ipv4,
  ROUND(
    SAFE_DIVIDE(COUNTIF(is_mapped_to_worker_node) * 100.0, COUNT(*)),
    2
  ) AS caas_mapping_pct,
  ROUND(
    SAFE_DIVIDE(
      COUNTIF(has_valid_ipv4 AND is_mapped_to_worker_node) * 100.0,
      COUNTIF(has_valid_ipv4)
    ),
    2
  ) AS ipv4_only_mapping_pct,
  CASE
    WHEN COUNT(*) = 0 THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN SAFE_DIVIDE(COUNTIF(is_mapped_to_worker_node) * 100.0, COUNT(*)) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN SAFE_DIVIDE(COUNTIF(is_mapped_to_worker_node) * 100.0, COUNT(*)) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM cnf_mapping;
