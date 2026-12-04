# 05: Path A Playbook — Greenfield Upstream Data Acquisition BoM (`Posture A`)

## Table of Contents

- [1. Scope and Execution Guardrails for Posture A](#1-scope-and-execution-guardrails-for-posture-a): Lines 12-29
- [2. Domain-by-Domain Upstream Acquisition Checklist](#2-domain-by-domain-upstream-acquisition-checklist): Lines 33-118
- [3. Day-1 BigQuery Storage Economics and Governance Contracts](#3-day-1-bigquery-storage-economics-and-governance-contracts): Lines 122-151
- [4. Deliverable and Next Steps](#4-deliverable-and-next-steps): Lines 155-165

---

## 1. Scope and Execution Guardrails for Posture A

Use this playbook when the customer is in **Posture A (Greenfield — Starting
from Scratch)**: no telco feeds are currently landing in Google Cloud, or the
user is designing the target ingestion architecture and needs the exact upstream
feeds, Managed Objects, YANG XPaths, and Open APIs to request from their network
engineering teams.

> **Critical Execution Guardrail**:
>
> *   Do **NOT** ask the user to run BigQuery SQL queries against non-existent
>     tables.
> *   Do **NOT** emit `CREATE PROPERTY GRAPH` DDL (Spanner Graph or BigQuery
>     Graph) or GraphFlow (`dgf`) GNN code.
> *   Generate a **Spec-Verified Upstream Data Acquisition Bill of Materials
>     (BoM)** using the checklist below and the deep-dive domain catalogs
>     (References `01`–`04` indexed in `SKILL.md` §3.2), formatted with the
>     Report Template (`SKILL.md` §3.2).

---

## 2. Domain-by-Domain Upstream Acquisition Checklist

Cross-check full Managed Object tables, counter catalogs, and YANG schemas in
References `01`–`04` (`SKILL.md` §3.2) for each in-scope domain:

### 2.1 Radio Access Network (Reference `02`)

*   **3GPP CM NRM (`TS 28.541` 5G / `TS 28.658` 4G)**: Daily Bulk CM XML
    (`bulkCmConfigDataFile` per `TS 32.615`) plus real-time
    `notifyMOIAttributeValueChanges` streams.
    *   Mandate child Endpoint IOCs **`EP_F1C`, `EP_F1U`, `EP_NgC`, `EP_NgU`**
        (`localAddress.ipAddress`, `localAddress.vlanId`) to anchor Bridge 1
        (`RAN <-> CSR`) and Bridge 4 (`Core PE <-> 5GC`). Never assume a flat
        `n3IpAddress` attribute exists on `GNBCUUPFunction`.
    *   **Ericsson ENM**: Include `IpInterface`, `TermPointToAmf`, and
        `TermPointToGNB` in `cmedit export`.
    *   **Nokia MantaRay NM (formerly NetAct)**: Export RAML 2.0 MOs (`MRBTS`,
        `NRBTS`, `NRCELL`, `NRDU`, `NRCUUP`) plus transport MOs (`IPNO`, `IVIF`,
        `IEIF`). Never join `NRCELL` directly to a CSR IP without transport
        endpoint objects.
    *   **Samsung CognitiV NOS / USM**: Export `3GPP TS 28.541` CM XML/JSON and
        `O-RAN O1 VES` JSON fault/measurement streams.
*   **O-RAN Open Fronthaul (`O-RU` to `O-DU`)**: Prescribe O-RAN WG4 M-Plane
    NETCONF/YANG state models (`o-ran-hardware`, `o-ran-uplane-conf` `eAxC`,
    `o-ran-sync`, `o-ran-transceiver`).
*   **3GPP `TS 28.552` 15-Min PM Counters**: Verify verbatim 5G counter names
    from References `02` §4.1 and `04` §2.1 (e.g., `UECNTX.ConnEstabAtt.Cause`,
    `QF.RelActNbr.5QI`, `RRU.PrbTotDl`, `DRB.AirIfDelayDl` in `0.1 ms` units,
    `RM.RegInitReq` / `SM.PduSessionCreationReq` using `Req` not `Att`,
    `GTP.InDataOctN3UPF` on N3, and `IP.N6IncLinkUsage.N6RP` on plain-IP N6).
    Reject fabricated or legacy LTE-ported counter names.
*   **Fault & Site Feeds**: Pair `O1 VES` / `TMF642` `notifyClearedAlarm`
    streams with hourly `3GPP TS 28.111` (Rel-18+) `AlarmList` IOC reads
    (`getAlarmList` in `TS 28.532` <= Rel-17); include `TMF674` Geographic Site
    coordinates (`latitude`, `longitude`, antenna `azimuth`, tilt).

### 2.2 Transport & Optical (Reference `03`)

*   **OpenConfig YANG (`gNMI`)**:
    *   `openconfig-interfaces`: `ifindex`, subinterfaces, and `802.1Q` VLANs.
    *   `openconfig-lldp`: `/lldp/interfaces/interface/neighbors/neighbor`
        (`system-name`, `port-id`).
    *   `openconfig-network-instance`: VRF route targets at
        `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/import-route-target`
        and `export-route-target` (reject shortened or fabricated RT paths).
    *   **Coherent Optical vs. Per-Lane Transceiver State**: Coherent optical
        metrics (`pre-fec-ber`, `post-fec-ber`, `chromatic-dispersion`, `osnr`,
        and aggregate `laser-bias-current`) live under
        `openconfig-terminal-device`
        (`/components/component/optical-channel/state` and OTN FEC under
        `/terminal-device/logical-channels/channel/otn/state`); per-lane
        physical optics (`laser-bias-current`, `input-power`, `output-power`)
        live under `openconfig-platform-transceiver`
        (`/components/component/transceiver/physical-channels/channel/state`).
*   **Control Plane, Flow, Active SLA & Timing**:
    *   Live **BGP-LS (`RFC 9552`)** and **BMP (`RFC 7854`)** topology/route
        feeds.
    *   **IPFIX (`RFC 7011`/`7012`)** flows joined via `ingressInterface` /
        `egressInterface` (`ifindex`) to `openconfig-interfaces`.
    *   Active SLA probes: **TWAMP (`RFC 5357`)**, **OWAMP (`RFC 4656`)**, and
        **ITU-T Y.1731 CFM (`ETH-DM` / `ETH-SLM`)**.
    *   **ITU-T G.8275.1 PTP** via **`ieee1588-ptp-tt`** (IEEE 1588e-2024,
        prefix `ptp-tt`, root `/ptp/instances/instance/`) or **`ietf-ptp`**
        (RFC 8575, root `/ptp/instance-list[instance-number]/`) — or
        draft/vendor `openconfig-ptp`: `default-ds/clock-quality/clock-class`,
        `parent-ds/grandmaster-clock-quality/clock-class`,
        `time-properties-ds` (`time-traceable`, `frequency-traceable`), and
        `current-ds/offset-from-master`.
    *   **IETF RFC 8345 `supporting-link`** and **Optical `SRLG`** mappings from
        Ciena `MCP` (`ONF TAPI` / OpenConfig).

### 2.3 5G Core, CaaS & OSS/BSS (Reference `04`)

*   **5GC SBA & Bridge 4 Keys**: `NRF` (`3GPP TS 29.510`) `NFProfile` JSON dumps
    extracting UPF `N3`/`N9` GTP-U (`TS 29.281`) user-plane endpoints from
    **`upfInfo.interfaceUpfInfoList[interfaceType=N3].ipv4EndpointAddresses`**
    and UPF slices from **`upfInfo.sNssaiUpfInfoList`** (distinct from top-level
    SBI `NFProfile.ipv4Addresses`); SMF-to-UPF `N4` session correlation via
    `F-SEID` (`TS 29.244`); and end-to-end `S-NSSAI` (`SST` + `SD`, `TM Forum
    IG1280`).
*   **Kubernetes `kube-state-metrics` v2**: Require canonical `kube_pod_info`
    labels (`pod`, `namespace`, `node`, `host_ip`, `pod_ip`, `uid`); reject
    legacy cAdvisor/kubelet labels (`pod_name`, `container_name`, removed in
    Kubernetes 1.16) or non-standard `node_name` aliases.
*   **TM Forum Open APIs**: `TMF639`, `TMF638`, `TMF642`, `TMF628 v5`, `TMF657`,
    `TMF621`, `TMF664`, `TMF674`, and `TMF921`.

---

## 3. Day-1 BigQuery Storage Economics and Governance Contracts

Enforce these three Day-1 architectural contracts in every Greenfield BoM:

1.  **Wide / Pivoted PM Table Shape Economics**:
    *   An unpivoted long key-value table (`measObjLdn | collection_time |
        counter_name | counter_value`) generates ~2 to 3 billion rows/day
        (~0.3–0.6 TB/day) for 100,000 cells (96 ROPs/day), causing severe
        BigQuery storage and slot cost spikes.
    *   A wide/pivoted table generates ~9.6 million rows/day (100k cells x 96
        ROPs).
    *   Mandate wide/pivoted schemas partitioned daily
        (`TIMESTAMP_TRUNC(collection_time, DAY)`) and clustered by
        `managed_element_id, cell_id` (or `measObjLdn`).

2.  **Pillar 6 Edge CPNI / GDPR Pseudonymisation**:
    *   Under **FCC CPNI (47 U.S.C. § 222 & 47 CFR Part 64 Subpart U, § 64.2001
        et seq.)** and **GDPR**, flag raw `3GPP TS 32.298` CDRs (`IMSI`, `SUPI`,
        `SUCI`, `GPSI`, `IMEI`/`PEI`, `MSISDN`, UE IP) and `3GPP TS 32.421` MDT
        GPS coordinates as a **🔴 RED blocker (`< 50.0%`)** when landed raw in
        shared analytics lakes without consent/access controls.
    *   Prescribe edge **`HMAC-SHA256` with rotating HSM salts** (24h rotation)
        for subscriber IDs, **8-digit `IMEI`/`IMEISV` TAC truncation** (strip
        last 7 digits for 15-digit IMEI; last 8 digits for 16-digit IMEISV), and
        **Uber H3 (Res 8/9) spatial hex binning with `k >= 5` anonymity**.

3.  **Pillar 7 `SCD Type-2` Bitemporal CM Staging**:
    *   Mandate `valid_from` and `valid_to` timestamps across CM and routing
        tables; flag `SCD Type-1` in-place overwrites as 🔴 RED blockers for
        historical RCA.

---

## 4. Deliverable and Next Steps

1.  Compile the **Domain Alignment Summary** (`TM Forum IG1488`, `IG1218` AN
    Level, in-scope vendors, and `Posture A: Greenfield`).
2.  Output the **Spec-Verified Upstream Data Acquisition BoM** organized by
    domain, citing exact `3GPP`, `O-RAN`, `OpenConfig`, `IETF`, `IEEE`, and
    `TM Forum` objects/XPaths.
3.  Include the **Day-1 BigQuery Table Shape, CPNI Privacy, and `SCD Type-2`
    Governance Contracts**.
4.  Format itemized engineering request tickets using the Report Template
    indexed in `SKILL.md` §3.2.
