-- ============================================================================
-- google-cloud-solution-telco-dtwin-readiness: Module 2A (Pillar 2)
-- In-Situ Read-Only SQL Remedy: RAN Normalization Query (CTE / SELECT)
-- ============================================================================
-- Purpose:
--   Strictly read-only BigQuery SQL query (requires only roles/bigquery.dataViewer
--   and roles/bigquery.jobUser; zero DDL / CREATE VIEW permissions required).
--   Fixes 3 common Brownfield RAN gaps in-situ without requesting upstream
--   EMS changes:
--     1. Bitwise extracts parent `gNBId` from 36-bit `nCI`
--        (`nCI >> (36 - gNBIdLength)`), guarded to valid 3GPP TS 38.413
--        bounds (`gNBIdLength BETWEEN 22 AND 32`, `nCI` within 36 bits).
--        Never guesses a default `gNBIdLength` when NULL (emits
--        `gnb_len_missing` instead).
--     2. Computes Ericsson 4G LTE composite PCI
--        (`3 * physicalLayerCellIdGroup + physicalLayerSubCellId`).
--     3. Unnests `pLMNInfoList` per strict 3GPP TS 28.541 (`PLMNInfo` =
--        `{plmnId, sNSSAI}`) to expose `plmnId` (for MOCN shared cells) and
--        normalized 5G slice IDs (`sst-SD` with uppercase hex SD, `'FFFFFF'`
--        default when SD is omitted/empty).
--        Note: For vendor JSON/XML exports that flatten slices into
--        `pLMNInfoList[].sNSSAIList`, add `LEFT JOIN UNNEST(plmn.sNSSAIList) AS snssai`
--        and reference `snssai.sst` / `snssai.sd`.
--
-- SCD Type-2 Filter:
--   Filters to active rows (`valid_to` NULL or future, `valid_from` NULL or
--   past/current) via JSON extraction so tables with TIMESTAMP, DATE,
--   DATETIME, or omitted SCD2 columns all execute cleanly.
--
-- Output Grain:
--   One row per (cell, pLMNInfoList entry) -- i.e., one row per supported
--   PLMN/slice pair, NOT one row per cell. Deduplicate by `cell_dn` or `nCGI`
--   when computing cell-level counts or joining to 1-row-per-cell PM tables.
--
-- Scan Cost Note:
--   `TO_JSON_STRING(cell)` disables BigQuery column pruning; on multi-TB
--   tables, replace JSON probes with direct column references once Module 0B
--   confirms your exact schema.
-- ============================================================================

-- Replace `{project_id}.{dataset_id}` with the customer's BigQuery dataset.
WITH normalized_ran_cells AS (
  SELECT
    cell.distinguished_name AS cell_dn,
    cell.nCGI,
    cell.nCI,
    COALESCE(
      cell.gNBId,
      -- Guard bitwise right-shift to valid 3GPP TS 38.413 bounds (22..32 bits)
      -- and 36-bit nCI range; never assume a default gNBIdLength when NULL.
      IF(
        cell.gNBIdLength BETWEEN 22 AND 32
        AND cell.nCI BETWEEN 0 AND (1 << 36) - 1,
        cell.nCI >> (36 - cell.gNBIdLength),
        NULL
      )
    ) AS resolved_gnb_id,
    (cell.gNBId IS NULL AND cell.gNBIdLength IS NULL) AS gnb_len_missing,
    COALESCE(
      cell.nRPCI,
      -- Ericsson ENM 4G EUtranCellFDD split PCI formula:
      (3 * cell.physicalLayerCellIdGroup) + cell.physicalLayerSubCellId
    ) AS resolved_pci,
    plmn.plmnId AS plmn_id,
    CASE
      WHEN plmn.sNSSAI.sst IS NOT NULL THEN
        CONCAT(
          TRIM(CAST(plmn.sNSSAI.sst AS STRING)),
          '-',
          COALESCE(NULLIF(UPPER(TRIM(CAST(plmn.sNSSAI.sd AS STRING))), ''), 'FFFFFF')
        )
      ELSE NULL
    END AS s_nssai_id,
    cell.administrativeState, -- ITU-T X.731 ('locked', 'unlocked', 'shuttingDown')
    cell.operationalState     -- ITU-T X.731 ('enabled', 'disabled')
  FROM `{project_id}.{dataset_id}.ran_cm_cells` AS cell
  LEFT JOIN UNNEST(cell.pLMNInfoList) AS plmn
  WHERE (
    SAFE_CAST(JSON_VALUE(TO_JSON_STRING(cell), '$.valid_to') AS TIMESTAMP) IS NULL
    OR SAFE_CAST(JSON_VALUE(TO_JSON_STRING(cell), '$.valid_to') AS TIMESTAMP) > CURRENT_TIMESTAMP()
  )
  AND (
    SAFE_CAST(JSON_VALUE(TO_JSON_STRING(cell), '$.valid_from') AS TIMESTAMP) IS NULL
    OR SAFE_CAST(JSON_VALUE(TO_JSON_STRING(cell), '$.valid_from') AS TIMESTAMP) <= CURRENT_TIMESTAMP()
  )
)
SELECT
  cell_dn,
  nCGI,
  nCI,
  resolved_gnb_id,
  gnb_len_missing,
  resolved_pci,
  plmn_id,
  s_nssai_id,
  administrativeState,
  operationalState
FROM normalized_ran_cells;
