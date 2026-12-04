# 07: Path C Playbook — Brownfield Curated Data Readiness Audit (`Posture C`)

## Table of Contents

- [1. Scope and Zero-Reingestion Principle](#1-scope-and-zero-reingestion-principle): Lines 11-26
- [2. Five Mandatory Curated Graph Readiness Checks](#2-five-mandatory-curated-graph-readiness-checks): Lines 30-96
- [3. Contiguous Scoring and Targeted Remediation](#3-contiguous-scoring-and-targeted-remediation): Lines 100-119

---

## 1. Scope and Zero-Reingestion Principle

Use this playbook when the customer is in **Posture C (Brownfield Curated)**:
existing data engineering pipelines (`Dataflow` / `dbt` / `Dataform`) already
populate transformed node/link base tables or views in **BigQuery** or
**Spanner**, and the user wants to verify whether their curated schema satisfies
cross-domain digital twin requirements without re-ingesting raw feeds from
scratch.

> **Zero-Reingestion Principle**:
>
> *   Respect existing curated pipelines whenever they satisfy the **Unified
>     7-Pillar Rubric** (Reference `04` §6.2, indexed in `SKILL.md` §3.2).
> *   Begin with `Module 0A` and `Module 0B` (`SKILL.md` §3.3) to map existing
>     curated table/column names to SDO entities, then run only the relevant
>     read-only SQL audit modules below.

---

## 2. Five Mandatory Curated Graph Readiness Checks

Cross-check full SDO schemas in References `01`–`04` (`SKILL.md` §3.2) and run
only the matching read-only SQL modules (`SKILL.md` §3.3):

### Check 1 (Pillar 1 — `TMF639` Vocabulary Discovery Query)

*   **Module**: `Module 1`
*   Because `TMF639` `resourceRelationship[].relationshipType` is an open string
    (not a fixed enum), run the read-only vocabulary discovery query (extracting
    `@referredType` safely via `JSON_VALUE`) before writing graph edge filters
    or assuming values like `contains` or `reliesOn`.

### Check 2 (Pillar 4 — `TMF638` Unidirectional Service Hierarchy & `TMF657` SLOs)

*   **Module**: `Module 3B`
*   Enforce strict unidirectional traversal: **`CFS -> supportingService -> RFS
    (S-NSSAI / VRF) -> supportingResource -> Resource (TMF639)`** (`TMF638` does
    NOT define a reverse `supportedBy` array).
*   Verify quantitative **`TMF657`** SLO thresholds (`latency`, `jitter`,
    `packetLoss`) bound to `TMF638` services.

### Check 3 (Pillar 2 — Cross-Domain Bridges 1–4 Stitchability)

Run only the bridge audit modules for in-scope domains and verify join rates
`>= 95.0%` (**🟢 GREEN**):

*   **Bridge 1 (`RAN <-> CSR`, `Module 2B`)**: Verify `EP_NgU.localAddress` /
    `EP_F1U.localAddress` (or `IpInterface` / `IPNO`/`IVIF`) and
    `openconfig-lldp`; reject flat `GNBCUUPFunction.n3IpAddress` or direct
    `NRCELL`-to-CSR IP joins.
*   **Bridge 2 (`CSR <-> Core PE VRF`, `Module 2C`)**: Verify OpenConfig
    `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/import-route-target`
    and `export-route-target` (reject shortened/fabricated VRF RT paths).
*   **Bridge 3 (`IP/MPLS <-> Optical DWDM`, `Module 2D`)**: Verify `IETF RFC
    8345 supporting-link` and `RFC 9552` BGP-LS `SRLG` underlay mappings.
*   **Bridge 4 (`Core PE <-> 5GC UPF / SMF / Slice`, `Module 2E`)**: Verify UPF
    `N3`/`N9` GTP-U (`TS 29.281`) endpoints from `NRF` (`TS 29.510`)
    `upfInfo.interfaceUpfInfoList[interfaceType=N3].ipv4EndpointAddresses` and
    `upfInfo.sNssaiUpfInfoList`, `SMF N4` `F-SEID` (`TS 29.244`), and `S-NSSAI`.

### Check 4 (Pillar 7 & Pillar 3 — `SCD Type-2` History, PTP & Alarm Clearance)

*   **Modules**: `Module 3C` and `Module 3A`
*   Flag `SCD Type-1` in-place overwrites and short snapshot TTLs as **🔴 RED
    blockers**; require `SCD Type-2` (`valid_from`, `valid_to`).
*   Verify fresh (non-stale) `ITU-T G.8275.1` PTP telemetry (`ieee1588-ptp-tt`
    root `/ptp/instances/instance/` or `ietf-ptp` root
    `/ptp/instance-list[instance-number]/`:
    `default-ds/clock-quality/clock-class`, `time-properties-ds`
    `time-traceable`/`frequency-traceable`).
*   Verify paired `TMF642` / `O1 VES` `notifyClearedAlarm` updates plus hourly
    `3GPP TS 28.111` (Rel-18+) `AlarmList` IOC reads (`getAlarmList` in
    `TS 28.532` <= Rel-17) and non-zero collector ingestion.

### Check 5 (Pillar 5 & Pillar 6 — CaaS v2 & CPNI Privacy Gate)

*   **Modules**: `Module 4` and `Module 5`
*   Verify `NRF` `nfInstanceId` and SBI `ipv4Addresses` join to
    `kube-state-metrics` v2 `kube_pod_info` (`pod`, `namespace`, `node`,
    `host_ip`, `pod_ip`, `uid`), rejecting legacy cAdvisor/kubelet labels
    (`pod_name`, `container_name`, removed in Kubernetes 1.16) or non-standard
    `node_name` aliases.
*   Enforce Pillar 6 CPNI rules (`47 U.S.C. § 222` &
    `47 CFR Part 64 Subpart U`): edge `HMAC-SHA256` with rotating HSM salts,
    8-digit `IMEI`/`IMEISV` `TAC` truncation (strip last 7/8 digits), and Uber
    H3 (Res 8/9) `k >= 5` spatial binning.

---

## 3. Contiguous Scoring and Targeted Remediation

Grade every audited pillar and bridge on the **strictly contiguous scale**
(Reference `04` §6.1):

*   🔴 **RED (`< 50.0%`)**: Critical Blocker (`AN Level 1-2`)
*   🟡 **YELLOW (`50.0% to < 95.0%`)**: Partial Readiness / Single-Domain Pilot
    (`AN Level 3`)
*   🟢 **GREEN (`>= 95.0%`)**: Production Cross-Domain Twin Ready (`AN Level 4`)

For any `RED` or `YELLOW` check:

1.  First check whether a **read-only in-situ SQL query** (`Module 2A` for
    bitwise `nCI >> (36 - gNBIdLength)`, Ericsson 4G PCI, or
    `UNNEST(pLMNInfoList)` exposing `sNSSAI` / vendor `sNSSAIList`) remediates
    the gap inside the curated layer without modifying upstream pipelines.
2.  For true missing fields/feeds (e.g., missing `EP_NgU`, `SCD Type-2`, `SRLG`,
    `G.8275.1` PTP, or `HMAC-SHA256` edge masking), emit itemized **Upstream
    Engineering Request Tickets** formatted with the Report Template indexed in
    `SKILL.md` §3.2.
