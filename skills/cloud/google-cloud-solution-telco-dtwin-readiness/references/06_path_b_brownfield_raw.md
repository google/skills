# 06: Path B Playbook — Brownfield Raw Data Readiness Audit (`Posture B`)

## Table of Contents

- [1. Scope and Contiguous Scoring Rubric](#1-scope-and-contiguous-scoring-rubric): Lines 12-25
- [2. Cross-Domain Bridges 1-4 and Pillars 1-7 Audit Checklist](#2-cross-domain-bridges-1-4-and-pillars-1-7-audit-checklist): Lines 29-99
- [3. In-Situ Read-Only BigQuery SQL Remedies vs. True Upstream Gaps](#3-in-situ-read-only-bigquery-sql-remedies-vs-true-upstream-gaps): Lines 103-133
- [4. Deliverable and SQL Execution Sequence](#4-deliverable-and-sql-execution-sequence): Lines 137-144

---

## 1. Scope and Contiguous Scoring Rubric

Use this playbook when the customer is in **Posture B (Brownfield Raw)**: raw
vendor dumps or streams (3GPP CM/PM XML/JSON, gNMI JSON, BGP-LS, VES alarms, TMF
JSON) are already landing in **Cloud Storage (GCS)**, **Pub/Sub**, or **BigQuery
staging tables**, and the user needs to audit readiness and stitchability.

Compute `0.0%-100.0%` readiness scores using the **strictly contiguous scoring
rubric** (see Reference `04` §6.1–§6.2):

*   🔴 **RED (`< 50.0%`)**: Critical Blocker (`AN Level 1-2`)
*   🟡 **YELLOW (`50.0% to < 95.0%`)**: Partial Readiness / Single-Domain Pilot
    (`AN Level 3`)
*   🟢 **GREEN (`>= 95.0%`)**: Production Cross-Domain Twin Ready (`AN Level 4`)

---

## 2. Cross-Domain Bridges 1-4 and Pillars 1-7 Audit Checklist

Run only the read-only SQL modules (indexed in `SKILL.md` §3.3) matching the
customer's in-scope domains, grounded against domain specifications in
References `01`–`04` (`SKILL.md` §3.2):

*   **Discovery & Economics (`Module 0A` & `Module 0B`)**: Inspect table grain,
    logical GB, partitioning, and column metadata first; flag unpartitioned
    long/unpivoted PM tables and empty (0-row) collector feeds.
*   **Pillar 1 — `TMF639` Vocabulary (`Module 1`)**: `relationshipType` is an
    open string (not an enum). Discover actual edge strings and `@referredType`
    via `JSON_VALUE` (never raw `` `@referredType` `` column identifiers in
    BigQuery) before writing graph filters.
*   **Pillar 2 / Bridge 1 — `RAN <-> CSR` (`Module 2B`)**: Stitch RAN nodes to
    CSR subinterfaces via 3GPP TS 28.541 child `EP_NgU` / `EP_F1U`
    `localAddress` (`ipAddress`, `vlanId`) or Ericsson `IpInterface` / Nokia
    `IPNO`/`IVIF`, plus `openconfig-lldp` (`system-name`, `port-id`). Reject
    fabricated flat `GNBCUUPFunction.n3IpAddress` or direct `NRCELL`-to-CSR IP
    joins.
*   **Pillar 2 / Bridge 2 — `CSR <-> Core PE VRF` (`Module 2C`)**: Match
    OpenConfig `export-route-target` to `import-route-target` at
    `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/import-route-target`
    (reject shortened or fabricated VRF RT paths) and prescribe live **BGP-LS
    (`RFC 9552`)** and **BMP (`RFC 7854`)** over static routes.
*   **Pillar 2 / Bridge 3 — `IP/MPLS <-> Optical DWDM` (`Module 2D`)**: Require
    **IETF RFC 8345 `supporting-link`** (Ciena `MCP` / `ONF TAPI` trails) and
    **RFC 9552 BGP-LS `SRLG`** IDs so a single fiber cut does not masquerade as
    unrelated IP link failures.
*   **Pillar 2 / Bridge 4 — `Core PE <-> 5GC UPF / SMF / Slice` (`Module 2E`)**:
    Correlate Core PE VRF next-hop IPs to UPF `N3`/`N9` GTP-U endpoints
    (`TS 29.281`) extracted from **NRF (`TS 29.510`)
    `upfInfo.interfaceUpfInfoList[interfaceType=N3].ipv4EndpointAddresses`** and
    slices from **`upfInfo.sNssaiUpfInfoList`** (not SBI
    `NFProfile.ipv4Addresses`), SMF-to-UPF `N4` via **`F-SEID`** (`TS 29.244`),
    and end-to-end **`S-NSSAI`** (`TM Forum IG1280`).
*   **Pillar 3 — Active Alarm Clearance (`Module 3A`)**: Detect unbounded
    phantom active alarms (missing `state = 'cleared'` / `alarmClearedTime`)
    separately from 30-day clearance rate; flag 0-row/stale alarm collector
    tables as **🔴 RED blockers**; prescribe pairing `TMF642` / `O-RAN O1 VES`
    `notifyClearedAlarm` streams with hourly **3GPP TS 28.111 (Rel-18+)
    `AlarmList` IOC reads** (`getAlarmList` in `TS 28.532` <= Rel-17).
*   **Pillar 4 — `TMF638` & `TMF657` Service Overlay (`Module 3B`)**: Enforce
    unidirectional `CFS -> supportingService -> RFS (S-NSSAI) ->
    supportingResource -> Resource (TMF639)` with `TMF657` SLO thresholds.
*   **Pillar 5 — `5GC NRF <-> Kubernetes CaaS v2` (`Module 4`)**: Join NRF
    `NFProfile` (`nfInstanceId` and SBI `ipv4Addresses`) to `kube-state-metrics`
    v2 `kube_pod_info` (`pod`, `namespace`, `node`, `host_ip`, `pod_ip`, `uid`);
    explicitly reject legacy cAdvisor/kubelet labels (`pod_name`,
    `container_name`, removed in Kubernetes 1.16) or non-standard `node_name`
    aliases.
*   **Pillar 6 — FCC CPNI & GDPR Privacy Gate (`Module 5`)**: Under **FCC CPNI
    (47 U.S.C. § 222 & 47 CFR Part 64 Subpart U, § 64.2001 et seq.)** and
    **GDPR**, flag un-hashed `TS 32.298` CDR fields (`IMSI`, `SUPI`, `SUCI`,
    `GPSI`, `IMEI`/`PEI`, `MSISDN`, UE IP) or raw `TS 32.421` MDT GPS
    coordinates as a **🔴 RED (`< 50.0%`) blocker**; prescribe edge
    `HMAC-SHA256` with rotating HSM salts, 8-digit `IMEI`/`IMEISV` `TAC`
    truncation (strip last 7/8 digits), and Uber H3 (Res 8/9) `k >= 5` spatial
    binning.
*   **Pillar 7 — `SCD Type-2` & `G.8275.1` PTP Timing (`Module 3C`)**:
    *   Flag `SCD Type-1` in-place overwrites and short retention TTLs as **🔴
        RED blockers** for historical RCA; prescribe `SCD Type-2` (`valid_from`,
        `valid_to`) so historical alarms join to the topology active at
        `alarmRaisedTime`.
    *   Verify fresh (non-stale) **ITU-T G.8275.1 PTP** telemetry via
        `ieee1588-ptp-tt` (root `/ptp/instances/instance/`) or `ietf-ptp` (root
        `/ptp/instance-list[instance-number]/`) — or draft/vendor
        `openconfig-ptp` / O-RAN `o-ran-sync`:
        `default-ds/clock-quality/clock-class` (`6` locked T-GM, `7`/`135`
        in-spec holdover, `140`/`150`/`160`/`165`/`248` degraded/free-run),
        `parent-ds/grandmaster-clock-quality/clock-class`, and
        `time-properties-ds` (`time-traceable`, `frequency-traceable`).

---

## 3. In-Situ Read-Only BigQuery SQL Remedies vs. True Upstream Gaps

Always separate issues fixable immediately in read-only BigQuery SQL from true
missing upstream telemetry:

### 3.1 In-Situ Read-Only SQL Remedies (`Module 2A` — `SKILL.md` §3.3)

Resolve these three RAN normalization gaps directly via read-only `WITH` CTE /
`SELECT` queries (requiring only `roles/bigquery.dataViewer` +
`roles/bigquery.jobUser`, no `CREATE VIEW` or upstream EMS changes):

1.  **Bitwise `gNBId` Extraction vs. String Slicing Trap**:
    *   Decimal string slicing and fixed-digit regexes fail because `nCI` is a
        36-bit binary integer where parent `gNBId` occupies the top
        `gNBIdLength` bits (variable `22..32` bits, not a fixed decimal width).
    *   Grade sub-50% join rates caused by string slicing as **🔴 RED
        (`< 50.0%`)** and prescribe the bitwise right-shift formula:
        `nCI >> (36 - gNBIdLength)`.
2.  **Ericsson 4G `EUtranCellFDD` Composite PCI**:
    *   Compute `(3 * physicalLayerCellIdGroup) + physicalLayerSubCellId`.
3.  **Nested 5G Slice (`S-NSSAI`) Extraction**:
    *   Unnest `pLMNInfoList` per strict 3GPP TS 28.541 (`pLMNInfoList[].sNSSAI`
        for `sst` and `sd`), or add a second `UNNEST(plmn.sNSSAIList)` when
        auditing vendor flattened export variants.

### 3.2 True Upstream Gaps

For missing endpoint IOCs, YANG XPaths, BGP-LS/BMP/SRLG feeds, fresh `G.8275.1`
PTP states, `SCD Type-2` history, or alarm clearance streams, emit itemized
**Upstream Engineering Request Tickets** citing the exact SDO spec, Managed
Objects / YANG XPaths, and export cadence.

---

## 4. Deliverable and SQL Execution Sequence

1.  Start with `Module 0A` and `Module 0B` (Table/Partition & Column
    Introspection), then run only the in-scope read-only audit modules indexed
    in `SKILL.md` §3.3.
2.  Render the 7-Pillar scorecard, read-only in-situ SQL remedies, and itemized
    upstream engineering tickets using the Report Template indexed in `SKILL.md`
    §3.2.
