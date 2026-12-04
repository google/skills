-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 2B (Pillar 2)
-- Bridge 1 Stitchability Audit: RAN (`EP_NgU` / `EP_F1U`) <-> Access CSR
-- ============================================================================
-- Purpose:
--   Evaluates the percentage of active 5G gNodeBs/CUs/DUs that successfully
--   join to a Cell Site Router (CSR) subinterface via 3GPP TS 28.541 user-plane
--   Endpoint IOC `localAddress` (`EP_F1U`, `EP_NgU`, `EP_N3` -- extend the
--   `ep_type` filter for vendor equivalents like `IpInterface`, `IPNO`, `IVIF`),
--   Site+VLAN match, OR OpenConfig LLDP neighbor discovery.
--
-- Hygiene & Scale Safeguards:
--   * Filters `ran_cm_managed_elements` to current SCD Type-2 rows only.
--   * Strips CIDR suffixes (`ip/len`), excludes sentinel IPv4 ranges
--     (`0.0.0.0/8`, `127.0.0.0/8`, `169.254.0.0/16`), requires CSR prefix
--     length `BETWEEN 16 AND 32`, and scopes subnet matching by `site_id`
--     when present on both sides to avoid overlapping RFC1918 false positives.
--   * Excludes sentinel VLANs (`0`, `1`, `4095`) and empty string keys.
--   * Grades on ALL active RAN nodes (`COUNT(*)`) so unstitched IPv6-only
--     nodes can never drop out of the denominator and cause a false GREEN;
--     reports `ipv6_only_nodes` and `ipv4_only_match_pct` as informational
--     columns alongside the graded overall `match_pct`.
--   * LLDP Note: If `managed_element_id` is a 3GPP DN (`ManagedElement=gNB1`)
--     while `lldp_neighbor_system_name` is a bare hostname/FQDN, join Match 3
--     using your staged hostname column or strip the DN prefix.
--   * Scan Cost Note: `TO_JSON_STRING(gnb)` disables BigQuery column pruning;
--     on multi-TB tables, replace JSON probes with direct column references
--     once Module 0B confirms your exact schema.
--
-- Scoring Rubric (Contiguous Scale):
--   * RED    (< 50.0%)           : Critical Blocker (AN Level 1-2)
--   * YELLOW (50.0% to < 95.0%)  : Partial Readiness / Single-Domain Pilot (AN Level 3)
--   * GREEN  (>= 95.0%)          : Production Cross-Domain Twin Ready (AN Level 4)
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH current_ran_elements AS (
  SELECT
    TRIM(CAST(gnb.managed_element_id AS STRING)) AS managed_element_id,
    NULLIF(TRIM(CAST(gnb.site_id AS STRING)), '') AS site_id
  FROM `{project_id}.{dataset_id}.ran_cm_managed_elements` AS gnb
  WHERE NULLIF(TRIM(CAST(gnb.managed_element_id AS STRING)), '') IS NOT NULL
    AND (
      SAFE_CAST(JSON_VALUE(TO_JSON_STRING(gnb), '$.valid_to') AS TIMESTAMP) IS NULL
      OR SAFE_CAST(JSON_VALUE(TO_JSON_STRING(gnb), '$.valid_to') AS TIMESTAMP) > CURRENT_TIMESTAMP()
    )
    AND (
      SAFE_CAST(JSON_VALUE(TO_JSON_STRING(gnb), '$.valid_from') AS TIMESTAMP) IS NULL
      OR SAFE_CAST(JSON_VALUE(TO_JSON_STRING(gnb), '$.valid_from') AS TIMESTAMP) <= CURRENT_TIMESTAMP()
    )
),
ran_endpoints_raw AS (
  SELECT
    gnb.managed_element_id,
    gnb.site_id,
    ep.ep_type,
    NET.SAFE_IP_FROM_STRING(
      NULLIF(SPLIT(TRIM(ep.localAddress.ipAddress), '/')[SAFE_OFFSET(0)], '')
    ) AS ran_ip_bytes,
    ep.localAddress.vlanId AS ran_vlan_id
  FROM current_ran_elements AS gnb
  LEFT JOIN `{project_id}.{dataset_id}.ran_cm_endpoints` AS ep
    ON gnb.managed_element_id = TRIM(CAST(ep.managed_element_id AS STRING))
    -- Restrict to user-plane / backhaul EPs; extend with vendor equivalents
    -- (e.g., 'IPINTERFACE', 'IPNO', 'IVIF') if staged under vendor IOC names.
    AND UPPER(TRIM(ep.ep_type)) IN ('EP_F1U', 'EP_NGU', 'EP_N3')
),
ran_endpoints AS (
  SELECT
    managed_element_id,
    site_id,
    ep_type,
    CASE
      WHEN BYTE_LENGTH(ran_ip_bytes) = 4
        AND NET.IP_TRUNC(ran_ip_bytes, 8) NOT IN (
          NET.IP_FROM_STRING('0.0.0.0'),
          NET.IP_FROM_STRING('127.0.0.0')
        )
        AND NET.IP_TRUNC(ran_ip_bytes, 16) != NET.IP_FROM_STRING('169.254.0.0')
        THEN ran_ip_bytes
      ELSE NULL
    END AS valid_ran_ipv4_bytes,
    COALESCE(BYTE_LENGTH(ran_ip_bytes) = 16, FALSE) AS is_ran_ipv6,
    IF(ran_vlan_id NOT IN (0, 1, 4095), ran_vlan_id, NULL) AS valid_ran_vlan_id
  FROM ran_endpoints_raw
),
distinct_ran_nodes AS (
  SELECT
    managed_element_id,
    COALESCE(LOGICAL_OR(valid_ran_ipv4_bytes IS NOT NULL), FALSE) AS has_valid_ipv4,
    COALESCE(LOGICAL_OR(is_ran_ipv6), FALSE) AS has_valid_ipv6
  FROM ran_endpoints
  GROUP BY managed_element_id
),
csr_interfaces_raw AS (
  SELECT
    router_hostname,
    NULLIF(TRIM(CAST(site_id AS STRING)), '') AS site_id,
    interface_name,
    subinterface_index,
    NET.SAFE_IP_FROM_STRING(
      NULLIF(SPLIT(TRIM(ipv4_address), '/')[SAFE_OFFSET(0)], '')
    ) AS csr_ip_bytes,
    ipv4_prefix_length,
    IF(vlan_id NOT IN (0, 1, 4095), vlan_id, NULL) AS valid_csr_vlan_id,
    NULLIF(TRIM(CAST(lldp_neighbor_system_name AS STRING)), '') AS lldp_neighbor_system_name
  FROM `{project_id}.{dataset_id}.transport_openconfig_interfaces`
  WHERE UPPER(TRIM(role)) = 'CSR'
),
csr_interfaces AS (
  SELECT
    router_hostname,
    site_id,
    interface_name,
    subinterface_index,
    CASE
      WHEN BYTE_LENGTH(csr_ip_bytes) = 4
        AND NET.IP_TRUNC(csr_ip_bytes, 8) NOT IN (
          NET.IP_FROM_STRING('0.0.0.0'),
          NET.IP_FROM_STRING('127.0.0.0')
        )
        AND NET.IP_TRUNC(csr_ip_bytes, 16) != NET.IP_FROM_STRING('169.254.0.0')
        THEN csr_ip_bytes
      ELSE NULL
    END AS valid_csr_ipv4_bytes,
    ipv4_prefix_length,
    valid_csr_vlan_id,
    lldp_neighbor_system_name
  FROM csr_interfaces_raw
),
csr_prefix_lengths AS (
  SELECT DISTINCT ipv4_prefix_length
  FROM csr_interfaces
  WHERE valid_csr_ipv4_bytes IS NOT NULL
    -- Enforce >= /16 to prevent broad aggregate/management routes (e.g., /8)
    -- from falsely stitching all RFC1918 RAN endpoints.
    AND ipv4_prefix_length BETWEEN 16 AND 32
),
ran_subnets AS (
  SELECT
    r.managed_element_id,
    r.site_id,
    p.ipv4_prefix_length,
    NET.IP_TRUNC(r.valid_ran_ipv4_bytes, p.ipv4_prefix_length) AS subnet_ip
  FROM ran_endpoints AS r
  CROSS JOIN csr_prefix_lengths AS p
  WHERE r.valid_ran_ipv4_bytes IS NOT NULL
),
csr_subnets AS (
  SELECT DISTINCT
    site_id,
    ipv4_prefix_length,
    NET.IP_TRUNC(valid_csr_ipv4_bytes, ipv4_prefix_length) AS subnet_ip
  FROM csr_interfaces
  WHERE valid_csr_ipv4_bytes IS NOT NULL
    AND ipv4_prefix_length BETWEEN 16 AND 32
),
stitched_ran_nodes AS (
  -- Match 1: Equality join on truncated IPv4 subnet + prefix length, scoped by site_id when present
  SELECT DISTINCT r.managed_element_id
  FROM ran_subnets AS r
  INNER JOIN csr_subnets AS c
    ON r.ipv4_prefix_length = c.ipv4_prefix_length
    AND r.subnet_ip = c.subnet_ip
    AND (r.site_id IS NULL OR c.site_id IS NULL OR UPPER(r.site_id) = UPPER(c.site_id))
  UNION ALL
  -- Match 2: Equality join on TMF674 Site ID + non-sentinel 802.1Q VLAN ID
  SELECT DISTINCT r.managed_element_id
  FROM ran_endpoints AS r
  INNER JOIN csr_interfaces AS c
    ON UPPER(r.site_id) = UPPER(c.site_id)
    AND r.valid_ran_vlan_id = c.valid_csr_vlan_id
  WHERE r.site_id IS NOT NULL
    AND c.site_id IS NOT NULL
    AND r.valid_ran_vlan_id IS NOT NULL
    AND c.valid_csr_vlan_id IS NOT NULL
  UNION ALL
  -- Match 3: Case-insensitive equality join on OpenConfig LLDP neighbor system-name
  SELECT DISTINCT r.managed_element_id
  FROM ran_endpoints AS r
  INNER JOIN csr_interfaces AS c
    ON UPPER(r.managed_element_id) = UPPER(c.lldp_neighbor_system_name)
  WHERE c.lldp_neighbor_system_name IS NOT NULL
),
bridge1_matches AS (
  SELECT
    n.managed_element_id,
    n.has_valid_ipv4,
    (n.has_valid_ipv6 AND NOT n.has_valid_ipv4) AS is_ipv6_only,
    s.managed_element_id IS NOT NULL AS is_stitched_to_csr
  FROM distinct_ran_nodes AS n
  LEFT JOIN (SELECT DISTINCT managed_element_id FROM stitched_ran_nodes) AS s
    USING (managed_element_id)
)
SELECT
  'Bridge 1: RAN (EP_F1U/EP_NgU) <-> Transport CSR' AS bridge_name,
  COUNT(*) AS total_ran_nodes,
  COUNTIF(is_stitched_to_csr) AS stitched_ran_nodes,
  COUNTIF(is_ipv6_only) AS ipv6_only_nodes,
  ROUND(SAFE_DIVIDE(COUNTIF(is_stitched_to_csr) * 100.0, COUNT(*)), 2) AS match_pct,
  ROUND(
    SAFE_DIVIDE(
      COUNTIF(has_valid_ipv4 AND is_stitched_to_csr) * 100.0,
      COUNTIF(has_valid_ipv4)
    ),
    2
  ) AS ipv4_only_match_pct,
  CASE
    WHEN COUNT(*) = 0 THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN SAFE_DIVIDE(COUNTIF(is_stitched_to_csr) * 100.0, COUNT(*)) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN SAFE_DIVIDE(COUNTIF(is_stitched_to_csr) * 100.0, COUNT(*)) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM bridge1_matches;
