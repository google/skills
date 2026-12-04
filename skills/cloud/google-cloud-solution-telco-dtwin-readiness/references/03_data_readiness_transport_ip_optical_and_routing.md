# 03: Transport, IP/MPLS Routing & Optical Upstream Data Readiness — Vendors (Cisco, Juniper, Nokia, Ciena) & Open Standards (OpenConfig YANG, BGP-LS RFC 9552, BMP RFC 7854, IPFIX & PTP G.8275.1)

## Table of Contents

- [1. Executive Summary and Dual-Layer Architecture](#1-executive-summary-and-dual-layer-architecture): Lines 14-38
- [2. Major Transport, Optical Vendors, and SDN Controllers](#2-major-transport-optical-vendors-and-sdn-controllers): Lines 42-53
- [3. Device Configuration, Inventory, Timing, and Topology Standards (`OpenConfig`, `IETF YANG`, `IEEE 1588`)](#3-device-configuration-inventory-timing-and-topology-standards-openconfig-ietf-yang-ieee-1588): Lines 57-72
- [4. Control Plane Routing State (`BGP-LS`, `BMP`) and Traffic Matrices (`IPFIX`)](#4-control-plane-routing-state-bgp-ls-bmp-and-traffic-matrices-ipfix): Lines 76-128
- [5. Performance Management (PM), Optical Transceivers, and Active SLA Probes (`TWAMP`, `OWAMP`, `Y.1731`)](#5-performance-management-pm-optical-transceivers-and-active-sla-probes-twamp-owamp-y1731): Lines 132-201
- [6. Upstream Data Readiness Prescription Guide for AI Agents](#6-upstream-data-readiness-prescription-guide-for-ai-agents): Lines 205-217

---

## 1. Executive Summary and Dual-Layer Architecture

The **Transport Network** (spanning Cell Site Routers, Access Ethernet Rings,
Mobile Backhaul Aggregation Routers, IP/MPLS Core Routers, and DWDM/OTN Optical
Underlays) connects tens of thousands of RAN cell sites to regional 5G Core data
centers.

In a Tier-1 CSP, Transport data operates across **two distinct layers
simultaneously**:

1.  **The Logical / Control Plane Layer (Overlay)**: L3 IP subinterfaces, VRFs
    (`L3VPN`), EVPNs, dynamic routing protocols (**IS-IS**, **OSPF**, **BGP**),
    Traffic Matrices (**IPFIX / NetFlow**), and traffic engineering tunnels
    (**SR-MPLS**, **SRv6**, **RSVP-TE**).
2.  **The Physical, Timing & Optical Layer (Underlay)**: Router chassis,
    linecards, pluggable coherent optics (`400ZR/ZR+`), **PTP / SyncE Phase
    Synchronization (`ITU-T G.8275.1`)**, and multi-vendor **DWDM Optical
    Transport Networks (`OTN` / `ROADMs` / `Wavelengths` / `SRLG` Fiber
    Spans)**.

This document codifies the vendor SDN controllers, OpenConfig/IETF/IEEE YANG
paths, control-plane routing feeds (**BGP-LS RFC 9552** & **BMP RFC 7854**),
traffic matrices (**IPFIX RFC 7011**), active SLA probes (**TWAMP RFC 5357**,
**OWAMP RFC 4656**, **ITU-T Y.1731**), and **Upstream Prescription Guides**
required for Transport Data Readiness.

---

## 2. Major Transport, Optical Vendors, and SDN Controllers

Modern Tier-1 CSP transport networks are orchestrated by hierarchical **SDN
Transport Controllers** and **Path Computation Elements (PCE)** that stream
structured telemetry to Google Cloud:

| Vendor | Network OS & Hardware | SDN Controller / Management Suite | Configuration & Topology Export | Performance, QoS & Timing Telemetry Export | Control Plane / Routing & Traffic Export |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Cisco** | **IOS-XR** (ASR 9000, Cisco 8000, NCS 5500/540), **IOS-XE** (ASR 920) | **Cisco Crosswork Network Controller (CNC)** & **Cisco NSO (Network Services Orchestrator)** | **OpenConfig / Native YANG** via NETCONF/RESTCONF or NSO CDB (Configuration Database) JSON dumps. | **gNMI Streaming Telemetry** (Pipeline / Telegraf collectors -> Kafka -> Pub/Sub) + **TWAMP / IPSLA** + **PTP G.8275.1** state. | **BGP-LS (RFC 9552)** & **BMP (RFC 7854)** via Crosswork Optimization Engine (COE) / OpenBMP + **IPFIX / NetFlow v9**. |
| **Juniper** | **Junos OS / Junos Evolved** (MX Series, PTX Series, ACX Series) | **Juniper Paragon Automation** *(formerly NorthStar Controller)* | **Junos XML / OpenConfig YANG** models via NETCONF or Paragon Topology API (REST/JSON). | **gNMI / JTI (Junos Telemetry Interface)** streaming GPB/JSON over gRPC + **RPM (TWAMP)** + **Y.1731 CFM** + **PTP state**. | **BGP-LS (RFC 9552)** & **PCEP** exported from Paragon Pathfinder + **Inline IPFIX / J-Flow**. |
| **Nokia** | **SR OS** (7750 SR, 7950 XRS, 7705 SAR, 7250 IXR) | **Nokia Network Services Platform (NSP)** | **Nokia MD-CLI / OpenConfig YANG** via gNMI/NETCONF or NSP Inventory REST APIs. | **gNMI Streaming Telemetry** + **OAM SAA (Service Assurance Agent / TWAMP / Y.1731)** + **IEEE 1588 PTP / SyncE** via NSP. | **BGP-LS**, **BMP**, and **NRC-P (Network Resource Controller - Packet)** topology streams + **cflowd (IPFIX)**. |
| **Ciena / Optical** | **WaveLogic** transponders, **6500 Packet-Optical**, **Waveserver** | **Ciena Manage, Control and Plan (MCP)** *(or Nokia WaveSuite / Infinera Transcend)* | **ONF TAPI (Transport API)** JSON, **OpenROADM YANG**, or MCP REST API inventory exports (`Equipment`, `PhotonicMedia`, `OTNTrails`). | Optical power levels (`Rx/Tx dBm`), Pre-FEC Bit Error Rate (`BER`), Chromatic Dispersion (`CD`), Optical SNR (`OSNR`) via gNMI/REST. | Optical path computation & **Shared Risk Link Group (`SRLG`)** tables exported via MCP Northbound API. |

---

## 3. Device Configuration, Inventory, Timing, and Topology Standards (`OpenConfig`, `IETF YANG`, `IEEE 1588`)

To achieve **Transport Data Readiness**, the customer's BigQuery/GCS estate must
contain structured device state and topology conforming to **OpenConfig**,
**IETF YANG**, and **IEEE 1588** standards.

### 3.1 Mandatory OpenConfig, IETF & IEEE YANG Modules (Verified XPaths)

| YANG Module | Exact Verified XPath / Schema Path | Meaning & Role in Digital Twin | Essential Attributes Required for Readiness | Primary Spec Reference |
| :--- | :--- | :--- | :--- | :--- |
| **`openconfig-platform`** | `/components/component` | Hardware inventory tree (`CHASSIS` -> `LINECARD` -> `PORT` -> `TRANSCEIVER`). | `name` (`0/RSP0/CPU0`, `Optics0/0/0/1`), `type`, `serial-no`, `part-no`, `oper-status` (**ITU-T X.731**), `parent`. Builds internal hardware containment hierarchy. | OpenConfig Platform v0.13+ |
| **`openconfig-interfaces`** | `/interfaces/interface` & `/subinterfaces/subinterface` | Physical ports and logical L2/L3 subinterfaces (`802.1Q` VLANs). | `name` (`HundredGigE0/0/0/0.100`), `description` (circuit ID / remote neighbor), `admin-status`, `oper-status`, **`ifindex`** (**Crucial Join Key to IPFIX / NetFlow tables!**), `ipv4/addresses/address/ip`, `vlan-id`. | OpenConfig Interfaces v2.4+ |
| **`openconfig-network-instance`** | `/network-instances/network-instance` | Virtual routing and forwarding tables (`DEFAULT`, `L3VRF`, `L2VSI/EVPN`). | `name` (`VRF_5G_UPF_SLICES`), `type`, `config/route-distinguisher` (`RD`), `interfaces/interface`.<br>**Verified Route Target (`RT`) XPaths**:<br>• `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/import-route-target`<br>• `.../config/export-route-target` *(leaf-list union supporting `AUTO` or RT strings — reject shortened/fabricated RT paths!)*. | OpenConfig Network Instance v0.14+ |
| **`openconfig-lldp`** | `/lldp/interfaces/interface/neighbors/neighbor` | Link Layer Discovery Protocol (`IEEE 802.1AB`) physical L2 neighbor discovery. | `local-interface`, `system-name` (Remote router/DU hostname), `port-id` (Remote port name), `chassis-id`, `management-address` (**Authoritative physical cable join key**). | IEEE 802.1AB / OpenConfig LLDP |
| **`ieee1588-ptp-tt` / `ietf-ptp`** *(plus draft/vendor `openconfig-ptp`)* | IEEE `ieee1588-ptp-tt` (prefix `ptp-tt`): `/ptp/instances/instance/` (`default-ds`, `parent-ds`, `current-ds`, `time-properties-ds`, `ports/port`)<br>IETF RFC 8575 `ietf-ptp`: `/ptp/instance-list[instance-number]/` (`default-ds`, `parent-ds`, `current-ds`, `time-properties-ds`, `port-ds-list`) | Phase & Frequency Timing Synchronization (`IEEE 1588v2` / **`ITU-T G.8275.1`** Telecom Profile). | **Exact Data-Set Placement**:<br>• Local clock quality: **`default-ds/clock-quality/clock-class`** (`6` = PRTC/GNSS locked T-GM; `7` T-GM / `135` T-BC = in-spec G.8275.1 holdover; `140/150/160/165/248` = degraded holdover / out-of-spec / free-run).<br>• Grandmaster quality: **`parent-ds/grandmaster-clock-quality/clock-class`** and `parent-ds/grandmaster-identity`.<br>• Traceability flags: **`time-properties-ds/time-traceable`** and **`time-properties-ds/frequency-traceable`**.<br>• Offset: **`current-ds/offset-from-master`** (nanoseconds).<br>*(Note: **`ieee1588-ptp-tt`** [IEEE 1588e-2024] targets PTPv2.1/IEEE 1588-2019 alongside IETF RFC 8575 **`ietf-ptp`** [PTPv2.0]; `openconfig-ptp` is a draft/vendor extension, not a published OpenConfig release.)* | ITU-T G.8275.1, IEEE 1588e-2024 (`ieee1588-ptp-tt`) & IETF RFC 8575 (`ietf-ptp`) |
| **`ietf-network-topology`** | `/networks/network/node` & `/networks/network/link` | Multi-layer SDN topology graph (`IETF RFC 8345`). | `network-id` (`l3-isis`, `optical-underlay`), `node-id`, `termination-point` (`tp-id`), `link-id`, `source`, `destination`, and **`supporting-link`** (explicitly maps L3 IP links to underlying L1/L0 Optical DWDM trails!). | IETF RFC 8345 & RFC 8346 |

---

## 4. Control Plane Routing State (`BGP-LS`, `BMP`) and Traffic Matrices (`IPFIX`)

Static configuration files cannot tell an agent how traffic actually flows or
reroutes during a fiber cut. **Data Readiness requires live control-plane
routing feeds and traffic matrices:**

### 4.1 BGP Link-State (`BGP-LS` — `IETF RFC 9552`, obsoleting RFC 7752)

BGP-LS extracts the internal link-state database (LSDB) from **IS-IS** and
**OSPF** interior gateway protocols and streams structured NLRI records to
collectors (GoBMP, OpenBMP, pmacct, or SDN controllers) sinking to
BigQuery/PubSub:

*   **Node NLRI**: Router ID, IS-IS System ID, Hostname, Segment Routing
    Node-SID (`SRGB` / `SRv6 Locator`).
*   **Link NLRI**: Local/Remote Router IDs, Local/Remote Interface IPs, **IGP
    Metric**, **TE Default Metric**, **Maximum Link Bandwidth**, **Unreserved
    Bandwidth**, **Admin Groups (Link Color / Affinity)**, and **Shared Risk
    Link Group (`SRLG`) IDs**.
*   **SR Policy / Candidate Path NLRI**: Ordered Segment Lists (exact MPLS label
    stack or SRv6 `uSID` list traversed from ingress CSR/PE to egress Core PE).

### 4.2 BGP Monitoring Protocol (`BMP` — `IETF RFC 7854`)

While BGP-LS tracks internal IGP/TE topology, **BMP** monitors external and
internal BGP routing tables (`L3VPN / VPNv4 / VPNv6 / EVPN` prefixes):

*   Streams **Peer Up / Peer Down** events (instant detection of BGP session
    flaps between CSRs, PEs, and 5G Core UPFs).
*   Streams **Adj-RIB-In (Pre-Policy & Post-Policy)** and **Local-RIB**: Allows
    the Digital Twin to know exactly which PE router is advertising which 5G
    Core UPF subnet or RAN CSR subnet, and which next-hop path is currently
    active vs. backup.

### 4.3 Network Traffic Matrices (`IPFIX` — `IETF RFC 7011` / `NetFlow v9` / `sFlow`)

Topology and interface byte counters alone cannot answer *"If Core Link A fails
or gets congested, which specific 5G slices, enterprise VPNs, or destination
prefixes will reroute onto Link B?"* Answering blast-radius and
traffic-engineering simulation questions requires **Flow-Level Traffic
Matrices**:

*   **Mandatory IPFIX Information Elements (IEs)**:

    *   `sourceIPv4Address` / `sourceIPv6Address` (`IE 8 / 27`) &
        `destinationIPv4Address` / `destinationIPv6Address` (`IE 12 / 28`)
    *   `ingressInterface` (`IE 10`) & `egressInterface` (`IE 14`) — **joined
        directly to `openconfig-interfaces` via `ifindex`!**
    *   `bgpSourceAsNumber` (`IE 16`), `bgpDestinationAsNumber` (`IE 17`),
        `bgpNextHopIPv4Address` (`IE 18`)
    *   `ipDiffServCodePoint` (`DSCP` — `IE 195`) & `mplsTopLabelStackSection`
        (`IE 70`)
    *   `octetDeltaCount` (`IE 1`) & `packetDeltaCount` (`IE 2`)

---

## 5. Performance Management (PM), Optical Transceivers, and Active SLA Probes (`TWAMP`, `OWAMP`, `Y.1731`)

### 5.1 Streaming Telemetry via gNMI (`SAMPLE` vs. `ON_CHANGE`) & Optical Transceiver Paths

*   **`ON_CHANGE` Subscriptions**: Sub-second notifications for interface state
    (`oper-status: UP -> DOWN`), BFD session state, PTP `clock-class`
    degradation, and BGP neighbor state.
*   **`SAMPLE` Subscriptions (10s / 30s / 60s cadence)**:

    *   **Interface Counters**: `/interfaces/interface/state/counters`
        -> `in-octets`, `out-octets`, `in-discards` (buffer congestion drops),
        `in-errors`, `in-fcs-errors` (physical CRC faults).
    *   **QoS Queue Counters**:
        `/qos/interfaces/interface/output/queues/queue/state` ->
        `transmit-octets`, `dropped-pkts` per DSCP / Traffic Class.
    *   **Coherent Optical & OTN FEC State (`openconfig-terminal-device`)**:

        *   `/components/component/optical-channel/state`: `input-power` (Rx
            dBm), `output-power` (Tx dBm), **`laser-bias-current`** (aggregate
            laser bias current via `oc-transceiver:optical-power-state`),
            `chromatic-dispersion` (ps/nm), `polarization-mode-dispersion`,
            `osnr`, and **`pre-fec-ber`** / `post-fec-ber` (*Pre-Forward Error
            Correction Bit Error Rate* — early indicator of fiber degradation
            before post-FEC frame drops occur!).
        *   `/terminal-device/logical-channels/channel/otn/state`: OTN-layer
            `pre-fec-ber`, `q-value`, `fec-uncorrectable-blocks`,
            `errored-seconds` *(OTN framing/FEC counters only; optical power and
            laser bias are hardware component metrics modeled under
            `/components/component/`, not under OTN logical channels)*.

    *   **Per-Lane Physical Transceiver State (`openconfig-platform-transceiver`)**:

        *   `/components/component/transceiver/physical-channels/channel/state`:
            Per-lane **`laser-bias-current`** (mA), `output-power`, and
            `input-power` for multi-lane pluggable optics (`QSFP-DD`, `OSFP`,
            `400ZR/ZR+`).

### 5.2 Active Synthetic SLA Probes: `TWAMP` vs. `OWAMP` & `ITU-T Y.1731` Carrier Ethernet OAM

Passive interface counters cannot measure latency or jitter across an IP/MPLS or
Carrier Ethernet path. Tier-1 CSPs run continuous active synthetic probes:

1.  **L3 IP/MPLS Probes — `TWAMP` (`RFC 5357`) vs. `OWAMP` (`RFC 4656`)**:

    *   **TWAMP (Two-Way Active Measurement Protocol — RFC 5357)**: Measures
        **round-trip (two-way)** delay, round-trip jitter (IPDV), and packet
        loss ratio between a Session-Sender (e.g., CSR) and Session-Reflector
        (e.g., Core PE) per DSCP class (`EF` for VoNR/URLLC, `AF41` for video).
    *   **Measuring True One-Way Delay**: Because asymmetric routing and queuing
        are common in mobile backhaul, true **one-way delay** requires either
        **OWAMP (RFC 4656)** OR **PTP-synchronized TWAMP timestamps** where both
        sender and reflector are phase-locked to `ITU-T G.8275.1` (<= +/- 1.5 us
        accuracy).

2.  **L2 Carrier Ethernet Access Rings — `ITU-T Y.1731` / `IEEE 802.1ag` CFM
    (Connectivity Fault Management)**:

    *   In metro access rings where CSRs connect via L2 Ethernet (EVPN-VPWS /
        VPLS / QinQ), IP-layer TWAMP may not be instantiated on intermediate L2
        switches. Instead, operators run hardware-assisted **ITU-T Y.1731
        Ethernet OAM** between Maintenance End Points (`MEPs`):

        *   **`ETH-CC` (Continuity Check)**: Sub-second (`3.3ms` / `10ms`)
            heartbeat detecting L2 link/ring failures.
        *   **`ETH-DM` (Frame Delay Measurement)**: Two-way (`DMM`/`DMR`) and
            one-way (`1DM`) hardware-timestamped Ethernet frame delay and Frame
            Delay Variation (`FDV` / jitter).
        *   **`ETH-LM` / `ETH-SLM` (Synthetic Loss Measurement)**: Frame loss
            ratio (`FLR`) measured via synthetic OAM frames (`SLM`/`SLR`) per
            VLAN / Priority Code Point (`802.1p PCP`).

---

## 6. Upstream Data Readiness Prescription Guide for AI Agents

When an AI agent audits a customer's Google Cloud data estate for Transport &
Optical readiness, it checks the **6 Mandatory Transport Criteria** below:

| Readiness Audit Check | How the Agent Verifies Readiness in BigQuery / GCS | Impact if Missing | Exact Upstream Prescription (What to Request from Transport / Optical NMS Teams) | Primary Spec Reference |
| :--- | :--- | :--- | :--- | :--- |
| **1. Physical Layer 2 Neighbor Discovery (`LLDP`)** | Check for an LLDP neighbor table containing `local_router`, `local_interface`, `remote_system_name`, and `remote_interface`. | Cannot verify physical cable connectivity between RAN Baseband Units (`DU/CU`), Cell Site Routers (`CSR`), and Aggregation switches. | **Cisco Crosswork / Nokia NSP / Juniper Paragon**: Enable **gNMI `ON_CHANGE` / daily export** for `/lldp/interfaces/interface/neighbors/neighbor` across all CSR, AGG, and PE routers. | IEEE 802.1AB / OpenConfig LLDP |
| **2. Dynamic IGP / TE Topology & Path State (`BGP-LS RFC 9552`)** | Check for BGP-LS link and node tables containing `local_node_id`, `remote_node_id`, `igp_metric`, `te_metric`, `srlg_list`, and `sr_sid_list`. | Digital Twin only knows static ports; cannot determine actual multi-hop routing paths, traffic engineering detours, or failover routes during outages. | Deploy a **BGP-LS collector** (GoBMP, OpenBMP, or export directly from **Cisco Crosswork COE / Juniper Paragon Pathfinder / Nokia NSP**) streaming `Link NLRI` and `SR Policy NLRI` JSON records into Google Cloud Pub/Sub -> BigQuery. | IETF RFC 9552 (BGP-LS) |
| **3. Spec-Accurate VRF Route Targets (`import-route-target`)** | Check if router VRF tables export `route-distinguisher` AND `/inter-instance-policies/import-export-policy/config/import-route-target` & `export-route-target`. | **CRITICAL BLOCKER FOR BRIDGE 2**: Cannot match ingress CSR/AGG VRFs to egress Core PE VRFs or isolate 5G slices (`S-NSSAI`). | Request nightly/streaming **YANG state exports** for `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/` (or **Cisco NSO / Nokia NSP L3VPN Service Inventory REST API** dumps). | OpenConfig Network Instance v0.14+ |
| **4. IP-to-Optical Underlay Mapping (`supporting-link` / `SRLG`)** | Check for a cross-connect table linking L3 Router Interfaces (`HundredGigE0/0/0/0`) to Optical DWDM Trails (`OCh` / `OTUk`) or Shared Risk Link Groups (`SRLG`). | **CRITICAL BLOCKER FOR CROSS-DOMAIN RCA**: A single optical fiber cut will appear as 50 separate, unexplainable IP router outages. | **Ciena MCP / Nokia WaveSuite / Granite CMDB**: Export the **IP-to-Optical Cross-Domain Trail Inventory** (`RFC 8345 supporting-link` or matching Router Transceiver Serial Numbers in `openconfig-platform` against Optical `ServiceTrailId` and fiber `SRLG` IDs). | IETF RFC 8345 & ONF TAPI |
| **5. Flow Traffic Matrices (`IPFIX`) & Active SLA Probes (`TWAMP` / `Y.1731`)** | Verify ingestion of `IPFIX` flow records keyed by `ifIndex`, plus active **TWAMP** (L3) and **ITU-T Y.1731 `ETH-DM`/`ETH-SLM`** (L2) delay/jitter/loss tables. | Cannot simulate traffic rerouting impact during link failures or detect "gray failures" (links that are `UP` but delaying/dropping 5G VoNR packets). | Export aggregated **IPFIX 5-min traffic matrices** (`src/dst subnet, ingress/egress ifIndex, DSCP, bytes`) AND **TWAMP / Y.1731 SAA probe results** from **Nokia NSP / Cisco Crosswork / Juniper RPM**. | IETF RFC 7011, RFC 5357 & ITU-T Y.1731 |
| **6. Timing & Synchronization Lock State (`ITU-T G.8275.1` PTP)** | Verify ingestion of fresh (non-stale) router/boundary-clock PTP state (`default-ds/clock-quality/clock-class`, `parent-ds/grandmaster-clock-quality/clock-class`, `time-properties-ds/time-traceable`, `current-ds/offset-from-master`). | Timing holdover expiry or GNSS jamming on transport routers causes widespread downstream 5G TDD cell crashes that get mis-attributed to RAN hardware. | Enable **gNMI / NETCONF streaming** for **`ieee1588-ptp-tt`** (IEEE 1588e-2024, root `/ptp/instances/instance/`) or **`ietf-ptp`** (RFC 8575, root `/ptp/instance-list[instance-number]/`) — or draft/vendor `openconfig-ptp` — across `default-ds`, `parent-ds`, `current-ds`, and `time-properties-ds` on all CSRs, Boundary Clocks, and Aggregation routers. | ITU-T G.8275.1, IEEE 1588e-2024 & IETF RFC 8575 |
