# 02: RAN Upstream Data Readiness — Vendor Systems (Ericsson, Nokia, Samsung) & Open Standards (3GPP TS 28.541 / 28.658 / 28.552 & O-RAN WG3/WG4/WG10)

## Table of Contents

- [1. Executive Summary and Table Shape Economics](#1-executive-summary-and-table-shape-economics): Lines 14-38
- [2. Major RAN Vendors and Upstream Management Systems (EMS, SMO)](#2-major-ran-vendors-and-upstream-management-systems-ems-smo): Lines 42-52
- [3. RAN Configuration Management (CM) and Inventory Standards (`3GPP`, `O-RAN`)](#3-ran-configuration-management-cm-and-inventory-standards-3gpp-o-ran): Lines 56-113
- [4. RAN Performance Management (PM) Standards and Verbatim Counters (`3GPP TS 28.552`)](#4-ran-performance-management-pm-standards-and-verbatim-counters-3gpp-ts-28552): Lines 117-159
- [5. RAN Fault Management (FM) Standards (`3GPP TS 28.111`, `TS 28.532`, `ITU-T X.733`, `O-RAN O1 VES`)](#5-ran-fault-management-fm-standards-3gpp-ts-28111-ts-28532-itu-t-x733-o-ran-o1-ves): Lines 163-205
- [6. Upstream Data Readiness Prescription Guide for AI Agents](#6-upstream-data-readiness-prescription-guide-for-ai-agents): Lines 209-223

---

## 1. Executive Summary and Table Shape Economics

The **Radio Access Network (RAN)** generates the highest volume of telemetry in
a Tier-1 CSP network—spanning tens of thousands of base stations (`gNodeB` /
`eNodeB`), hundreds of thousands of cells/sectors, and massive 15-minute
performance measurement feeds.

> **BigQuery Table Shape & Storage Economics Note (`Wide` vs. `Long/Unpivoted`
> PM Tables)**: In a Tier-1 CSP with ~100,000 NR/LTE cells reporting 96 Result
> Output Periods (ROPs) per day (15-min intervals), a **wide/pivoted BigQuery
> table** (one row per cell per ROP, with ~200 counter columns) generates **~9.6
> million rows/day**. However, if ingested in **long/unpivoted key-value
> format** (`measObjLdn | timestamp | counter_name | counter_value`), the exact
> same feed explodes to **~2 to 3 billion rows/day** (~0.3–0.6 TB/day). Data
> Readiness requires verifying both the schema format and partitioning
> (`TIMESTAMP_TRUNC(collection_time, DAY)` + clustering by `managed_element_id,
> cell_id`) to prevent runaway BigQuery slot/storage costs.

When a customer brings their Google Cloud data estate to build a Network Digital
Twin, **RAN Data Readiness** requires verifying that **Configuration Management
(CM)**, **Performance Management (PM)**, and **Fault Management (FM)** conform
to **3GPP** and **O-RAN** standards. If datasets or join keys are missing, the
AI agent uses the **Upstream Prescription Guide** in Section 6 to instruct the
customer on exact files, Managed Objects, and Northbound Interface (NBI) streams
to request from their RAN EMS/SMO teams.

---

## 2. Major RAN Vendors and Upstream Management Systems (EMS, SMO)

Individual base stations never stream directly to Google Cloud. They are managed
by vendor **Element Management Systems (EMS)** or **Service Management &
Orchestration (SMO)** platforms:

| Vendor | Current Primary SMO / EMS Platform | Legacy / Co-existing EMS | Configuration (CM) Export Format | Performance (PM) Export Format | Fault (FM) & Streaming Telemetry Format |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Ericsson** | **Ericsson Network Manager (ENM)** & **Ericsson Intelligent Automation Platform (EIAP - SMO)** | OSS-RC *(legacy 4G)* | **3GPP Bulk CM XML** (`bulkCmConfigDataFile.xml` per TS 32.615) via ENM CLI (`cmedit export`) or dynamic **ENM CM Events** over Kafka. | **3GPP XML (`measDataFile` per TS 32.435)** or **ASN.1 / GPB** binary files every 15 mins (or 1-min ROPs) via SFTP / Kafka PM Exporter. | **3GPP TS 28.111 / TS 28.532 Alarm MnS** or **ONAP / O-RAN VES JSON** fault events + **PM Streaming** over Kafka. |
| **Nokia** | **Nokia MantaRay NM** *(formerly NetAct)* & **Nokia SMO** | **Nokia NetAct** | **Nokia RAML 2.0 XML** (`actual` and `plan` configuration dumps) or **3GPP Bulk CM XML** via CM Operations Manager. | **3GPP PM XML (`measDataFile`)** or Nokia flat CSV/ETSI counter files exported every 15 mins via PM Northbound Interface (NBI). | **Alarm NBI** (SNMPv2c/v3, 3GPP Alarm IRP) or **Nokia Open EMS Suite Kafka JSON** alarm/event streams. |
| **Samsung** | **Samsung CognitiV Network Operations Suite (CognitiV NOS - SMO)** | **Samsung Unified System Manager (USM)** | **3GPP TS 28.541 NRM XML/JSON** bulk export and **O-RAN O1 / WG4 NETCONF/YANG** configuration snapshots. | **3GPP TS 28.552 PM XML (`measDataFile`)** or **O-RAN O1 VES JSON** `measurementFields` streamed via Kafka. | **O-RAN O1 VES JSON** `faultFields` or 3GPP TS 28.111 / TS 28.532 REST/JSON alarm notifications over Kafka. |

---

## 3. RAN Configuration Management (CM) and Inventory Standards (`3GPP`, `O-RAN`)

To construct the structural topology of a RAN Digital Twin, the agent must
verify ingestion of **3GPP Network Resource Model (NRM)** configuration data:

*   **5G NR NRM**: **3GPP TS 28.541** (*5G Network Resource Model Stage 2 &
    Stage 3*)
*   **4G LTE E-UTRAN NRM**: **3GPP TS 28.658** (*E-UTRAN NRM Integration
    Reference Point — Note: Do NOT confuse with `TS 36.413`, which is the S1AP
    control-plane signaling protocol!*)
*   **Generic NRM Base**: **3GPP TS 28.622** (*Generic Network Resource Model
    IRP*)
*   **State Management Provenance**: Operational and administrative states
    (`administrativeState` in `{locked, unlocked, shuttingDown}`,
    `operationalState` in `{enabled, disabled}`, `usageState` in
    `{idle, active, busy}`) inherit directly from **ITU-T Recommendation
    X.731** (*State Management Function*), providing a direct semantic
    normalization anchor to OSS/CMDB inventory (`TMF639`).

### 3.1 The 3GPP Distinguished Name (DN) Hierarchy & Bitwise `nCI` Parentage Trick

Every object in a 3GPP RAN is uniquely identified by a hierarchical
**Distinguished Name (`DN` / `MOI` — Managed Object Instance)**:

```text
SubNetwork=ONRM_ROOT_MO,SubNetwork=Region_Example,MeContext=EXAMPLE_GNB_00001,ManagedElement=EXAMPLE_GNB_00001,GNBDUFunction=1,NRCellDU=EXAMPLE_GNB_00001_S1
```

> **Goldmine Stitchability Formula — Deriving `gNBId` from `nCI` When CM Tables
> Are Missing**: In **3GPP TS 28.541 / TS 38.300**, the **NR Cell Identity
> (`nCI`)** is a **36-bit integer** scoped to a PLMN (the globally unique ID is
> **`nCGI` = `PLMN-ID` + `nCI`**). Crucially, `nCI` is structurally partitioned
> into two concatenated bitfields:
> `nCI (36 bits) = gNB_ID (22 to 32 bits, length = gNBIdLength) ||
> CellLocalId (remaining 14 to 4 bits)`.
> *Why this matters for Data Readiness*: Even if a customer's PM counter table
> or FM alarm stream only contains `nCI` (or `nCGI`) and lacks the full CM
> Distinguished Name string, an AI agent can **bitwise right-shift `nCI` by
> `(36 - gNBIdLength)`** (typically `36 - 22 = 14 bits` or `36 - 24 = 12 bits`)
> to deterministically extract the parent **`gNB_ID`**! Decimal string slicing
> fails because bit-aligned fields do not align on fixed base-10 digit
> boundaries.

### 3.2 Mandatory 3GPP Standard IOCs vs. Vendor-Specific Managed Objects (MOs)

To prevent confusion between 3GPP standard classes and proprietary vendor MOM
(Managed Object Model) classes, the table below separates them explicitly:

| Functional Role in Digital Twin | 3GPP Standard IOC (`TS 28.541` / `TS 28.658`) | Ericsson ENM MOM Class | Nokia MantaRay NM (formerly NetAct) Class | Critical Attributes & Schema Gotchas Required for Readiness | Primary Spec Clause |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Base Station Node (`gNodeB` / `eNodeB`)** | **`ManagedElement`** / **`MeContext`** | `ManagedElement` / `MeContext` | `MRBTS` / `NRBTS` *(Multi-Radio / 5G Base Station)* | `managedElementId`, `vendorName`, `swVersion`, `userLabel`, `locationName`. *(Note: Physical site coordinates `latitude`/`longitude` should be aligned with **TMF674 Geographic Site API**).* | 3GPP TS 28.622 §4.3 |
| **5G Distributed Unit (`gNB-DU`)** | **`GNBDUFunction`** | `GNBDUFunction` | `NRDU` | `gNBDUId`, `gNBId`, `gNBIdLength` (`22..32`). Contains child **`EP_F1C`** and **`EP_F1U`** Endpoint IOCs. | 3GPP TS 28.541 §4.3.2 |
| **5G Centralized Unit (`CU-CP` & `CU-UP`)** | **`GNBCUCPFunction`** & **`GNBCUUPFunction`** | `GNBCUCPFunction` / `GNBCUUPFunction` | `NRCUCP` / `NRCUUP` | `gNBCUName`, `gNBId`, `gNBIdLength`, `gNBCUUPId` *(integer `0..2^36-1`, NOT an IP address!)*. Contains child **`EP_NgC`**, **`EP_NgU`**, **`EP_XnC`**, **`EP_XnU`** Endpoint IOCs. | 3GPP TS 28.541 §4.3.3–4 |
| **5G Radio Cell / Sector** | **`NRCellDU`** *(physical/MAC cell)* & **`NRCellCU`** *(RRC cell)* | `NRCellDU` / `NRCellCU` | `NRCELL` | `nRCellDUId`, `cellLocalId`, `nCI` (36-bit PLMN-scoped), `nCGI` (`PLMN`+`nCI`), `nRPCI` (`0..1007`), `nRTAC`, `arfcnDL`/`UL`, `bSChannelBwDL`, `administrativeState` / `operationalState` (**ITU-T X.731**).<br>**Schema Nesting Gotcha**: Supported 5G slices are **not a flat column**—in strict **3GPP TS 28.541**, `PLMNInfo` is `{plmnId, sNSSAI}` (one slice per `pLMNInfoList[]` entry, i.e., **`pLMNInfoList[].sNSSAI`**), though some vendor JSON/XML exports flatten slices into **`pLMNInfoList[].sNSSAIList`**. Both require `UNNEST()` in BigQuery! | 3GPP TS 28.541 §4.3.6–7 |
| **4G LTE Radio Cell** | **`EUtranGenericCell`** / **`EUtranCellFDD`** / **`TDD`** | `EUtranCellFDD` / `EUtranCellTDD` | `LNCEL` | `eUtranCellFDDId`, `cellId`, `eCGI`, `tac`, `earfcnDL`.<br>**Ericsson PCI Parser Gotcha**: Ericsson ENM does **not** expose a single `pci` attribute on `EUtranCellFDD`! It stores **`physicalLayerCellIdGroup` (`0..167`)** and **`physicalLayerSubCellId` (`0..2`)**. Compute: `PCI = (3 * physicalLayerCellIdGroup) + physicalLayerSubCellId`. | 3GPP TS 28.658 §4.3.2 |
| **Transport & Core Interface Endpoints (Bridge 1 & 4 Keys)** | **`EP_F1C`**, **`EP_F1U`**, **`EP_NgC`**, **`EP_NgU`**, **`EP_XnC`**, **`EP_XnU`** | **`TermPointToAmf`**, **`TermPointToGNB`**, **`TermPointToENB`**, **`IpInterface`**, **`VlanPort`** *(Ericsson Proprietary MOs)* | **`LNADJGNB`**, **`LNADJAMF`**, **`IPNO`**, **`IEIF`**, **`IVIF`** *(Nokia MOs)* | **Crucial Spec Fact**: Transport IP addresses do **not** live on `GNBDUFunction` or `GNBCUUPFunction`. They live inside the **`localAddress`** (and `remoteAddress`) attribute of the **`EP_*`** Endpoint IOCs (or vendor `TermPointTo*` / `IpInterface` MOs). **This is the exact join key to Transport CSR subinterfaces!** | 3GPP TS 28.541 §4.3.15–22 |
| **Neighbor Cell Relations (Handover Graph Edges)** | **`NRCellRelation`** / **`ExternalNRCellCU`** | `NRCellRelation` / `EUtranCellRelation` | `NRREL` / `LNREL` | `adjacentNRCellRef` (Target Cell DN or `nCGI`), `isRemoveAllowed`, `isHOAllowed`. Creates directed **`NEIGHBOR_OF`** graph edges. | 3GPP TS 28.541 §4.3.8 |
| **O-RAN Open Radio Unit (`O-RU`) & Fronthaul (`WG4`)** | *O-RAN WG4 M-Plane YANG Models* (No 3GPP NRM equivalent for disaggregated O-RU) | `FieldReplaceableUnit` / `RiPort` *(Proprietary CPRI/eCPRI)* | `RMOD` / `SMOD` *(Radio/System Module)* | In disaggregated O-RAN deployments, the **O-RU** is managed via **O-RAN WG4 M-Plane NETCONF/YANG**: **`o-ran-hardware`** (serial number, product code, power state), **`o-ran-uplane-conf`** (eAxC IDs, compression, carrier bindings), **`o-ran-sync`** (PTP/SyncE lock state), and **`o-ran-transceiver`**. | O-RAN.WG4.MP.0 |

---

## 4. RAN Performance Management (PM) Standards and Verbatim Counters (`3GPP TS 28.552`)

RAN PM data is collected in periodic **Result Output Periods (ROPs)** (typically
15-min `PT900S` or 5-min `PT300S` XML files conforming to **`3GPP TS 32.435`
(`measDataFile`)**).

### 4.1 Verbatim 3GPP TS 28.552 (5G NR) & TS 32.425 (4G LTE) Counter Families

An AI agent auditing customer PM tables must check for **spec-accurate 3GPP TS
28.552 counter names** (avoiding fabricated or LTE-ported names):

| KPI Category | Verbatim 3GPP TS 28.552 Measurement Name | Measured Object (`IOC`) | Exact Technical Definition & Formula Role | Spec Clause |
| :--- | :--- | :--- | :--- | :--- |
| **Radio Resource Utilization (PRB Congestion)** | **`RRU.PrbTotDl`** & **`RRU.PrbTotUl`** | `NRCellDU` | **Mean Total PRB Usage Percentage (`0..100%`)** in Downlink / Uplink. *(Note: Defined in TS 28.552 directly as a percentage, not a raw PRB count; derived from `RRU.PrbUsedDl / RRU.PrbAvailDl`).* | TS 28.552 §5.1.1.2 |
| **Active Connected Subscribers** | **`RRC.ConnMean`** & **`RRC.ConnMax`** | `NRCellCU` | Mean and Peak number of UEs in `RRC_CONNECTED` state per cell during the granularity period. | TS 28.552 §5.1.1.4 |
| **RRC Connection Setup (Accessibility)** | **`RRC.ConnEstabAtt.Cause`** & **`RRC.ConnEstabSucc.Cause`** | `NRCellCU` | Number of RRC connection establishment attempts and successes, indexed by establishment cause (`emergency`, `highPriorityAccess`, `mt-Access`, `mo-Signaling`, `mo-Data`). | TS 28.552 §5.1.1.4.1 |
| **UE-Associated NG Signaling Setup** | **`UECNTX.ConnEstabAtt.Cause`** & **`UECNTX.ConnEstabSucc.Cause`** | `NRCellCU` | Number of UE-associated logical NG-connection establishment attempts and successes from gNB-CU-CP to AMF *(uses the verbatim 3GPP `UECNTX` family; reject legacy or invented NG-signaling prefixes)*. | TS 28.552 §5.1.1.15 |
| **QoS Flow Retainability (Drop Rate)** | **`QF.RelActNbr.5QI`** & **`QF.RelNbr.5QI`** | `NRCellCU` / `GNBCUUPFunction` | Number of released **active** QoS flows (`RelActNbr` = abnormal drops with data in buffer) vs. total released QoS flows (`RelNbr`), sub-countered by **`5QI`** (`1` = VoNR conversational voice, `5` = IMS signaling, `9` = default eMBB). Feeds the **TS 28.554 Retainability KPI** *(uses the verbatim `QF.Rel*` family; reject LTE-ported or invented QoS flow names)*. | TS 28.552 §5.1.1.10 & TS 28.554 §6.2 |
| **Mobility & Handover Execution** | **`MM.HoPrepInterReq`** / **`Succ`** & **`MM.HoExeInterReq`** / **`Succ`** | `NRCellCU` (`NRCellRelation`) | Inter-gNB handover preparation requests/successes (`HoPrepInter*`) and execution requests/successes (`HoExeInter*`), tracked per target neighbor cell relation *(replaces generic `MM.HoExeAtt`)*. | TS 28.552 §5.1.1.6 |
| **User Plane Throughput & Air Delay** | **`DRB.UEThpDl.SNSSAI`** / **`DRB.UEThpUl.SNSSAI`** & **`DRB.AirIfDelayDl`** | `GNBCUUPFunction` / `NRCellDU` | Average downlink/uplink UE throughput per network slice (`S-NSSAI`) and mean air interface packet delay in **`0.1 ms` increments** per 3GPP TS 28.552 (divide raw value by 10 for milliseconds). | TS 28.552 §5.1.1.3 |

### 4.2 High-Frequency O-RAN Streaming Telemetry (`WG3 E2SM-KPM`) & Geolocated Call Traces (`MDT`)

1.  **O-RAN WG3 Near-RT RIC & `E2SM-KPM` (Key Performance Measurement Service
    Model)**:

    *   While 3GPP XML ROP files arrive every 15 minutes, O-RAN **WG3 `E2SM-KPM`
        (v3.0)** enables sub-second (`10ms..1000ms`) streaming of cell-level and
        per-UE KPIs over the **E2 interface** from `O-DU`/`O-CU` to the Near-RT
        RIC and Kafka/PubSub.

2.  **Minimization of Drive Tests (`MDT` — `3GPP TS 32.421` & `TS 32.422`) /
    Per-Call Measurement Data (`PCMD`)**:

    *   Vendor call trace feeds (**Ericsson Cell Trace / UETR**, **Nokia Megamon
        / PCMD**, **Samsung Call Trace**) capture per-session RF measurements
        (**RSRP**, **RSRQ**, **SINR**, **Timing Advance**, **Drop Cause Code**)
        tagged with UE GPS coordinates (`latitude`, `longitude`).
    *   *Data Readiness & Privacy Requirement*: Raw MDT GPS traces and IMSI/SUPI
        identifiers are strictly regulated **CPNI**. Before landing in BigQuery,
        coordinates must be spatially aggregated into **Uber H3 Discrete Global
        Grid Hexagons (Resolution 8 or 9, ~0.7 to 0.1 km^2)** and subscriber IDs
        pseudonymised (see Pillar 6 in Reference `04`).

---

## 5. RAN Fault Management (FM) Standards (`3GPP TS 28.111`, `TS 28.532`, `ITU-T X.733`, `O-RAN O1 VES`)

Real-time network alarms report hardware faults, fronthaul link losses, and
clock holdover events. In O-RAN and modern SMO architectures, alarms conform to
**O-RAN WG10 O1 Interface / ONAP VES (VNF Event Stream) v7.2 JSON** schema
(including all mandatory `commonEventHeader` fields):

```json
{
  "event": {
    "commonEventHeader": {
      "domain": "fault",
      "eventId": "fault_EXAMPLE_GNB_00001_00001",
      "eventName": "Fault_NRCellDU_LossOfSignal",
      "priority": "High",
      "reportingEntityName": "example-enm-01",
      "sequence": 1,
      "sourceName": "SubNetwork=ONRM_ROOT_MO,MeContext=EXAMPLE_GNB_00001,ManagedElement=EXAMPLE_GNB_00001,GNBDUFunction=1,NRCellDU=EXAMPLE_GNB_00001_S1",
      "startEpochMicrosec": 1758145200000000,
      "lastEpochMicrosec": 1758145200000000,
      "version": "4.1",
      "vesEventListenerVersion": "7.2.1"
    },
    "faultFields": {
      "faultFieldsVersion": "4.0",
      "alarmCondition": "LossOfSignal",
      "eventSeverity": "CRITICAL",
      "eventSourceType": "NRCellDU",
      "specificProblem": "Optical Transceiver Rx Power Below Threshold on Fronthaul Port eCPRI_1",
      "vfStatus": "Active"
    }
  }
}
```

*   **Mandatory Alarm State Lifecycle Rule**: Alarm streams **must include both
    Active Notifications (`notifyNewAlarm` / `vfStatus: Active`) and Clear
    Notifications (`notifyClearedAlarm` / `eventSeverity: NORMAL` or
    `CLEARED`)** sharing a deterministic `alarmId` or composite `(sourceName +
    alarmCondition + specificProblem)` key, supplemented by hourly **3GPP TS
    28.111 (Rel-18+) `AlarmList` IOC retrieval** (formerly `getAlarmList` in
    **3GPP TS 28.532** <= Rel-17) active alarm snapshots to purge orphaned
    "phantom alarms."

---

## 6. Upstream Data Readiness Prescription Guide for AI Agents

When an AI agent audits a customer's BigQuery datasets or GCS buckets for RAN
data readiness, it verifies the **6 Mandatory RAN Readiness Criteria** below. If
any check fails, the agent outputs the exact **Upstream Prescription** for the
customer's RAN EMS / SMO engineering team:

| Readiness Audit Check | How the Agent Verifies Readiness in BigQuery / GCS | Impact if Missing | Exact Upstream Prescription (What to Request from RAN EMS / SMO Team) | Primary Spec Reference |
| :--- | :--- | :--- | :--- | :--- |
| **1. Full 3GPP DN Hierarchy & Bitemporal Validity (`SCD Type-2`)** | Check if cell inventory tables contain the full Distinguished Name (`SubNetwork=...NRCellDU=...`) AND maintain **`valid_from` / `valid_to` timestamps** tracking nightly CM parameter changes. | Joining last week's outage alarms against today's CM snapshot causes false root-cause attribution if cells were retuned or re-parented. | **Ericsson ENM / Nokia MantaRay / Samsung CognitiV NOS**: Export daily **3GPP Bulk CM XML (`bulkCmConfigDataFile` per TS 32.615)** AND stream real-time **CM Change Notifications (`notifyMOICreation`, `notifyMOIAttributeValueChanges`)** to build an SCD Type-2 bitemporal BigQuery table. | 3GPP TS 28.541 & TS 28.532 |
| **2. RAN-to-Transport Endpoint IOCs (`EP_F1U` / `EP_NgU` `localAddress`)** | Check if CM inventory includes the child **`EP_F1C`, `EP_F1U`, `EP_NgC`, `EP_NgU`** IOCs (or Ericsson `TermPointToAmf`/`IpInterface`, Nokia `IPNO`/`IVIF`) containing transport IP addresses and VLAN IDs. | **CRITICAL BLOCKER FOR BRIDGE 1**: Impossible to link RAN gNodeBs/DUs to Cell Site Routers (`CSRs`) or IP backhaul interfaces. | **Ericsson ENM**: Add `EP_F1C`, `EP_F1U`, `EP_NgC`, `EP_NgU`, `IpInterface`, `EthernetPort`, and `VlanPort` MOs to the `cmedit export` CM profile.<br>**Nokia MantaRay**: Export `IPNO`, `IEIF`, `IVIF`, and `LNADJAMF` MO classes from CM Operations Manager. | 3GPP TS 28.541 §4.3.15–22 |
| **3. O-RAN Fronthaul (`O-RU` WG4 M-Plane) & Timing Lock (`G.8275.1`)** | For disaggregated O-RAN/vRAN sites, check if `O-RU` hardware/port inventory (`o-ran-hardware`) and PTP phase synchronization state (`o-ran-sync` / `G.8275.1` holdover status) are ingested. | Fronthaul eCPRI drops or GNSS/PTP phase slips (+/- 1.5 us TDD limit) appear as mysterious cell outages with zero DU/CU hardware alarms. | Configure the **O-RAN SMO (Samsung CognitiV NOS / Ericsson EIAP / Nokia SMO)** to export **WG4 M-Plane NETCONF/YANG** state (`o-ran-hardware`, `o-ran-uplane-conf`, `o-ran-sync`, `o-ran-transceiver`) and `G.8275.1` PTP boundary/ordinary clock state (`clock-class`, `time-traceable`). | O-RAN.WG4.MP.0 & ITU-T G.8275.1 |
| **4. Standardized Geographic Site Inventory (`TMF674`) & RF Azimuths** | Check if physical site/sector tables contain `latitude`, `longitude`, antenna `azimuth` (`0..359°`), `mechanicalTilt`, `electricalTilt`, and Uber H3 Hexagon index. | Cannot perform spatial fault correlation, weather/power outage overlay, or coverage overlap analysis. | Export the **RF Planning / Site Engineering Database** (Infovista Planet / Atoll / Granite) mapped to **TMF674 Geographic Site Management API** JSON schema, joined to cells via `Site_ID` and `nCGI` / `eCGI`. | TM Forum TMF674 v4/v5 |
| **5. Spec-Compliant 15-Min PM Counters (`TS 28.552`) & `UNNEST(pLMNInfoList)`** | Check if PM tables use verbatim TS 28.552 counter names (`RRU.PrbTotDl`, `QF.RelActNbr.5QI`, `UECNTX.ConnEstabAtt.Cause`) and retain the full `measObjLdn` DN string. | Schema parsers fail on invented counter names; missing `pLMNInfoList` unnesting drops 5G slice (`S-NSSAI`) attribution. | Configure **ENM PM File Export (PMFE)** / **Nokia PM NBI** to export raw 3GPP TS 32.435 `measDataFile` XML/GPB without truncating `measObjLdn`, and unnest **`pLMNInfoList[].sNSSAI`** (or vendor flattened `pLMNInfoList[].sNSSAIList`) in the BigQuery staging/audit query. | 3GPP TS 28.552 & TS 32.435 |
| **6. Active Alarm Clearance Sync (`AlarmList` / `getAlarmList` + `notifyClearedAlarm`)** | Verify that the FM alarm table records `clear_timestamp` (or `state: cleared`) and runs periodic reconciliation against active EMS alarm lists. | Digital Twin accumulates "phantom active alarms" indefinitely, corrupting root-cause analysis. | Enable real-time **3GPP TS 28.111 / O1 VES `notifyClearedAlarm`** streaming over Kafka PLUS an hourly **3GPP TS 28.111 (Rel-18+) `AlarmList` IOC retrieval** (formerly `getAlarmList` in `TS 28.532` <= Rel-17) active alarm snapshot reconciliation job from ENM / MantaRay / CognitiV NOS. | 3GPP TS 28.111 (Rel-18+) / TS 28.532 & O-RAN WG10 O1 |
