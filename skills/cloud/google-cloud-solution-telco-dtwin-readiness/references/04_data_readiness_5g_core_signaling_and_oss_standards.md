# 04: 5G Core (5GC), Signaling, CaaS, OSS/BSS Standards (3GPP SBI, NWDAF, TM Forum SID/Open APIs) and Unified 7-Pillar Data Readiness Audit Rubric

## Table of Contents

- [1. Executive Summary and Architectural Scope](#1-executive-summary-and-architectural-scope): Lines 14-39
- [2. 5G Core (5GC) Cloud-Native Network Functions and Verbatim 3GPP Standards](#2-5g-core-5gc-cloud-native-network-functions-and-verbatim-3gpp-standards): Lines 43-59
- [3. Telco Cloud (CaaS) Infrastructure Telemetry (`kube-state-metrics v2`, `TMF664`)](#3-telco-cloud-caas-infrastructure-telemetry-kube-state-metrics-v2-tmf664): Lines 63-106
- [4. Subscriber Signaling, Call Traces (`MDT`), and Charging Records (`CDRs`, `xDRs`)](#4-subscriber-signaling-call-traces-mdt-and-charging-records-cdrs-xdrs): Lines 110-189
- [5. Enterprise OSS and BSS TM Forum Standards (`SID GB922`, `IG1280`, `ITU-T X.731`, Open APIs)](#5-enterprise-oss-and-bss-tm-forum-standards-sid-gb922-ig1280-itu-t-x731-open-apis): Lines 193-236
- [6. Unified 7-Pillar Telco Data Readiness Audit Rubric and Agent Workflow](#6-unified-7-pillar-telco-data-readiness-audit-rubric-and-agent-workflow): Lines 240-286

---

## 1. Executive Summary and Architectural Scope

At the top of the telco network pyramid sit the **5G Core (5GC) Cloud-Native
Network Functions (CNFs)**, **Subscriber Signaling & Call Traces (`CDRs` /
`xDRs` / `MDT`)**, **Telco Cloud / Kubernetes Infrastructure (`CaaS`)**, and
**Enterprise OSS/BSS Systems (`TM Forum Open APIs & SID`)**.

While RAN and Transport layers describe physical equipment and packet
forwarding, this layer defines **Services, Subscribers, Network Slices
(`S-NSSAI`), Service Level Agreements (`SLAs`), and Regulatory Privacy
Compliance (`CPNI`)**.

This document codifies:

1.  **5G Core (5GC) Cloud-Native Network Functions & Verbatim 3GPP Standards
    (`NRF TS 29.510`, `NWDAF TS 29.520`, `TS 28.552`)**.
2.  **Telco Cloud / Kubernetes CaaS Infrastructure Telemetry
    (`kube-state-metrics v2` & `TMF664` mapping CNFs to Bare-Metal Hosts & ToR
    Switches)**.
3.  **Subscriber Signaling, Call Traces (`MDT TS 32.421/422`) & Charging Records
    (`CDRs TS 32.298`) + CPNI Privacy Rules**.
4.  **Enterprise OSS/BSS & TM Forum Standards (`SID GB922`, `IG1280`, `ITU-T
    X.731` & Open APIs `TMF639`, `TMF638`, `TMF642`, `TMF628 v5`, `TMF621`,
    `TMF657`, `TMF664`, `TMF674`, `TMF921`)**.
5.  **The Unified 7-Pillar Telco Data Readiness Audit Matrix (mapped to TM Forum
    AN Levels 3 -> 4) & Automated Agent Workflow**.

---

## 2. 5G Core (5GC) Cloud-Native Network Functions and Verbatim 3GPP Standards

Modern 5G Standalone (SA) Core networks use a **Service-Based Architecture
(`SBA` — 3GPP TS 23.501)** where Network Functions communicate via HTTP/2
RESTful APIs (**Service-Based Interfaces — `SBI`, 3GPP TS 29.500**) serialized
in JSON/OpenAPI.

### 2.1 Core Network Functions, Service Discovery (`NRF`) & Verbatim TS 28.552 Metrics

| 5G Core NF | Full Name & Architectural Role | Primary 3GPP Interfaces & Specs | Verbatim 3GPP TS 28.552 Measurements & Readiness Schemas | Spec Clause |
| :--- | :--- | :--- | :--- | :--- |
| **NRF** *(Crucial Inventory Anchor)* | **Network Repository Function (`3GPP TS 29.510`)**: Authoritative service discovery registry holding active `NFProfile` JSON records for every CNF instance in the 5G Core. | `Nnrf_NFManagement`, `Nnrf_NFDiscovery` (`TS 29.510`). | • **`NFProfile` Inventory JSON**: `nfInstanceId` (UUID), `nfType` (`AMF`, `SMF`, `UPF`), `nfStatus` (`REGISTERED`, `SUSPENDED`), top-level SBI `ipv4Addresses` / `ipv6Addresses` / `fqdn` (**links 5GC CNFs to Kubernetes pods in Pillar 5**), `sNssais`, `taiList`.<br>• **UPF N3/N9 User-Plane Endpoint Gotcha (Bridge 4)**: For `UPF` profiles, user-plane `N3`/`N9` IPs live inside **`upfInfo.interfaceUpfInfoList[interfaceType=N3].ipv4EndpointAddresses`** (and UPF-supported slices in **`upfInfo.sNssaiUpfInfoList`**), NOT top-level `NFProfile.ipv4Addresses` (which carries the SBI/control-plane endpoint). | 3GPP TS 29.510 §6.1.6 |
| **AMF** | **Access and Mobility Management Function**: Terminates RAN control plane (`N2` / NGAP) and UE signaling (`N1` / NAS). Handles registration, reachability, and mobility. | `N1` (UE), `N2` (gNodeB), `N11` (SMF), `Namf` (`TS 29.518`). | • **Initial Registration (`RM` Family)**: **`RM.RegInitReq`**, **`RM.RegInitSucc`**, **`RM.RegInitFail`** *(Note: Family is `RM` and uses `Req` not `Att`!)* sub-countered by `S-NSSAI` and 5GMM cause code (`#11 PLMN not allowed`, `#22 Congestion`).<br>• **Registered Subscribers**: **`RM.RegisteredSubNbrMean`** & **`RM.RegisteredSubNbrMax`** per `TAI` and `S-NSSAI`. | 3GPP TS 28.552 §5.2.1 |
| **SMF** | **Session Management Function**: Manages PDU session establishment, IP allocation, and UPF control via `N4` (`PFCP`). | `N4` (UPF per `TS 29.244`), `N7` (PCF), `N11` (AMF), `Nsmf` (`TS 29.502`). | • **PDU Session Establishment (`SM` Family)**: **`SM.PduSessionCreationReq`**, **`SM.PduSessionCreationSucc`**, **`SM.PduSessionCreationFail`** *(uses `Req` not `Att`!)* per `DNN` (Data Network Name) and `S-NSSAI`.<br>• **N4 Session Correlation Key**: **`F-SEID`** (*Fully Qualified SEID* = IPv4/IPv6 address + 64-bit `SEID` per TS 29.244) linking SMF session state to exact UPF forwarding rules. | 3GPP TS 28.552 §5.3.1 & TS 29.244 |
| **UPF** | **User Plane Function**: High-throughput packet forwarding engine anchoring GTP-U tunnels from RAN (`N3`), intermediate UPFs (`N9`), and external Data Networks (`N6`). | `N3` (RAN CU-UP per `TS 29.281`), `N4` (SMF), `N6` (DN), `N9` (UPF-to-UPF). | • **N3 GTP-U User Plane Traffic (`GTP` Family)**: **`GTP.InDataPktN3UPF`**, **`GTP.OutDataPktN3UPF`**, **`GTP.InDataOctN3UPF`**, **`GTP.OutDataOctN3UPF`** *(verbatim TS 28.552 §5.4.1 names; always include the `DataOct`/`DataPkt` + `UPF` suffix)*.<br>• **N6 Plain-IP Interface Usage (`IP` Family — Non-GTP)**: **`IP.N6IncLinkUsage.N6RP`** and **`IP.N6OutLinkUsage.N6RP`** *(verbatim TS 28.552 §5.4.2 IP-layer counters; N6 carries decapsulated plain IP to external Data Networks rather than GTP-U, so reject any GTP-prefixed N6 counter names)* plus per-`5QI` QoS flow packet drops. | 3GPP TS 28.552 §5.4.1–5.4.2 |
| **PCF & NEF** | **Policy Control Function (`TS 29.507`)** & **Network Exposure Function (`TS 29.522`)**: Enforces dynamic QoS/slice policies and exposes network capabilities/events externally. | `N7` (SMF), `N15` (AMF), `Nnef` (`TS 29.522`). | Policy association request/failure counters, dynamic QoS modification triggers, and external AF (Application Function) SLA exposure events. | 3GPP TS 28.552 §5.5 |
| **NWDAF** | **Network Data Analytics Function (`3GPP TS 29.520` & `TS 23.288`)**: Standardized 5GC AI/analytics engine collecting telemetry from all NFs and OAM. | `Nnwdaf_EventsSubscription`, `Nnwdaf_AnalyticsInfo` (`TS 29.520`). | • **`SliceLoadLevelInformation`**: Real-time & predicted load per `S-NSSAI`.<br>• **`NFLoadInformation`**: CPU/Memory/Session load per `nfInstanceId`.<br>• **`NetworkPerformance` & `UserDataCongestion`**: Area congestion scores by `TAI` / `Cell ID`. | 3GPP TS 23.288 & TS 29.520 |

---

## 3. Telco Cloud (CaaS) Infrastructure Telemetry (`kube-state-metrics v2`, `TMF664`)

5G Core NFs (and Cloud RAN vDUs/vCUs) run as **Cloud-Native Network Functions
(CNFs)**—containerized Pods on **Kubernetes** platforms (**Google Distributed
Cloud / GDC**, **RedHat OpenShift**, **WindRiver Studio**).

When a bare-metal server SmartNIC error, DPDK hugepage exhaustion, or
Top-of-Rack (ToR) switch port drop degrades a UPF or AMF pod, **Data Readiness
requires bridging the 3GPP CNF layer to Kubernetes and the physical DC fabric:**

```text
3GPP NRF Registry (nfInstanceId: 11111111-2222-3333-4444-555555555555, nfType: UPF)
  └──> Kubernetes Pod (kube_pod_info v2: pod="my-upf-pod-01", namespace="my-5gc-namespace", pod_ip="192.0.2.10")
         └──> Bare-Metal Worker Node (kube_pod_info v2: node="my-worker-node-01", host_ip="198.51.100.10")
                ├──> DPDK / SR-IOV Physical Function (PCI: 0000:3b:00.0, Interface: ens2f0)
                └──> Top-of-Rack (ToR) Switch Port (openconfig-lldp: switch="my-tor-switch-01", port="Ethernet1/12")
```

### Mandatory Telco Cloud (CaaS) Telemetry & APIs:

1.  **Kubernetes State Metrics (`kube-state-metrics` v2.x Schema)**:

    *   *Important Schema Rule*: Always use the canonical `kube_pod_info`
        labels—**`pod`**, **`namespace`**, **`node`**, **`host_ip`**,
        **`pod_ip`**, and **`uid`**—and reject legacy **cAdvisor / kubelet**
        label names (`pod_name`, `container_name`, removed in Kubernetes 1.16)
        or non-standard `node_name` aliases.
    *   Joining `NFProfile.ipv4Addresses` (SBI pod IP) to `kube_pod_info.pod_ip`
        (or annotation labels) links `nfInstanceId` to the exact bare-metal
        server `node`.

2.  **Container & Host Node Exporter (`cAdvisor` / `node_exporter` /
    `dpdk_telemetry`)**:

    *   CPU CFS throttling (`container_cpu_cfs_throttled_seconds_total`), memory
        RSS, NUMA hugepage allocation, and DPDK / SR-IOV Virtual Function (`VF`)
        rx/tx ring descriptor drop counters (`rx_missed_errors`, `rx_no_mbuf`).

3.  **OSS Cloud Resource Function Management (`TM Forum TMF664`)**:

    *   On the OSS side, CNF lifecycle, scaling, and virtual-to-physical
        resource bindings conform to **TMF664 Resource Function Activation and
        Configuration API**, which models CNFs as composite `ResourceFunction`
        entities backed by `TMF639` compute/network resources.

---

## 4. Subscriber Signaling, Call Traces (`MDT`), and Charging Records (`CDRs`, `xDRs`)

To correlate network infrastructure faults with actual subscriber Quality of
Experience (QoE), enterprise SLAs, and revenue impact, Tier-1 CSPs ingest
session-level records.

### 4.1 Charging Data Records (`CDRs` — `3GPP TS 32.298` / `TS 32.291`) & Signaling Probes (`xDRs`)

*   **5G `CHFRecord` (`3GPP TS 32.298` ASN.1 CDRs & `3GPP TS 32.291` SBI JSON)**:

    *   Generated by the 5G Charging Function (`CHF`) per PDU session or voice
        call. Distinguish ASN.1 CDR file exports (`TS 32.298`) from SBI HTTP/2
        JSON payloads (`TS 32.291`):
    *   **5G `TS 32.298` ASN.1 (`CHFRecord` / `ChargingRecord`)**: `recordType`
        (`chargingFunctionRecord`), **`subscriberIdentifier`** (`SUPI` /
        `GPSI`), **`listOfMultipleUnitUsage`** (`usedUnitContainer` containing
        uplink/downlink data volumes per rating group),
        **`pDUSessionChargingInformation`** (**`userEquipmentInfo`**
        [`SubscriberEquipmentNumber` = PEI/IMEI/IMEISV], `pDUSessionId`,
        `networkSliceInstanceID` / `sNSSAI`, `rATType`,
        `authorizedQoSInformation` [`5QI`, `ARP`], and
        `userLocationInformation` [`nCGI` + `TAI`]), `recordOpeningTime`,
        `duration`, and **`causeForRecClosing`** (normal release vs. abnormal
        drop cause codes).
    *   **5G `TS 32.291` (`Nchf_ConvergedCharging` JSON/OpenAPI)**: Streamed
        JSON payloads use `pduSessionChargingInformation` containing
        `userInformation` (`servedGPSI`, `servedPEI`), `userLocationinfo`
        (sibling of `pduSessionInformation`), and `pduSessionInformation`
        (`pduSessionID`, `dnnId`, `networkSlicingInfo`), plus
        `multipleUnitUsage`.
    *   *4G EPC `PGWRecord` (`PGW-CDR` per `3GPP TS 32.298`) Distinction*:
        Legacy 4G PGW-CDRs use **`servedIMSI`**, **`servedIMEISV`**,
        **`accessPointNameNI`**, **`listOfTrafficVolumes`**
        (`dataVolumeGPRSUplink`, `dataVolumeGPRSDownlink`), and
        **`listOfServiceData`** (flow-based charging). Do not conflate 4G
        PGW-CDR field names with 5G CHF-CDR schemas when auditing mixed 4G/5G
        estates.

*   **Control Plane Signaling Probes (`NGAP` / `NAS` / `SIP` / `Diameter`
    xDRs)**:

    *   Passive probes (e.g., **NetScout**, **Viavi**, **RADCOM**, **Nokia
        Traffica**) tap `N1/N2` (NGAP/NAS), `N11` (HTTP/2 SBI), and **IMS SIP
        (`VoNR` / `VoLTE`)** interfaces.
    *   Provide granular per-procedure failure cause codes (e.g., SIP `503
        Service Unavailable`, `504 Server Time-out`, RTP jitter/packet loss for
        voice drop triage).

### 4.2 Minimization of Drive Tests (`MDT` — `3GPP TS 32.421` & `TS 32.422`)

*   As detailed in Reference `02`, MDT streams per-UE radio link measurements
    (**RSRP**, **RSRQ**, **SINR**, **Timing Advance**, **Radio Link Failure
    `RLF` reports**) combined with UE GPS coordinates (`latitude`, `longitude`,
    `uncertainty`).

> ⚠️ **CRITICAL GOVERNANCE REQUIREMENT — CPNI & Subscriber Data Privacy (`Pillar
> 6`)**: Under **US FCC CPNI Regulations (47 U.S.C. § 222 and 47 CFR Part 64
> Subpart U, § 64.2001 et seq.)**, **GDPR**, and state privacy laws, raw `SUPI`,
> `IMSI`, `SUCI`, `GPSI`, `MSISDN`, full `IMEI` / `PEI`, subscriber UE IP
> addresses, and high-precision UE GPS coordinates (`MDT`) **must not be landed
> in raw form in a shared cloud analytics lake without explicit statutory
> basis/customer consent, strict CPNI access controls, and data minimization**.
> For general-purpose Network Digital Twin analytics, Data Readiness **mandates
> an Edge Privacy & Pseudonymisation Gateway** prior to Google Cloud ingestion:
>
> 1.  **`SUPI` / `IMSI` / `GPSI` / `MSISDN` Pseudonymisation**: Apply
>     deterministic cryptographic hashing (**`HMAC-SHA256`**) using a
>     hardware-security-module (HSM) secret salt rotated every 24 hours (or per
>     session cohort) so session continuity is preserved without exposing PII.
> 2.  **`IMEI` / `IMEISV` / `PEI` Truncation**: Retain **only the 8-digit Type
>     Allocation Code (`TAC`)** by stripping the **last 7 digits** of a 15-digit
>     IMEI (6-digit Serial Number + 1 Luhn check digit) or the **last 8 digits**
>     of a 16-digit IMEISV (6-digit Serial Number + 2-digit Software Version
>     Number), which identifies device manufacturer/model for cohort bug triage
>     without tracking individuals.
> 3.  **Geospatial Binning (`k-Anonymity`)**: Snap raw UE GPS coordinates
>     (`latitude`, `longitude`) into **Uber H3 Discrete Global Grid Hexagons
>     (Resolution 8 [~0.7 km^2] or Resolution 9 [~0.1 km^2])** and enforce a
>     minimum **k-anonymity threshold (`k >= 5` unique UEs per H3 cell per time
>     bin)** before exposing metrics in BigQuery.

---

## 5. Enterprise OSS and BSS TM Forum Standards (`SID GB922`, `IG1280`, `ITU-T X.731`, Open APIs)

To unify multi-vendor technical telemetry with enterprise inventory, trouble
tickets, and SLAs, Tier-1 CSPs use **TM Forum Open Digital Architecture
(`ODA`)** and the **Shared Information/Data Model (`SID`, `GB922`)**.

### 5.1 Authoritative Bridging & State Standards

1.  **`TM Forum IG1280` (*Bridging TM Forum ODA and 3GPP 5G Service
    Management*)**:

    *   Specifies the authoritative mapping between 3GPP TS 28.541 NRM network
        functions and TM Forum SID/Open APIs:

        *   **Customer Facing Service (`CFS` in `TMF638`)** <-> Commercial 5G
            Enterprise Slice / Private Network Product.
        *   **Resource Facing Service (`RFS` in `TMF638`)** <-> 3GPP
            **`NetworkSlice` / `NetworkSliceSubnet` (`S-NSSAI`)**.
        *   **Logical & Physical Resources (`TMF639` / `TMF664`)** <-> 3GPP
            `GNBDUFunction`, `NRCellDU`, `UPFFunction`, `AMFFunction`, and
            transport routers/links.

2.  **`ITU-T Recommendation X.731` (*State Management Function*)**:

    *   Provides the universal tri-state normalization anchor shared identically
        by **3GPP NRM (`TS 28.622`)** and **TM Forum (`TMF639`)**:

        *   **`administrativeState`**: `locked` | `unlocked` | `shuttingDown`
        *   **`operationalState`**: `enabled` | `disabled`
        *   **`usageState`**: `idle` | `active` | `busy`

### 5.2 Complete Catalog of TM Forum Open APIs for Digital Twin Readiness

| TMF Open API | Official API Name | Core JSON Resources & Polymorphism (`TMF630`) | Key Schema Rules, Gotchas & Readiness Role | Spec Version |
| :--- | :--- | :--- | :--- | :--- |
| **`TMF639`** | **Resource Inventory Management API** | `Resource` (`@type`: `PhysicalResource`, `LogicalResource`) | • **Schema Gotcha**: The relationship key inside `resourceRelationship[]` is **`relationshipType`** *(NOT `relType`!)*, and the target object is nested inside **`resource: { "id": "...", "@type": "ResourceRef", "@referredType": "..." }`** (in BigQuery, extract `@referredType` via `JSON_VALUE` or a staged `_referredType` column because `@` is forbidden in BigQuery column identifiers). Furthermore, **`relationshipType` is NOT an enum**—strings like `contains` or `reliesOn` are conventions. Run a **Vocabulary Discovery Query** during audit!<br>• Inherits **ITU-T X.731** states (`administrativeState`, `operationalState`, `usageState`). | TMF639 v4.0 / v5.0 |
| **`TMF638`** | **Service Inventory Management API** | `Service` (`category`: `"CFS"` or `"RFS"`; `@type`: `CustomerFacingService`, `ResourceFacingService`) | • Distinguishes commercial services (`CFS`) from technical infrastructure services (`RFS`, e.g. 5G Slice `S-NSSAI`).<br>• **Strict Unidirectional Graph Rule**: A `CFS` links downward to `RFS` instances via **`supportingService[]`** (`ServiceRef`). Only an `RFS` populates **`supportingResource[]`** (`ResourceRef` pointing to `TMF639` Resource IDs). Avoid bidirectional modeling (`TMF638` does not define a reverse `supportedBy` array). | TMF638 v4.0 / v5.0 |
| **`TMF642`** | **Alarm Management API** | `Alarm` (`ITU-T X.733` model) | • **`perceivedSeverity` Enum (All 6 X.733 Values)**: `"critical"`, `"major"`, `"minor"`, `"warning"`, **`"indeterminate"`**, and `"cleared"`.<br>• **Mandatory Attributes & Nested Target**: Requires top-level **`state`** (`"raised"`, `"updated"`, `"cleared"`), **`sourceSystemId`**, `alarmRaisedTime`, and nested **`alarmedObject: { "id": "...", "@type": "AlarmedObjectRef", "@referredType": "..." }`**. | TMF642 v4.0 / v5.0 |
| **`TMF628`** | **Performance Management API** | `MeasurementCollectionJob`, `MeasurementProductionJob`, `PerformanceIndicator`, `DataAccessEndpoint`, `TrackingRecord` | • **Spec Distinction**: TMF628 v5 defines collection/production jobs and `PerformanceIndicator` specifications.<br>• **MEF Extension Note**: **`PerformanceReport`** comes from **MEF's LSO Sonata Performance Monitoring API** (which extends TMF628 for Carrier Ethernet inter-provider SLA reporting). Both should be recognized when auditing backhaul SLAs. | TMF628 v5.0 & MEF LSO |
| **`TMF657`** | **Service Quality Management API** | `ServiceLevelSpecification (SLS)`, `ServiceLevelObjective (SLO)`, `ServiceLevelAgreement (SLA)` | • **Authoritative SLA/SLO Carrier**: Carries quantitative QoS thresholds (e.g., `maxLatencyMs <= 10`, `availability >= 99.999%`, `packetLoss <= 0.01%`) bound to `TMF638` services. **This is the exact API audited by Pillar 4!** | TMF657 v4.0 |
| **`TMF621`** & **`TMF688`** | **Trouble Ticket Management API** & **Event Management API** | `TroubleTicket` (`TMF621`), `Event` (`TMF688`) | • **Closing the Fault-to-Ticket Loop**: Connects `TMF642` network alarms to NOC trouble tickets (`ticketType`, `severity`, `status`, `relatedEntity` pointing to alarmed `Resource`/`Service` IDs) and change management records. | TMF621 v4/v5 & TMF688 v4 |
| **`TMF674`** & **`TMF633/634`** | **Geographic Site Management API** & **Service/Resource Catalog APIs** | `GeographicSite` (`TMF674`), `ServiceSpecification` (`TMF633`), `ResourceSpecification` (`TMF634`) | • `TMF674` is the standard home for physical cell site coordinates (`latitude`, `longitude`, site address, Uber H3 index).<br>• `TMF633/634` supply the catalog templates referenced by `TMF638`/`TMF639` inventory instances. | TMF674 v4/v5 & TMF634 v4 |
| **`TMF664`** | **Resource Function Activation & Configuration API** | `ResourceFunction` (`VNF` / `CNF` / `PNF` composite functions) | • ODA-native API for managing cloud-native network functions (`CNFs`) and their virtual compute/network dependencies—the OSS counterpart to Kubernetes `kube-state-metrics` in **Pillar 5**. | TMF664 v4.0 |
| **`TMF921`** | **Intent Management API** *(+ `IG1253` & `TR290` Intent Common Model)* | `Intent`, `IntentSpecification`, `IntentReport` | • **The Agent <-> Network Interface**: Standardizes how an AI agent expresses, negotiates, and receives closed-loop compliance reports for operational intents against the Digital Twin. | TMF921 v1.0 / v5.0 & TR290 |

---

## 6. Unified 7-Pillar Telco Data Readiness Audit Rubric and Agent Workflow

To provide Tier-1 CSP executives and architects with a maturity ladder they
already use, our **7-Pillar Data Readiness Rubric** maps directly onto the **TM
Forum Autonomous Networks Maturity Model (`IG1218` / `IG1252`)** (`L0` Manual,
`L1` Assisted, `L2` Partial Autonomy, `L3` Conditional Autonomy, `L4` High
Autonomy, `L5` Full Autonomy)—specifically evaluating whether the customer's
Google Cloud data estate has the prerequisites to advance from **AN Level 2/3
(Partial / Conditional Autonomy)** to **AN Level 4 (High Cross-Domain Autonomous
Network with Predictive Digital Twin)**.

### 6.1 The Coherent 7-Pillar Scoring Scale (`RED` / `YELLOW` / `GREEN`)

*To eliminate undefined percentage bands, all quantitative join/completeness
checks enforce a strict, contiguous mathematical scale:*

*   🔴 **RED (`< 50.0%` Match / Completeness — Critical Blocker / AN Level
    1–2)**: Cannot materialize a valid cross-domain graph; upstream data
    acquisition required before Digital Twin modeling.
*   🟡 **YELLOW (`50.0% to < 95.0%` Match / Completeness — Partial Readiness / AN
    Level 3 Pilot)**: Sufficient for single-domain twin pilots or macro-site
    visualizations, but requires targeted upstream gap prescriptions for
    production cross-domain RCA.
*   🟢 **GREEN (`>= 95.0%` Match / Completeness — Production Twin Ready / AN
    Level 4 Foundation)**: Authoritative, spec-compliant, bitemporal data estate
    ready for real-time Spanner/BigQuery Property Graph materialization and
    closed-loop ANO.

---

### 6.2 Unified 7-Pillar Data Readiness Scoring Matrix

| Audit Pillar | Verification Check & Discovery SQL Logic | 🔴 RED (`< 50.0%` / Blocker) | 🟡 YELLOW (`50.0% to < 95.0%` / Partial) | 🟢 GREEN (`>= 95.0%` / AN Level 4 Ready) |
| :--- | :--- | :--- | :--- | :--- |
| **Pillar 1: Intra-Domain Entity Completeness & Vocabulary Discovery (`CM`)** | 1. Verify active node tables across RAN (`TS 28.541`/`28.658`), Transport (`OpenConfig`), Optical (`TAPI`), 5GC (`NRF TS 29.510`), and OSS (`TMF639`/`TMF674`).<br>2. **Run Vocabulary Discovery**: Execute Module 1 (`UNNEST(resourceRelationship)` on `TMF639`). | Missing entire network layers (e.g., have PM counters but zero CM inventory tables) OR `< 50.0%` of nodes have valid parent containment links. | Node tables present (`50.0% to < 95.0%` completeness), but missing internal sub-component trees (e.g., `O-RU` WG4 M-plane or router linecards/transceivers missing) or unmapped custom CMDB `relationshipType` strings. | **`>= 95.0%` completeness** across all physical/logical hierarchy layers with mapped `relationshipType` vocabularies and standardized **ITU-T X.731** states (`administrativeState`, `operationalState`). |
| **Pillar 2: Cross-Domain Bridge Integrity (`Stitchability`)** | Execute SQL `JOIN` validation tests across all **4 Cross-Domain Bridges** (`RAN EP_F1U/NgU <-> CSR`, `CSR <-> PE VRF RT`, `IP <-> Optical supporting-link/SRLG`, `PE <-> UPF upfInfo/Slice`). | **`< 50.0%` Cross-Domain Join Rate**: Siloed tables use incompatible proprietary IDs with missing endpoint IOCs (`EP_*`), missing LLDP, or missing VRF Route Targets. | **`50.0% to < 95.0%` Join Rate**: Macro sites join via `Site_ID` (`TMF674`), and basic IP links join, but missing specific cell-to-VLAN bindings or optical underlay `SRLG` mappings. | **`>= 95.0%` Verified SQL Join Rate** across all 4 bridges using `EP_F1U/NgU.localAddress`, `openconfig-lldp`, OpenConfig `import-route-target`, `RFC 8345 supporting-link`, `NRF upfInfo` N3 endpoints, and `S-NSSAI`. |
| **Pillar 3: Temporal Sync & Active Alarm Clearance Lifecycle (`PM / FM`)** | Verify UTC timestamp normalization across all feeds AND check whether `TMF642` / `TS 28.111` (Rel-18+; formerly `TS 28.532`) alarm tables pair every raised alarm with clear events (`alarmClearedTime` / `state: cleared`) and non-zero active ingestion. | Local timestamps without UTC offsets; 0-row/stale alarm feeds; OR alarm tables lack clear events (**`< 50.0%` cleared state accuracy**, causing infinite "phantom active alarms"). | UTC timestamps present (`50.0% to < 95.0%` sync), but mismatched ROP cadences (e.g., 1-hr RAN rollups vs. 5-min transport) or missing hourly `TS 28.111` `AlarmList` IOC retrieval (`getAlarmList` in `TS 28.532` <= Rel-17) reconciliation snapshots. | **`>= 95.0%` temporal & state fidelity**: Synchronized UTC time-series (5/15-min PM + sub-second FM/E2SM-KPM streams) with real-time `notifyClearedAlarm` + hourly `TS 28.111` `AlarmList` active alarm reconciliation. |
| **Pillar 4: Service, Slice & SLA Overlay Readiness (`OSS / BSS`)** | Audit linkage from technical resources (`TMF639`) -> `RFS` (`S-NSSAI` slices / VRFs) -> `CFS` (`TMF638`) -> quantitative **SLA/SLO thresholds (`TMF657`)** & Trouble Tickets (`TMF621`). | Purely physical/logical network topology (`< 50.0%` service mapping) with zero visibility into which customer services, slices, or SLAs ride over failed links. | Static CSV/spreadsheet mapping major enterprise VPNs or `S-NSSAI` slices (`50.0% to < 95.0%`), but lacking dynamic `TMF657` SLO thresholds or `TMF621` trouble ticket linkage. | **`>= 95.0%` end-to-end service graph**: Full **TM Forum IG1280** alignment linking `TMF639` Resources -> `TMF638` `RFS`/`CFS` (unidirectional) -> **`TMF657` SLOs** -> **`TMF621` Trouble Tickets**. |
| **Pillar 5: Cloud-Native Virtual-to-Physical CaaS Mapping (`Telco Cloud`)** | Audit join rate from 5GC **`NRF` (`nfInstanceId` / SBI `ipv4Addresses`)** & vRAN functions -> Kubernetes **`kube-state-metrics` v2 (`pod`, `node`, `pod_ip`)** -> Bare-Metal DPDK/SR-IOV NICs -> ToR Switch `LLDP` + **`TMF664`**. | **`< 50.0%` CaaS Mapping**: CNFs treated as floating black boxes with zero Kubernetes, bare-metal host, or DC switch telemetry. | **`50.0% to < 95.0%` CaaS Mapping**: Pod CPU/memory metrics exist, but missing `NRF` `nfInstanceId` correlation, DPDK ring drop stats, or ToR switch port `LLDP` bindings. | **`>= 95.0%` CaaS Underlay Visibility**: Full chain joining `NRF` `nfInstanceId` -> `kube_pod_info` (`pod`, `node`) -> Host SR-IOV/DPDK NIC counters -> DC Fabric ToR switch `LLDP` & **`TMF664`**. |
| **Pillar 6: Subscriber Privacy, CPNI Pseudonymisation & Governance (`Privacy`)** | Audit all subscriber/session feeds (`CDRs TS 32.298`, `xDRs`, `MDT TS 32.421`) for compliance with **FCC CPNI (47 U.S.C. § 222 & 47 CFR Part 64 Subpart U, § 64.2001 et seq.)** & **GDPR** pseudonymisation, TAC truncation, and spatial k-anonymity. | **CRITICAL GOVERNANCE BLOCKER**: Raw un-hashed `SUPI`, `IMSI`, `SUCI`, `GPSI`, `MSISDN`, full 15-digit `IMEI`, UE IP, or raw UE GPS coordinates landed in general-purpose analytics lakes without consent/access controls (**Immediate InfoSec/Legal stop!**). | Partial masking (`50.0% to < 95.0%`), e.g., static SHA-256 hashing without rotating salts (vulnerable to rainbow tables) or un-binned GPS coordinates in staging buckets. | **100% Privacy & CPNI Compliant**: Edge HSM **HMAC-SHA256 pseudonymisation** with rotating salts for `SUPI`/`IMSI`/`GPSI`/`MSISDN`, **8-digit `IMEI`/`IMEISV` TAC truncation** (strip last 7/8 digits), **Uber H3 (Res 8/9) spatial binning with `k >= 5` anonymity**, and automated BigQuery TTL retention. |
| **Pillar 7: Bitemporal Topology History (`SCD Type-2`) & Timing Lock (`PTP G.8275.1`)** | 1. Check if CM topology tables maintain **bitemporal `valid_from` / `valid_to` (`SCD Type-2`)** intervals.<br>2. Check if RAN/Transport tables ingest fresh **`ITU-T G.8275.1` PTP / SyncE** timing lock state (`default-ds/clock-quality/clock-class`, `time-properties-ds/time-traceable`). | Point-in-time overwrite CM tables only (cannot query *"what was the topology at 02:14 UTC during Tuesday's outage"*); zero or stale PTP/SyncE timing telemetry (`< 50.0%`). | Daily CM snapshots stored in GCS (`50.0% to < 95.0%`), but no SCD Type-2 reconciliation with real-time CM change events; PTP state monitored only on core GM clocks. | **`>= 95.0%` Bitemporal & Timing Fidelity**: Continuous **SCD Type-2 bitemporal topology tables** (reconciling daily CM dumps + streaming `notifyMOIAttributeValueChanges`) AND fresh end-to-end **`G.8275.1` PTP (`ieee1588-ptp-tt`/`ietf-ptp`/`o-ran-sync`)** holdover/offset telemetry. |

---

For execution workflows and read-only templated BigQuery SQL modules, follow
`SKILL.md` §3 and load the active posture playbook and SQL module(s) indexed in
`SKILL.md` §3.1 and §3.3.
