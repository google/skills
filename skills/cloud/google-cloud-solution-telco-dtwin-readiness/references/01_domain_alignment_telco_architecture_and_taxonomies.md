# 01: Tier-1 Telco Domain Alignment — Network Architecture, SDO Taxonomies & Cross-Domain Join Keys

## Table of Contents

- [1. Executive Summary and SDO Architectural Anchors](#1-executive-summary-and-sdo-architectural-anchors): Lines 12-33
- [2. End-to-End Tier-1 CSP Network Architecture and Taxonomy](#2-end-to-end-tier-1-csp-network-architecture-and-taxonomy): Lines 37-87
- [3. Cross-Domain Boundary Handoffs and Stitchability Keys](#3-cross-domain-boundary-handoffs-and-stitchability-keys): Lines 91-246
- [4. Domain-Specific Data Readiness References](#4-domain-specific-data-readiness-references): Lines 250-258

---

## 1. Executive Summary and SDO Architectural Anchors

When an AI agent engages with a Tier-1 Communications Service Provider (CSP)
engineer to build a **Network Digital Twin (NDT)**, the first prerequisite is
**Domain Alignment**.

Tier-1 CSP networks are massive, multi-vendor ecosystems divided across
organizational silos (RAN Engineering, Transport/IP Engineering, Optical/Outside
Plant, Core Network Engineering, and Enterprise OSS/BSS). Rather than inventing
bespoke taxonomies, this document grounds Domain Alignment directly in formal
international standards:

### 1.1 Authoritative SDO Reference Frameworks for Network Digital Twins

| Standards Body (SDO) | Specification / Document ID | Official Title & Status | Role in `google-cloud-solution-telco-dtwin-readiness` Domain Alignment |
| :--- | :--- | :--- | :--- |
| **ITU-T** | **ITU-T Rec. Y.3090** *(Feb 2022)* | *Digital Twin Network (DTN) — Requirements and Architecture* (**In Force**) | Defines the canonical **3-layer, 3-domain, double closed-loop** DTN architecture: **3 Layers** (*Physical Network Layer*, *Digital Twin Network Layer*, *Network Application Layer*), **3 Domains** (*Data Repository*, *Service Mapping Models*, *Digital Twin Network Management*), and **double closed-loop** control across open **southbound** (physical-to-twin) and **northbound** (twin-to-application) interfaces. |
| **IRTF (IETF)** | **draft-irtf-nmrg-network-digital-twin-arch** | *Network Digital Twin: Concepts and Reference Architecture* (**Active IRTF Internet-Draft**, *not an RFC*) | Network Management Research Group (NMRG) reference model defining continuous state synchronization, data collection pipelines, and closed-loop emulation challenges. |
| **TM Forum** | **IG1488** *(v1.0.0, June 2026)* | *Digital Twin Classification and Functional Model* (**TMF Guide**) | Provides the official **Digital Twin Classification Model** (replacing ad-hoc granularity tiers) across *Component Twin*, *Domain Twin*, *Cross-Domain Network Twin*, and *Service/Customer Twin*. |
| **TM Forum** | **IG1307** *(v3.0.0)* & **GB1080** *(v3.0.0)* | *Digital Twin for Decision Intelligence (DT4DI)* & *DTOps: Implementing Digital Twins* (**TMF Approved**) | Defines lifecycle operations (**DTOps**) and how AI decision intelligence binds to real-time network graph state. |
| **TM Forum** | **IG1218** *(v3.0.0)* & **IG1230** | *Autonomous Networks Business Framework (Zero-X & L0–L5)* & *AN Technical Architecture* (**TMF Approved**) | Establishes the **AN Levels L0–L5 maturity ladder** (`L0` Manual, `L1` Assisted, `L2` Partial Autonomy, `L3` Conditional Autonomy, `L4` High Autonomy, `L5` Full Autonomy). Note: **IG1218** is the *Business Framework* (Zero-Wait, Zero-Touch, Zero-Trouble goals & KEIs), while **IG1230** is the *Technical Architecture* (closed-loop domains). |
| **TM Forum** | **TR284G** & **TMF921 / TR290** | *Digital Twin & Closed Loop Automation for AN* & *Intent Management API / Common Model* | Defines how high-level business/operational **Intents (`TMF921`)** are translated via the **Intent Common Model (`TR290` / `IG1253`)** and validated inside the Digital Twin prior to network actuation. |

---

## 2. End-to-End Tier-1 CSP Network Architecture and Taxonomy

```mermaid
flowchart LR
    subgraph Domain1["1. Radio Access Network (RAN)"]
        Ant["Antenna / Sector"] --> RU["O-RU / RRU<br/>(WG4 Open FH M-Plane)"]
        RU -->|eCPRI / RoE| DU["gNB-DU / BBU<br/>(EP_F1C / EP_F1U)"]
        DU -->|F1-C / F1-U| CU["gNB-CU-CP / CU-UP<br/>(EP_NgC / EP_NgU)"]
    end

    subgraph Domain2["2. Fronthaul / Backhaul Access"]
        CSR["Cell Site Router (CSR)<br/>(Cisco NCS / Nokia 7705 / Juniper ACX)"]
        DWDM_Acc["Access DWDM / Dark Fiber / Microwave"]
    end

    subgraph Domain3["3. Aggregation & IP/MPLS Core"]
        AGG["Mobile Backhaul Aggregation Router (AGG)<br/>*(Note: Distinct from Wireline BNG)*"]
        PE["Provider Edge Router (PE)<br/>(VRFs, EVPN, L3VPN)"]
        P["Provider Core Router (P)<br/>(SR-MPLS / SRv6 / BGP-LS RFC 9552)"]
        Opt_Core["Core Optical Transport<br/>(Ciena / Infinera ROADM / OTN)"]
    end

    subgraph Domain4["4. Mobile Core (5GC SBA)"]
        UPF["User Plane Function (UPF)<br/>(N3 / N9 GTP-U, N6 IP)"]
        AMF_SMF["Control Plane CNFs<br/>(AMF, SMF, PCF, NRF TS 29.510)"]
        NWDAF["NWDAF Analytics<br/>(3GPP TS 29.520)"]
    end

    subgraph Domain5["5. OSS / BSS & Inventory"]
        EMS["Vendor EMS / SMO<br/>(Ericsson ENM, Nokia MantaRay, Samsung CognitiV NOS)"]
        CMDB["Enterprise Inventory & Service Layer<br/>(TMF639 Resource / TMF638 Service / TMF657 SLA)"]
    end

    CU -->|L2 VLAN / L3 IP| CSR
    CSR --> DWDM_Acc --> AGG --> PE
    PE <--> P
    P <--> Opt_Core
    PE -->|N3 / N9 BGP/VRF| UPF
    CU -->|N2 / NGAP| AMF_SMF
    EMS --> CMDB
```

### 2.1 Detailed Breakdown of the 5 Network Domains

| Network Domain | Physical Infrastructure | Logical / Virtual Entities | Primary Vendors | Authoritative Standards & Working Groups |
| :--- | :--- | :--- | :--- | :--- |
| **1. Radio Access Network (RAN)** | Cell Towers, Monopoles, Antennas, Open Radio Units (`O-RU` / `RRU`), Baseband Units (`BBU`), COTS Servers (vRAN/Cloud RAN). | `SubNetwork`, `ManagedElement`, `ENBFunction` (4G), `GNBDUFunction`, `GNBCUCPFunction`, `GNBCUUPFunction`, `EUtranCellFDD`/`TDD`, `NRCellDU`, `NRCellCU`, Endpoint IOCs (`EP_F1C`, `EP_F1U`, `EP_NgC`, `EP_NgU`, `EP_XnC`, `EP_XnU`), Neighbor Relations (`NRCellRelation`). | **Ericsson** (Radio System / Cloud RAN), **Nokia** (AirScale), **Samsung** (vRAN / CognitiV NOS). | • **3GPP TS 28.541** (5G NRM)<br>• **3GPP TS 28.658** (4G E-UTRAN NRM)<br>• **3GPP TS 28.622** (Generic NRM)<br>• **O-RAN Alliance**: **WG1** (Arch), **WG2** (Non-RT RIC / A1 / R1 SMO), **WG3** (Near-RT RIC & **E2 Interface**), **WG4** (Open Fronthaul C/U/S/M-Planes), **WG10** (OAM & **O1 Interface**). |
| **2. Access & Backhaul Transport** | Cell Site Routers (`CSR`), Microwave Outdoor/Indoor Units, Access Fiber Panels, Passive/Active WDM multiplexers, Boundary Clocks (`BC`). | Subinterfaces (`GigabitEthernet0/0/0.100`), IEEE 802.1Q VLAN tags (S-VLAN / C-VLAN), BFD sessions, **PTP (IEEE 1588v2 / ITU-T G.8275.1)** phase synchronization slaves, TWAMP/OWAMP probes, ITU-T Y.1731 Ethernet OAM. | **Cisco** (NCS 540/560, ASR 920), **Nokia** (7705 SAR, 7250 IXR), **Juniper** (ACX series). | • **OpenConfig** (`openconfig-interfaces`, `openconfig-vlan`, draft/vendor `openconfig-ptp`)<br>• **IEEE 1588e-2024** (`ieee1588-ptp-tt`, prefix `ptp-tt`) & **IETF RFC 8575** (`ietf-ptp`)<br>• **IEEE 802.1Q**, **ITU-T G.8275.1** (Telecom PTP Profile)<br>• **ITU-T Y.1731 / IEEE 802.1ag** (CFM). |
| **3. Aggregation, Core IP/MPLS & Optical** | Mobile Backhaul Aggregation Routers (`AGG` — *note: distinct from wireline Broadband Network Gateways / BNGs which terminate residential PPPoE/IPoE*), Provider Edge (`PE`) Chassis, Core (`P`) Routers, Pluggable Coherent Optics (`400ZR/ZR+`), ROADMs, Optical Amplifiers (`EDFA`), Transponders. | VRFs (`L3VPN`), EVPN/VXLAN bridges, MPLS LSPs, Segment Routing policies (`SR-MPLS` / `SRv6` uSIDs), BGP peers, IS-IS/OSPF areas, Optical Channels (`OCh`), OTN (`ODUk`/`OTUk`), Shared Risk Link Groups (`SRLG`). | **Cisco** (ASR 9000, Cisco 8000), **Juniper** (MX, PTX), **Nokia** (7750 SR, 7950 XRS), **Ciena** (6500, Waveserver), **Infinera**. | • **IETF RFC 8345** (Network Topology YANG)<br>• **IETF RFC 9552** (BGP-LS — *obsoletes RFC 7752*)<br>• **IETF RFC 7854** (BMP)<br>• **IETF RFC 7011** (IPFIX Traffic Matrix)<br>• **OpenROADM MSA**, **ONF TAPI**. |
| **4. Mobile Core (5GC SBA / 4G EPC)** | Data Center Racks, Bare-Metal Servers (HP/Dell), Leaf-Spine Fabric Switches, SmartNICs / DPUs (SR-IOV / DPDK). | Cloud-Native Network Functions (CNFs): **NRF** (*Network Repository Function — authoritative NF service registry*), **AMF**, **SMF**, **UPF**, **PCF**, **AUSF**, **UDM**, **NSSF**, **NEF**, **NWDAF**. Logical constructs: 5G Network Slices (`S-NSSAI`: SST + SD), DNN/APN, GTP-U Tunnels (`TEID`), PFCP Sessions (**`F-SEID`** = IP + 64-bit SEID), QoS Flows (`5QI`). | **Ericsson** (Dual-Mode 5G Core), **Nokia** (Cloud Mobile Gateway), **Mavenir**, **Cisco** (Ultra Cloud Core). | • **3GPP TS 23.501** (5GS SBA Arch)<br>• **3GPP TS 29.510** (NRF Service Discovery)<br>• **3GPP TS 29.500 / 29.5xx** (SBI OpenAPI)<br>• **3GPP TS 29.244** (PFCP N4)<br>• **3GPP TS 29.281** (GTP-U N3/N9). |
| **5. OSS / BSS & Enterprise Inventory** | Management Servers, Kafka Event Buses, Google Cloud Storage / BigQuery / Spanner Lakes. | Customer Facing Services (`CFS`), Resource Facing Services (`RFS`), Physical/Logical Resources, Geographic Sites, Trouble Tickets, Change Requests, Service Level Specifications (`SLS`/`SLO`). | **ServiceNow**, **Amdocs / Granite**, **NetBox**, **Ericsson ENM**, **Nokia NSP / MantaRay**, **Samsung CognitiV NOS**, **Cisco Crosswork**. | • **TM Forum SID (GB922)** & **ODA**<br>• **TM Forum IG1280** (3GPP-to-ODA Bridge)<br>• **TMF Open APIs**: **TMF639** (Resource Inv), **TMF638** (Service Inv), **TMF642** (Alarms), **TMF628** (PM), **TMF621** (Trouble Ticket), **TMF657** (Service Quality/SLA), **TMF664** (CNF Resource Function), **TMF674** (Geographic Site), **TMF921** (Intent).<br>• **ITU-T Rec. X.731** (Tri-State Model). |

---

## 3. Cross-Domain Boundary Handoffs and Stitchability Keys

The #1 cause of failure in Telco Digital Twin projects is **broken cross-domain
stitchability**. While each silo maintains internal tables, joining RAN tables
to IP Transport tables, or IP Transport tables to Optical and 5G Core tables,
requires **exact standard-compliant boundary join keys**.

An AI agent evaluating a customer's data estate must verify the presence of the
following **4 Cross-Domain Bridge Keys**:

### Bridge 1: RAN (`GNBDUFunction` / `GNBCUUPFunction`) <-> Access Transport (`CSR` Subinterface)

*   **Physical / Logical Reality**: The baseband unit (DU/CU or BBU) at the cell
    site connects via fiber patch cord to an Ethernet port on the Cell Site
    Router (CSR). Traffic is separated into VLANs (`F1-U` / `N3` user plane,
    `F1-C` / `N2` control plane, OAM plane).
*   **Primary Join Keys in Customer Data (Verified against `3GPP TS 28.541`)**:

    1.  **3GPP Endpoint IOC `localAddress` <-> CSR Subnet Join**:

        *   *Important Spec Rule*: `GNBDUFunction` and `GNBCUUPFunction` **do
            NOT have flat `f1cIpAddress` or `n3IpAddress` attributes** (and
            `gNBCUUPId` is an integer identifier `0..2^36-1`, not an IP
            address!).
        *   Instead, in **3GPP TS 28.541**, transport IP addresses reside inside
            dedicated **Endpoint Information Object Classes (`IOCs`)** contained
            under the function:

            *   Under `GNBDUFunction`: **`EP_F1C`** (F1 control plane) and
                **`EP_F1U`** (F1 user plane).
            *   Under `GNBCUCPFunction`: **`EP_NgC`** (N2 interface to AMF),
                **`EP_XnC`** (Xn control plane), and **`EP_F1C`**.
            *   Under `GNBCUUPFunction`: **`EP_NgU`** (N3 interface to UPF),
                **`EP_XnU`** (Xn user plane), and **`EP_F1U`**.

        *   Each `EP_*` IOC contains the **`localAddress`** attribute
            (structured IP address + VLAN ID) and optional **`remoteAddress`**.
        *   *Vendor Equivalent Note*: In Ericsson ENM exports, these transport
            endpoints are also modeled via proprietary Managed Objects
            (**`TermPointToAmf`**, **`TermPointToGNB`**, **`IpInterface`**),
            while **Nokia MantaRay NM (formerly NetAct)** uses **`LNADJGNB`** /
            **`IPNO`** / **`IVIF`**.
        *   **SQL Stitch Rule**: Join `EP_NgU.localAddress.ipAddress` (or
            Ericsson `IpInterface` IPv4/IPv6 address) against the CSR
            subinterface IP/subnet (`openconfig-interfaces:
            /interfaces/interface/subinterfaces/subinterface/ipv4/addresses/address/ip`).
    2.  **LLDP Physical Neighbor Discovery Join**: Match `openconfig-lldp`
        neighbor `system-name` / `port-id` reported by the CSR Ethernet port
        against the RAN node's `ManagedElementId` or O-RAN `o-ran-hardware`
        chassis serial number.
    3.  **Geographic Site ID (`TMF674`) + VLAN ID Join**: Match `Site_ID`
        (standardized via **TMF674 Geographic Site Management API**) + `VLAN_ID`
        (`802.1Q`) across RAN CM and Transport NMS inventories.

### Bridge 2: Access Transport (`CSR`) <-> Aggregation & IP/MPLS Core (`PE` Routers)

*   **Physical / Logical Reality**: CSR uplinks traverse microwave, leased dark
    fiber, or access DWDM rings into a Mobile Backhaul Aggregation Router
    (`AGG`) and Provider Edge (`PE`) router, where traffic enters a specific VRF
    (`L3VPN`) or EVPN instance and is encapsulated into MPLS LSPs or SRv6
    policies.
*   **Primary Join Keys in Customer Data (Verified against `IETF RFC 9552` &
    `OpenConfig`)**:

    1.  **IGP / BGP Link-State Join (`BGP-LS RFC 9552`)**: Match local interface
        IP (`local-ipv4-address`) and remote neighbor IP (`remote-ipv4-address`)
        in **BGP-LS (`RFC 9552`, obsoleting RFC 7752)** `Link NLRI` records to
        reconstruct router-to-router adjacencies.
    2.  **OpenConfig VRF Route Target (`RT`) Join**:

        *   *Important YANG XPath Rule*: In `openconfig-network-instance`, Route
            Targets do **not** live at shortened `import-rts`/`export-rts`
            paths. The exact YANG path is:

            *   `/network-instances/network-instance/config/route-distinguisher`
                (`RD`)
            *   `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/import-route-target`
                (`leaf-list` union supporting `AUTO` or `route-target` strings)
            *   `/network-instances/network-instance/inter-instance-policies/import-export-policy/config/export-route-target`

        *   **SQL Stitch Rule**: Match `export-route-target` on the ingress
            CSR/AGG VRF against `import-route-target` on the egress Core PE VRF.
    3.  **Segment Routing / TE Candidate Path Join**: Match `SR-MPLS Label
        Stack` or `SRv6 Locator / uSID` segment lists exported via **BGP-LS SR
        Policy NLRI** or **PCEP** to trace exact multi-hop forwarding paths
        across Core `P` routers.

### Bridge 3: IP/MPLS Overlay (`Routers`) <-> Optical DWDM Underlay (`ROADMs` / `OTN`)

*   **Physical / Logical Reality**: An IP router's 100G/400G coherent optical
    pluggable (`400ZR/ZR+`) connects into a transponder/muxponder on an optical
    shelf (Ciena/Infinera), which multiplexes the signal onto a specific
    wavelength (lambda / `OCh`) across fiber spans and ROADMs. A single fiber
    cut or amplifier drop in the optical underlay can simultaneously drop dozens
    of seemingly independent IP/MPLS links (**Shared Risk Link Group — SRLG**).
*   **Primary Join Keys in Customer Data**:

    1.  **IETF RFC 8345 `supporting-link` & Cross-Domain Circuit ID**: In **IETF
        RFC 8345 (`ietf-network-topology`)**, an L3 IP link explicitly
        references its underlying L1/L0 optical trail via the
        **`supporting-link`** list (`network-ref` + `link-ref`). In brownfield
        estates, match the router interface `description` string (e.g.,
        `"CKT-OPT-SITE01-SITE02-400G-01"`) against the Optical NMS (Ciena MCP /
        Nokia WaveSuite) `ServiceTrailId` or ONF TAPI `ConnectivityService` ID.
    2.  **Pluggable Transceiver Serial Number Join**: Match the coherent
        pluggable transceiver serial number in `openconfig-platform`
        (`/components/component[type=TRANSCEIVER]/state/serial-no`) against the
        optical shelf client port inventory.
    3.  **SRLG (Shared Risk Link Group) ID**: Match the `srlg-value` integer
        advertised in **BGP-LS TE Link Attributes (`RFC 9552`)** against
        physical fiber cable / conduit duct IDs in the Outside Plant (OSP) GIS
        database.

### Bridge 4: Core IP Transport (`PE` Routers) <-> 5G Core (`UPF` / `AMF` / `NRF`) & Network Slices

*   **Physical / Logical Reality**: Egress PE routers in regional data centers
    hand off GTP-U user plane traffic (`N3` from gNodeB CU-UP to UPF; `N9`
    between UPFs) and `N2` control plane traffic (SCTP/NGAP to AMF) into
    Kubernetes worker nodes hosting 5G Core CNFs.
*   **Primary Join Keys in Customer Data**:

    1.  **GTP-U Tunnel Endpoint IP (`EP_NgU`) & TEID**: Match the outer
        IPv4/IPv6 source/destination addresses of `N3`/`N9` GTP-U packets
        against the gNodeB CU-UP's **`EP_NgU.localAddress`** and the UPF's `N3`
        user-plane interface IP registered in **NRF (`3GPP TS 29.510`)** under
        **`upfInfo.interfaceUpfInfoList[interfaceType=N3].ipv4EndpointAddresses`**
        (and UPF-supported slices under **`upfInfo.sNssaiUpfInfoList`**—do
        **not** confuse with top-level `NFProfile.ipv4Addresses`, which carries
        the SBI/control-plane endpoint IP).
    2.  **PFCP Session Correlation (`F-SEID`)**: Link SMF control plane sessions
        to specific UPF forwarding rules over the `N4` interface (`3GPP TS
        29.244`) using the **Fully Qualified SEID (`F-SEID` = IPv4/IPv6
        address + 64-bit Session Endpoint Identifier `SEID`)**.
    3.  **5G Network Slice Identifier (`S-NSSAI`) & TMF Service Mapping
        (`IG1280`)**: Join RAN cell/DU slice support lists
        (**`pLMNInfoList[].sNSSAI`** per strict 3GPP TS 28.541 `PLMNInfo`
        `{plmnId, sNSSAI}`, noting that some vendor JSON/XML exports flatten
        slices into `pLMNInfoList[].sNSSAIList`) + IP Transport VRF DSCP
        markings + Core SMF/UPF (`upfInfo.sNssaiUpfInfoList`)/NWDAF session
        records via the standardized **`S-NSSAI`** (`SST` 8-bit integer
        [1=eMBB, 2=URLLC, 3=MIoT, 4=V2X, 5=HMTC, 6=HDLLC per `3GPP TS 23.501`] +
        `SD` 24-bit hex string). Per **TM Forum IG1280**, each `S-NSSAI` maps
        directly to a **`TMF638` ResourceFacingService (`RFS`)**.
    4.  **Cloud-Native Underlay Join (`NRF` -> `kube-state-metrics v2` ->
        Bare-Metal Host -> ToR Switch)**:

        *   Query **NRF (`TS 29.510`)** `NFProfile` to map `nfInstanceId` and
            SBI `ipv4Addresses` / `fqdn` to Kubernetes Pod IP / FQDN.
        *   Join Pod IP to **Kubernetes `kube-state-metrics` v2.x**
            `kube_pod_info` labels: **`pod`**, **`namespace`**, **`node`**,
            **`host_ip`**, **`pod_ip`**, **`uid`** *(Note: do NOT use legacy
            cAdvisor/kubelet `pod_name` / `container_name` labels removed in
            Kubernetes 1.16 or non-standard `node_name` aliases!)*.
        *   Join bare-metal worker `node` / SmartNIC PCI address (`SR-IOV VF`)
            to Top-of-Rack (ToR) data center switch port via **LLDP
            (`openconfig-lldp`)**.

---

## 4. Domain-Specific Data Readiness References

Once State 1 Domain Alignment is recorded (see `SKILL.md` §2), load only the
in-scope domain reference(s) and active posture playbook indexed in `SKILL.md`
§3.1–§3.2:

*   **Domain 1 (RAN — `3GPP` / `O-RAN`)**: Reference `02`
*   **Domains 2 & 3 (Transport, Routing & Optical — `OpenConfig` / `IETF` / `TAPI`)**: Reference `03`
*   **Domains 4 & 5 + 7-Pillar Audit Matrix (5GC, CaaS, OSS/BSS & Privacy)**: Reference `04`
