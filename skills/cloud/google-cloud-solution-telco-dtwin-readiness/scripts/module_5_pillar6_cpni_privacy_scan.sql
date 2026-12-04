-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 5 (Pillar 6)
-- FCC CPNI (47 U.S.C. s 222 & 47 CFR Part 64 Subpart U) Privacy Governance Scan
-- ============================================================================
-- Purpose:
--   Scans column/field-path metadata and data types in CDR / xDR / MDT tables
--   to detect potentially un-hashed subscriber identifiers (IMSI, SUPI, SUCI,
--   GPSI, MSISDN, MDN, ICCID, TMSI, GUTI, subscriberIdentifier, RADIUS
--   calling_station_id, phone_number, CDR party numbers), full 15/16-digit
--   IMEI/IMEISV/PEI (excluding already-remediated 8-digit `imei_tac`),
--   subscriber UE/PDP/PDN/PDU/framed IP addresses, cell-level subscriber
--   location (`ULI`, `ECGI`, `NCGI`), raw UE GPS coordinates, or BigQuery
--   `GEOGRAPHY` columns (including `ARRAY<GEOGRAPHY>`). Any un-remediated raw
--   CPNI column landed in a general analytics lake without statutory basis,
--   consent, and strict access controls is a RED (< 50.0%) blocker.
--
-- Two-Tier Matching & False-Positive Safeguard:
--   * Tier (a): Substring match on `LOWER(field_path)` for unambiguous stems
--     (`imsi`, `msisdn`, `imeisv`, `iccid`, `subscriber_?id`, `latitude`,
--     `longitude`, `framed_?ip`, `pdu_?...address`, `user_?location`,
--     `calling_?station_?id`, `phone_?number`) so plural/numbered/camelCase
--     names (`imsis`, `imsi1`, `pDUAddress`, `framedIPv6Prefix`,
--     `pDUIPv6AddresswithPrefix`, `callingStationId`, `phoneNumber`,
--     `uelatitude`) are never missed.
--   * Tier (b): camelCase-tokenized word-bounded match on `norm_path_no_tac`
--     (with only the remediated `imei_tac` token stripped so sibling CPNI
--     fields like `imei_tac_info.imsi` are never suppressed) for short tokens
--     (`imei`, `pei`, `supi`, `suci`, `gpsi`, `mdn`, `tmsi`, `guti`, `uli`,
--     `ecgi`, `ncgi`, `ue_ip*`, `pdp/pdn_address`, CDR party numbers, and
--     terminal/geo-qualified `lat`/`lon`/`lng`/`long`), so common PM fields
--     (`measTimeInterval`, `eventTimeInMs`, `uptimeInSeconds`, `runtimeId`,
--     `timeIndex`, `gpsInfo`, `unique_ip`, `blueIpRange`, `is_long_call`,
--     `long_term`, `lat_ms`, `lat_p99`) and `imei_tac` do NOT false-positive.
--
-- Scope Limitation (Schema-Name/Type Scan & Infrastructure Coordinates):
--   Returning 0 rows means "no name/type-level CPNI hits detected" -- it does
--   NOT prove absence of CPNI inside opaque STRING/JSON payload blobs or
--   verify whether a column named `imsi_hash` uses rotating HSM HMAC-SHA256
--   vs. unsalted SHA-256. Also note that `latitude`/`longitude`/`GEOGRAPHY`
--   matches in TMF674 cell-site/tower inventory tables are static physical
--   infrastructure coordinates (non-CPNI) and should be distinguished from
--   subscriber MDT/UE location tables. Pair this metadata scan with
--   value-format sampling and Cloud DLP / Sensitive Data Protection inspection
--   for full CPNI assurance.
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH normalized_fields AS (
  SELECT
    table_name,
    field_path,
    data_type,
    LOWER(field_path) AS lower_path,
    -- Tokenize camelCase / PascalCase / IPv4|IPv6 acronyms into snake_case
    -- before applying word-bounded short-token matching.
    LOWER(
      REGEXP_REPLACE(
        REGEXP_REPLACE(
          REGEXP_REPLACE(
            field_path,
            r'([A-Za-z0-9])(IPv[46])',
            r'\1_\2'
          ),
          r'([A-Z]+)([A-Z][a-z]{2,})',
          r'\1_\2'
        ),
        r'([a-z0-9])([A-Z])',
        r'\1_\2'
      )
    ) AS norm_path
  FROM `{project_id}.{dataset_id}.INFORMATION_SCHEMA.COLUMN_FIELD_PATHS`
  WHERE field_path NOT IN ('_PARTITIONTIME', '_PARTITIONDATE', '_FILE_NAME')
),
scoped_fields AS (
  SELECT
    table_name,
    field_path,
    data_type,
    lower_path,
    -- Strip only the remediated `imei_tac` token before Tier (b) matching so
    -- sibling CPNI fields in the same path (e.g., `imei_tac_info.imsi`) still fire.
    REGEXP_REPLACE(norm_path, r'(^|[_.])imei_?tac([_.]|$)', r'\1\2') AS norm_path_no_tac
  FROM normalized_fields
)
SELECT
  table_name,
  field_path,
  data_type,
  'WARNING: Potential Raw CPNI / PII Field Detected - Verify Edge HMAC-SHA256 (Rotating Salt) / 8-Digit IMEI TAC / Uber H3 k>=5 Binning (Exclude Static TMF674 Tower Coords)' AS governance_alert
FROM scoped_fields
WHERE REGEXP_CONTAINS(UPPER(data_type), r'GEOGRAPHY')
  -- Tier (a): Substring match on LOWER(field_path) for unambiguous CPNI stems
  OR REGEXP_CONTAINS(
    lower_path,
    r'(imsi|msisdn|imeisv|iccid|subscriber_?id|latitude|longitude|framed_?ip|pdu_?(ipv?[46]?_?|session_?)?address|user_?location|calling_?station_?id|phone_?number)'
  )
  -- Tier (b): Bounded-token match on snake_case norm_path_no_tac for short CPNI tokens
  OR REGEXP_CONTAINS(
    norm_path_no_tac,
    r'(^|[_.])(i_?mei|pei|s_?upi|suci|gpsi|mdn|tmsi|guti|uli|ecgi|ncgi|ue[._]?ip(addr|v?[46]?)|ue_?address|p_?du[._]?ipv?[46]?_?address|served_?pdp_?address|served_?pdn_?address|pdp_?address|pdn_?address|pdppdn_?address|calling_?party|called_?party|calling_?number|called_?number|a_?number|b_?number|lat_?long|geo_?lat|geo_?long|lat_?deg|lon_?deg|lng_?deg)(s|[0-9]+)?([_.]|$)'
  )
  -- Terminal coordinate tokens (`lat`, `lon`, `lng`, `long`) anchored to end of path
  -- so PM/telemetry prefixes (`is_long_call`, `long_term`, `lat_ms`, `lat_p99`) do not false-positive.
  OR REGEXP_CONTAINS(
    norm_path_no_tac,
    r'(^|[_.])(lat|lon|lng|long)(s|[0-9]+)?$'
  )
ORDER BY table_name, field_path;
