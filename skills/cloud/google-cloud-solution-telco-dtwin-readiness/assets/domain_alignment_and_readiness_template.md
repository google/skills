# Google Cloud Solution Telco Network Digital Twin — Domain Alignment & 7-Pillar Data Readiness Report (`google-cloud-solution-telco-dtwin-readiness`)

*   **Customer / CSP Domain:** `[CSP Name / Regional Operating Unit]`
*   **Date of Assessment:** `[YYYY-MM-DD]`
*   **Target Twin Classification (`TM Forum IG1488`):** `[Component Twin | Single-Domain Twin | Cross-Domain End-to-End Network Twin | Service & Customer Experience Twin]`
*   **Autonomous Network Target (`TM Forum IG1218`):** `[AN Level 3 (Conditional Autonomy) | AN Level 4 (High Autonomy / Predictive Intent-Driven Closed Loop)]`
*   **Customer Data Estate Posture:** `[Posture A: Greenfield | Posture B: Brownfield Raw | Posture C: Brownfield Curated]`

---

## 1. State 1: SDO Domain Alignment & Multi-Vendor Matrix

| Telco Network Domain | In Scope? | Primary Equipment Vendors | Upstream EMS / SMO / SDN Controller | Authoritative SDO Standards & Schemas |
| :--- | :---: | :--- | :--- | :--- |
| **1. Radio Access Network (RAN)** | `[Yes/No]` | `[Confirmed Vendors]` | `[Confirmed EMS / SMO]` | `[In-scope RAN schemas (e.g., 3GPP TS 28.541, TS 28.552, TS 28.111, O-RAN WG3/WG4/WG10)]` |
| **2. Access & Backhaul Transport** | `[Yes/No]` | `[Confirmed Vendors]` | `[Confirmed Transport Controller]` | `[In-scope Transport schemas (e.g., OpenConfig, IEEE 1588e-2024 / RFC 8575, G.8275.1, Y.1731, TWAMP)]` |
| **3. Core IP/MPLS & Optical Underlay** | `[Yes/No]` | `[Confirmed Vendors]` | `[Confirmed IP/Optical Controller]` | `[In-scope Core/Optical schemas (e.g., RFC 9552, RFC 8345, RFC 7854, IPFIX, TAPI)]` |
| **4. Mobile Core (5GC SBA) & CaaS** | `[Yes/No]` | `[Confirmed Vendors]` | `[Confirmed 5GC / CaaS Platform]` | `[In-scope 5GC/CaaS schemas (e.g., TS 29.510 NRF upfInfo, TS 29.244, TS 28.552, kube-state-metrics v2)]` |
| **5. Enterprise OSS / BSS & Service** | `[Yes/No]` | `[Confirmed Platforms]` | `[Confirmed CMDB / OSS]` | `[In-scope OSS schemas (e.g., TM Forum IG1280, TMF639/638/642/657/621/674)]` |

---

## 2. State 2: 7-Pillar Data Readiness Scorecard

*Contiguous Scoring Rubric: 🔴 **RED (`< 50.0%`)** = Blocker | 🟡 **YELLOW
(`50.0% to < 95.0%`)** = Partial / Pilot Ready | 🟢 **GREEN (`>= 95.0%`)**
= AN Level 4 Production Ready*

| Readiness Pillar | Score (`%`) | Status (`🔴/🟡/🟢`) | Key Finding & Verified SDO Evidence |
| :--- | :---: | :---: | :--- |
| **Pillar 1: Intra-Domain Entity Completeness & Vocabulary Discovery (`CM`)** | `[XX.X%]` | `[🔴/🟡/🟢]` | `[Summary of NRM/OpenConfig hierarchy completeness and TMF639 relationshipType discovery]` |
| **Pillar 2: Cross-Domain Bridge Integrity (`Bridges 1-4 Stitchability`)** | `[XX.X%]` | `[🔴/🟡/🟢]` | `[Bridge 1 (EP_NgU <-> CSR), Bridge 2 (CSR <-> PE VRF RT), Bridge 3 (IP <-> Optical SRLG), Bridge 4 (PE <-> 5GC UPF upfInfo)]` |
| **Pillar 3: Temporal Sync & Active Alarm Clearance Lifecycle (`PM / FM`)** | `[XX.X%]` | `[🔴/🟡/🟢]` | `[UTC normalization, ROP cadence alignment, and notifyClearedAlarm + hourly TS 28.111 AlarmList IOC reads (getAlarmList <= Rel-17)]` |
| **Pillar 4: Service, Slice & SLA Overlay (`TMF638 / TMF657 / TMF621`)** | `[XX.X%]` | `[🔴/🟡/🟢]` | `[Unidirectional CFS -> RFS (S-NSSAI) -> Resource (TMF639) linkage + quantitative TMF657 SLOs]` |
| **Pillar 5: Cloud-Native Virtual-to-Physical CaaS Mapping (`Telco Cloud`)** | `[XX.X%]` | `[🔴/🟡/🟢]` | `[5GC NRF nfInstanceId -> kube-state-metrics v2 (pod, node, pod_ip) -> SR-IOV/DPDK -> ToR Switch LLDP]` |
| **Pillar 6: Subscriber Privacy, CPNI Pseudonymisation & Governance** | `[XX.X%]` | `[🔴/🟡/🟢]` | `[FCC CPNI (47 U.S.C. § 222 & 47 CFR Part 64 Subpart U) / GDPR: HMAC-SHA256 rotating salts, 8-digit IMEI TAC, Uber H3 Res 8/9 k >= 5]` |
| **Pillar 7: Bitemporal Topology (`SCD Type-2`) & Timing Lock (`G.8275.1`)** | `[XX.X%]` | `[🔴/🟡/🟢]` | `[SCD Type-2 valid_from/valid_to CM history + fresh ITU-T G.8275.1 PTP default-ds/clock-quality/clock-class & time-properties-ds telemetry]` |

---

## 3. In-Situ Read-Only BigQuery SQL Remediations (Fixable Without Upstream Changes)

*   **Remedy 1 (`[e.g., Bitwise nCI Parentage Extraction]`):** `[Read-only CTE SQL snippet from scripts/module_2a_ran_normalization_query.sql]`
*   **Remedy 2 (`[e.g., UNNEST(pLMNInfoList) sNSSAI / Ericsson Split PCI]`):** `[Read-only CTE SQL snippet from scripts/module_2a_ran_normalization_query.sql]`

---

## 4. Itemized Upstream Data Acquisition / Delta Request Tickets

### Ticket 1: `[Target Upstream Platform -- e.g., Ericsson ENM / Cisco Crosswork / Ciena MCP]`

*   **Blocking Pillar / Bridge:** `[e.g., Pillar 2 -- Bridge 1 (RAN to CSR Stitchability)]`
*   **Authoritative Specification:** `[e.g., 3GPP TS 28.541 §4.3.15-22]`
*   **Exact Managed Objects / YANG XPaths / Open APIs to Export:**

    *   `[e.g., Add EP_F1C, EP_F1U, EP_NgC, EP_NgU (localAddress.ipAddress, vlanId) and IpInterface MOs to ENM cmedit export profile]`

*   **Required Cadence & Sink:** `[e.g., Daily Bulk CM XML + real-time notifyMOIAttributeValueChanges to GCS / PubSub]`
