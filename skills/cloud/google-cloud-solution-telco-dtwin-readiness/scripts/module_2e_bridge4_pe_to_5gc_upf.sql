-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 2E (Pillar 2)
-- Bridge 4 Stitchability Audit: Core PE Router <-> 5G Core UPF / NRF / Slice
-- ============================================================================
-- Purpose:
--   Correlates active Core PE VRF / BGP L3VPN routes (`BMP`) to REGISTERED
--   5G Core UPF `N3` GTP-U user-plane tunnel endpoints (`3GPP TS 29.281`) and
--   slices extracted from `NRF` `NFProfile` (`3GPP TS 29.510`) via:
--     * `upfInfo.interfaceUpfInfoList[interfaceType=N3].ipv4EndpointAddresses`
--       (NOT top-level `NFProfile.ipv4Addresses`, which is the SBI/control IP)
--     * `upfInfo.sNssaiUpfInfoList` (`sNssai.sst`, `sNssai.sd`)
--
-- Route Matching & Hygiene Safeguards:
--   * Filters NRF profiles to latest snapshot per `nfInstanceId` with
--     `nfType = 'UPF'` and `nfStatus = 'REGISTERED'`.
--   * Strips CIDR suffixes (`ip/len`), excludes sentinel IPv4 ranges
--     (`0.0.0.0/8`, `127.0.0.0/8`, `169.254.0.0/16`), requires PE route prefix
--     length `BETWEEN 16 AND 32` (preventing broad `/8` summaries from
--     swallowing unrelated UPFs), deduplicates BMP route state per
--     `(router_hostname, network_instance_name, route_prefix, prefix_length,
--     peer/RD/path_id)` to the latest update FIRST (omitting `next_hop_ip`
--     because BGP MP_UNREACH withdraws carry NULL next-hop), and then excludes
--     withdrawn routes (`is_withdrawn = FALSE`) so a later withdraw suppresses
--     an earlier announce without masking a live redundant path.
--     Note: Without a peer/path column in the staged BMP table, a multi-path
--     prefix can still be dropped by a single-path withdraw.
--   * Normalizes `s_nssai_id` on BOTH sides (uppercase hex SD, treats empty
--     string `''` as NULL wildcard, appends `'-FFFFFF'` when PE slice specifies
--     SST-only such as `'1'`).
--   * Match 2 (next-hop fallback) requires validated non-sentinel IPv4 bytes
--     and `prefix_length = 32`.
--   * Note: IPv6-only UPFs (`ipv6EndpointAddresses`) require an IPv6 RIB
--     audit if `ipv4EndpointAddresses` is unused in the operator's N3 plane.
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
  SELECT nrf.*
  FROM `{project_id}.{dataset_id}.core_nrf_nfprofiles` AS nrf
  WHERE NULLIF(TRIM(nrf.nfInstanceId), '') IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TRIM(nrf.nfInstanceId)
    ORDER BY
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(nrf), '$.lastUpdate') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(nrf), '$.collected_at') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(nrf), '$.valid_from') AS TIMESTAMP),
        TIMESTAMP '1970-01-01 00:00:00 UTC'
      ) DESC
  ) = 1
),
registered_upfs AS (
  SELECT *
  FROM latest_nrf_profiles
  WHERE UPPER(TRIM(nfType)) = 'UPF'
    AND UPPER(TRIM(nfStatus)) = 'REGISTERED'
),
upf_n3_endpoints_raw AS (
  SELECT
    TRIM(nrf.nfInstanceId) AS upf_nf_instance_id,
    NET.SAFE_IP_FROM_STRING(
      NULLIF(SPLIT(TRIM(upf_n3_ip), '/')[SAFE_OFFSET(0)], '')
    ) AS upf_n3_ip_bytes
  FROM registered_upfs AS nrf
  LEFT JOIN UNNEST(nrf.upfInfo.interfaceUpfInfoList) AS iface
    ON UPPER(TRIM(iface.interfaceType)) = 'N3'
  LEFT JOIN UNNEST(iface.ipv4EndpointAddresses) AS upf_n3_ip
),
upf_n3_endpoints AS (
  SELECT
    upf_nf_instance_id,
    CASE
      WHEN BYTE_LENGTH(upf_n3_ip_bytes) = 4
        AND NET.IP_TRUNC(upf_n3_ip_bytes, 8) NOT IN (
          NET.IP_FROM_STRING('0.0.0.0'),
          NET.IP_FROM_STRING('127.0.0.0')
        )
        AND NET.IP_TRUNC(upf_n3_ip_bytes, 16) != NET.IP_FROM_STRING('169.254.0.0')
        THEN upf_n3_ip_bytes
      ELSE NULL
    END AS valid_upf_n3_ipv4_bytes
  FROM upf_n3_endpoints_raw
),
distinct_upf_instances AS (
  SELECT DISTINCT upf_nf_instance_id
  FROM upf_n3_endpoints
),
upf_slices AS (
  SELECT
    TRIM(nrf.nfInstanceId) AS upf_nf_instance_id,
    CASE
      WHEN snssai_info.sNssai.sst IS NOT NULL THEN
        CONCAT(
          TRIM(CAST(snssai_info.sNssai.sst AS STRING)),
          '-',
          COALESCE(NULLIF(UPPER(TRIM(CAST(snssai_info.sNssai.sd AS STRING))), ''), 'FFFFFF')
        )
      ELSE NULL
    END AS s_nssai_id
  FROM registered_upfs AS nrf
  LEFT JOIN UNNEST(nrf.upfInfo.sNssaiUpfInfoList) AS snssai_info
),
upf_instances AS (
  SELECT
    e.upf_nf_instance_id,
    e.valid_upf_n3_ipv4_bytes,
    s.s_nssai_id
  FROM upf_n3_endpoints AS e
  LEFT JOIN upf_slices AS s
    USING (upf_nf_instance_id)
),
pe_upf_routes_latest AS (
  SELECT
    TRIM(CAST(r.router_hostname AS STRING)) AS pe_hostname,
    TRIM(CAST(r.network_instance_name AS STRING)) AS pe_vrf,
    NULLIF(SPLIT(TRIM(r.route_prefix), '/')[SAFE_OFFSET(0)], '') AS clean_route_prefix,
    r.prefix_length,
    NULLIF(SPLIT(TRIM(r.next_hop_ip), '/')[SAFE_OFFSET(0)], '') AS clean_next_hop_ip,
    -- Normalize PE S-NSSAI: treat '' as NULL wildcard, uppercase hex SD,
    -- and append '-FFFFFF' when only SST is provided (e.g., '1' -> '1-FFFFFF').
    CASE
      WHEN NULLIF(UPPER(TRIM(CAST(r.s_nssai_id AS STRING))), '') IS NULL THEN NULL
      WHEN REGEXP_CONTAINS(UPPER(TRIM(CAST(r.s_nssai_id AS STRING))), r'^[0-9]+$')
        THEN CONCAT(UPPER(TRIM(CAST(r.s_nssai_id AS STRING))), '-FFFFFF')
      WHEN REGEXP_CONTAINS(UPPER(TRIM(CAST(r.s_nssai_id AS STRING))), r'^[0-9]+-$')
        THEN CONCAT(UPPER(TRIM(CAST(r.s_nssai_id AS STRING))), 'FFFFFF')
      ELSE UPPER(TRIM(CAST(r.s_nssai_id AS STRING)))
    END AS s_nssai_id,
    COALESCE(SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.is_withdrawn') AS BOOL), FALSE) AS is_withdrawn
  FROM `{project_id}.{dataset_id}.transport_bmp_l3vpn_routes` AS r
  WHERE UPPER(TRIM(r.role)) = 'PE'
  -- Deduplicate to latest BMP update per (prefix, peer/RD/path_id) FIRST
  -- (omitting next_hop_ip because BGP MP_UNREACH withdraws carry NULL next-hop)
  -- so a later withdraw supersedes an earlier announce on the same path without
  -- masking a live redundant path; on missing timestamps, prefer active (`ASC`).
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY
      UPPER(TRIM(CAST(r.router_hostname AS STRING))),
      UPPER(TRIM(CAST(r.network_instance_name AS STRING))),
      NULLIF(SPLIT(TRIM(r.route_prefix), '/')[SAFE_OFFSET(0)], ''),
      r.prefix_length,
      COALESCE(
        JSON_VALUE(TO_JSON_STRING(r), '$.peer_ip'),
        JSON_VALUE(TO_JSON_STRING(r), '$.peer_address'),
        JSON_VALUE(TO_JSON_STRING(r), '$.peer_id'),
        ''
      ),
      COALESCE(JSON_VALUE(TO_JSON_STRING(r), '$.route_distinguisher'), ''),
      COALESCE(JSON_VALUE(TO_JSON_STRING(r), '$.path_id'), '')
    ORDER BY
      COALESCE(
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.collected_at') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.event_timestamp') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.timestamp') AS TIMESTAMP),
        SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.updated_at') AS TIMESTAMP),
        TIMESTAMP '1970-01-01 00:00:00 UTC'
      ) DESC,
      COALESCE(SAFE_CAST(JSON_VALUE(TO_JSON_STRING(r), '$.is_withdrawn') AS BOOL), FALSE) ASC
  ) = 1
),
pe_upf_routes_raw AS (
  SELECT
    pe_hostname,
    pe_vrf,
    NET.SAFE_IP_FROM_STRING(clean_route_prefix) AS route_prefix_bytes,
    prefix_length,
    NET.SAFE_IP_FROM_STRING(clean_next_hop_ip) AS next_hop_ip_bytes,
    s_nssai_id
  FROM pe_upf_routes_latest
  WHERE NOT is_withdrawn
),
pe_upf_routes AS (
  SELECT
    pe_hostname,
    pe_vrf,
    CASE
      WHEN BYTE_LENGTH(route_prefix_bytes) = 4
        AND NET.IP_TRUNC(route_prefix_bytes, 8) NOT IN (
          NET.IP_FROM_STRING('0.0.0.0'),
          NET.IP_FROM_STRING('127.0.0.0')
        )
        AND NET.IP_TRUNC(route_prefix_bytes, 16) != NET.IP_FROM_STRING('169.254.0.0')
        THEN route_prefix_bytes
      ELSE NULL
    END AS valid_route_prefix_bytes,
    prefix_length,
    CASE
      WHEN BYTE_LENGTH(next_hop_ip_bytes) = 4
        AND NET.IP_TRUNC(next_hop_ip_bytes, 8) NOT IN (
          NET.IP_FROM_STRING('0.0.0.0'),
          NET.IP_FROM_STRING('127.0.0.0')
        )
        AND NET.IP_TRUNC(next_hop_ip_bytes, 16) != NET.IP_FROM_STRING('169.254.0.0')
        THEN next_hop_ip_bytes
      ELSE NULL
    END AS valid_next_hop_ip_bytes,
    s_nssai_id
  FROM pe_upf_routes_raw
),
pe_prefix_lengths AS (
  SELECT DISTINCT prefix_length
  FROM pe_upf_routes
  WHERE valid_route_prefix_bytes IS NOT NULL
    -- Require >= /16 to prevent coarse aggregate routes (e.g., /8) from
    -- falsely matching every UPF N3 endpoint.
    AND prefix_length BETWEEN 16 AND 32
),
upf_subnets AS (
  SELECT
    u.upf_nf_instance_id,
    u.s_nssai_id,
    p.prefix_length,
    NET.IP_TRUNC(u.valid_upf_n3_ipv4_bytes, p.prefix_length) AS subnet_ip
  FROM upf_instances AS u
  CROSS JOIN pe_prefix_lengths AS p
  WHERE u.valid_upf_n3_ipv4_bytes IS NOT NULL
),
pe_subnets AS (
  SELECT DISTINCT
    prefix_length,
    NET.IP_TRUNC(valid_route_prefix_bytes, prefix_length) AS subnet_ip,
    s_nssai_id
  FROM pe_upf_routes
  WHERE valid_route_prefix_bytes IS NOT NULL
    AND prefix_length BETWEEN 16 AND 32
),
stitched_upf_ids AS (
  -- Match 1: CIDR prefix containment against PE L3VPN RIB prefix (with normalized slice match)
  SELECT DISTINCT u.upf_nf_instance_id
  FROM upf_subnets AS u
  INNER JOIN pe_subnets AS p
    ON u.prefix_length = p.prefix_length
    AND u.subnet_ip = p.subnet_ip
    AND (
      p.s_nssai_id IS NULL
      OR (u.s_nssai_id IS NOT NULL AND u.s_nssai_id = p.s_nssai_id)
    )
  UNION ALL
  -- Match 2: Exact validated IPv4 next-hop equality fallback strictly for /32 host routes
  SELECT DISTINCT u.upf_nf_instance_id
  FROM upf_instances AS u
  INNER JOIN pe_upf_routes AS p
    ON u.valid_upf_n3_ipv4_bytes IS NOT NULL
    AND p.valid_next_hop_ip_bytes IS NOT NULL
    AND p.prefix_length = 32
    AND u.valid_upf_n3_ipv4_bytes = p.valid_next_hop_ip_bytes
    AND (
      p.s_nssai_id IS NULL
      OR (u.s_nssai_id IS NOT NULL AND u.s_nssai_id = p.s_nssai_id)
    )
),
bridge4_matches AS (
  SELECT
    d.upf_nf_instance_id,
    s.upf_nf_instance_id IS NOT NULL AS is_stitched_to_core_pe
  FROM distinct_upf_instances AS d
  LEFT JOIN (SELECT DISTINCT upf_nf_instance_id FROM stitched_upf_ids) AS s
    USING (upf_nf_instance_id)
)
SELECT
  'Bridge 4: Core PE Router <-> 5GC UPF (N3 upfInfo / TS 29.510 / S-NSSAI)' AS bridge_name,
  COUNT(*) AS total_upf_instances,
  COUNTIF(is_stitched_to_core_pe) AS stitched_upf_instances,
  ROUND(SAFE_DIVIDE(COUNTIF(is_stitched_to_core_pe) * 100.0, COUNT(*)), 2) AS match_pct,
  CASE
    WHEN COUNT(*) = 0 THEN 'RED (0 rows - Stale/Empty Feed)'
    WHEN SAFE_DIVIDE(COUNTIF(is_stitched_to_core_pe) * 100.0, COUNT(*)) >= 95.0
      THEN 'GREEN (>= 95.0%)'
    WHEN SAFE_DIVIDE(COUNTIF(is_stitched_to_core_pe) * 100.0, COUNT(*)) >= 50.0
      THEN 'YELLOW (50.0% to < 95.0%)'
    ELSE 'RED (< 50.0% - Blocker)'
  END AS readiness_grade
FROM bridge4_matches;
