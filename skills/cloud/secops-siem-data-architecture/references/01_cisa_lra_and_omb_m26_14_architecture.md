# CISA Logging Reference Architecture (LRA) & OMB Memorandum M-26-14 Blueprint

<!-- disableFinding(LINE_OVER_80) -->

Architectural design patterns, policy crosswalks, and CyberScope Agency Logging Plan matrices grounded in **OMB Memorandum M-26-14** (May 22, 2026) and CISA's **Logging Reference Architecture (LRA)** (August/September 2026).

## Contents

* [1. Policy Supersession and Outcome-Driven Architecture](#1-policy-supersession-and-outcome-driven-architecture): Lines 14-39
* [2. CISA LRA Collection and Routing Topologies (Section 5.4)](#2-cisa-lra-collection-and-routing-topologies-section-54): Lines 40-59
* [3. CyberScope Agency Logging Plan Checklist (90-Day Deliverable)](#3-cyberscope-agency-logging-plan-checklist-90-day-deliverable): Lines 60-66
* [4. Statutory Boundary (FCEB vs. DoD-NSS vs. FedRAMP-IL5) and Specialized Regimes](#4-statutory-boundary-fceb-vs-dod-nss-vs-fedramp-il5-and-specialized-regimes): Lines 67-127

## 1. Policy Supersession and Outcome-Driven Architecture

### A. Formal Rescission of OMB M-21-31

* **OMB M-26-14 Formally Rescinds M-21-31**: Replaces legacy `EL0-EL3` tiers with two operational pillars:
  1. **CEM (Continuous Event Monitoring)**: Real-time detection of anomalous behavior, ATT&CK-mapped alert coverage, automated triage, and continuous asset visibility (`>= 6m` hot searchable).
  2. **THIRF (Threat Hunting, Investigation, Response, and Forensics)**: Retrospective cross-source pivoting, provenance preservation, root-cause analysis, and attack-path reconstruction (`>= 12m` M-26-14 / `18m` Joint CSI retrievable).
* **Mandatory Federal Deadlines**:
  * **`90 Days` Post-LRA Publication**: Submit a **CyberScope Agency Logging Plan** detailing baseline coverage, risk decisions, and topologies.
  * **`320 Days`**: Achieve **Advanced (`Level 3`)** maturity (App. C).

### B. The M-21-31 Transition Bridge (Table A-2 Crosswalk)
`100%` of legacy `EL1-EL3` log sources map into the 9 mandatory LRA Baseline Categories and Google SecOps UDM:

| LRA Mandatory Baseline Category (App. D.13) | Legacy Tier | Target Google SecOps UDM Event Types | Operational Pillar Role (CEM vs. THIRF) |
| :--- | :--- | :--- | :--- |
| **1. Identity & Authentication** | EL1 / EL2 | `USER_LOGIN`, `USER_LOGOUT`, `USER_UNCATEGORIZED` | **CEM**: Detect password spraying, impossible travel, MFA bypass.<br>**THIRF**: Trace stolen PRT / session token replay across cloud & on-prem. |
| **2. Network & Perimeter Visibility** | EL1 / EL2 | `NETWORK_CONNECTION`, `NETWORK_DNS`, `NETWORK_HTTP`, `NETWORK_FLOW` | **CEM**: Alert on C2 beaconing, DNS tunneling, rogue east-west RDP/SMB.<br>**THIRF**: Reconstruct lateral movement hops and exfiltration byte counts. |
| **3. Object & Data Access** | EL2 / EL3 | `FILE_READ`, `FILE_CREATION`, `FILE_DELETION`, `FILE_COPY`, `RESOURCE_READ` | **CEM**: Detect mass share encryption or sensitive bucket enumeration.<br>**THIRF**: Identify exact exfiltrated files and staging directories. |
| **4. Privileged Access & Admin Activity** | EL1 / EL2 | `USER_CHANGE_PERMISSIONS`, `GROUP_MODIFICATION`, `RESOURCE_PERMISSIONS_CHANGE` | **CEM**: Alert on rogue Domain Admin / `cluster-admin` / Global Admin grants.<br>**THIRF**: Audit privilege escalation chains and GPO modifications. |
| **5. Endpoint & Workload Process** | EL1 / EL2 | `PROCESS_LAUNCH`, `PROCESS_INJECTION`, `REGISTRY_MODIFICATION`, `SERVICE_CREATION` | **CEM**: Detect LOTL binaries (`ntdsutil`, `vssadmin`, `netsh`).<br>**THIRF**: Full process tree ancestry (`principal.process` to `target.process`). |
| **6. Security Tool Alerts & Telemetry** | EL1 | `ALERT`, `SCAN_VULN_HOST`, `SECURITY_RESULT` | **CEM**: Fuse EDR, NDR, and WAF alerts into composite detections.<br>**THIRF**: Correlate suppressed/low-severity alerts across 12-month history. |
| **7. Cloud & SaaS Control Plane** | EL2 / EL3 | `RESOURCE_CREATION`, `RESOURCE_DELETION`, `SETTING_CREATION` (`GCP_CLOUDAUDIT`, `AZURE_AD`, `AWS_CLOUDTRAIL`) | **CEM**: Detect OAuth secret injection (`T1098.001`), IAM key creation, log shutoff.<br>**THIRF**: Reconstruct control-plane persistence after on-prem eviction. |
| **8. High-Value Assets (HVAs) & Tier-0** | EL1 / EL3 | All UDM Event Types joined with `ENTITY_CONTEXT` (`TIER_0_HVA`) | **CEM**: Zero-tolerance alerting on Tier-0 PKI, DCs, and databases.<br>**THIRF**: Mandatory Asset Owner sign-off before alert closure (`AA26-237A`). |
| **9. IoT, OT & Edge Appliances** | EL3 | `STATUS_UPDATE`, `GENERIC_EVENT`, `NETWORK_CONNECTION` | **CEM**: Out-of-band monitoring of non-EDR appliances (routers, VPNs, PLCs).<br>**THIRF**: Detect firmware tampering (`Line Dancer`) and ladder logic edits. |

## 2. CISA LRA Collection and Routing Topologies (Section 5.4)

CISA LRA Section 5.4 replaces legacy **SIEM-First** architectures with three **Source-Appropriate Collection** patterns:

### Pattern 1: Repository-First Architecture

* **Topology**: `Log Sources -> OpenTelemetry / Bindplane OP -> Low-Cost Object/Columnar Lake (GCS / BigQuery) -> Selective Analytic Pull to SIEM`.
* **Best For**: High-volume, low-signal infrastructure logs (allow-all VPC Flow Logs, CDN access logs, debug traces); cuts SIEM ingest by `60-80%`.

### Pattern 2: Dual Replication Architecture (Recommended Standard)

* **Topology**: `Log Sources -> Bindplane OP Edge Collector -> [Fork 1: Google SecOps (UDM + Raw, 365d Hot)] + [Fork 2: GCS WORM Bucket Lock (Raw Archive)]`.
* **Best For**: All 9 mandatory LRA baseline categories (`Identity`, `Endpoint`, `Cloud Audit`, `DNS`, `Firewall`, `HVAs`, `OT/Edge`).
* **Architectural Advantage**: (1) **Zero Compromises on CEM Speed** (`100%` UDM hot-indexed in Google SecOps for sub-second YARA-L alerting and `365-day` hot search included in base ingestion), and (2) **100% Chain-of-Custody Veracity** (simultaneous **GCS Bucket Lock WORM** write satisfies `18-120m` compliance using Cloud Storage Archive tiering; see https://cloud.google.com/storage/pricing).

### Pattern 3: Selective Feeds with Edge Enrichment

* **Topology**: `Log Sources -> Bindplane OP (Stateful Filtering, Deduplication, Redaction, & CMDB Tagging) -> Downstream Analytics`.
* **Best For**: Dropping state-flush firewall noise (`TCP R/RA`), stripping duplicate heartbeats, and attaching CISA CDM `HWAM`/`SWAM` tags at the edge.

## 3. CyberScope Agency Logging Plan Checklist (90-Day Deliverable)

1. **Executive Governance Charter**: Transition from M-21-31 to M-26-14 designating `CISO`, `CAIO` (M-25-21), and AOs.
2. **Dataflow & Storage Tiering Diagram**: Dual Replication topology showing hot searchable (`>= 6m` mandated; `12m` via Google SecOps) and retrievable (`>= 12m` mandated; `18m+` via GCS WORM) retention.
3. **CDM Denominator Reconciliation Table**: Daily automated comparison of active log-emitting endpoints against CDM `HWAM`/`SWAM` (`>= 80%` Level 2; `>= 90%` Level 3 Advanced).
4. **Realistic Gap & Exception Register (App. C.1 / E.13)**: Compensating controls and milestones for legacy enclaves (serial OT PLCs via Bindplane Store-and-Forward or SaaS webhook SLAs).

## 4. Statutory Boundary (FCEB vs. DoD-NSS vs. FedRAMP-IL5) and Specialized Regimes

### A. Statutory Boundary: Civilian FCEB (`OMB M-26-14`) vs. DoD/DoW/IC/NSS (`EO 14028` / `NSM-8`) vs. `FedRAMP High` / `DISA IL5` Reciprocity

* **Civilian FCEB Only (`44 U.S.C. § 3502` vs. `§ 3553(e)` / `§ 3552(b)(6)` Exemption)**: `OMB M-26-14`, `OMB M-21-31`, `OMB M-25-21`, `CISA LRA`, `CISA CDM (HWAM/SWAM)`, and `90-day CyberScope reporting` bind **only civilian FCEB agencies** and exclude DoD/DoW, Military Services (Army, Navy, USAF, USMC), Combatant Commands, IC, and National Security Systems (`NSS`).
* **The `EO 14028 Section 8` -> `NSM-8 Section 1(f)` DoD/NSS Fork**: Presidential `EO 14028 Sec. 8` forked into OMB/CISA for FCEB and **National Security Memorandum 8 (`NSM-8 Sec. 1(f)`, Jan 2022)** for DoD/IC/NSS. Anchor DoD/DoW/Service architectures on binding **Title 10 / DoD / CNSS authorities**:
  1. **Event Logging, SIEM & SOAR**: **DoD Zero Trust Pillar 7 (`7.1.1`/`7.1.2`) & Pillar 6 (`6.4.1`)**, **CNSSI 1015 (*Enterprise Audit Management*)**, and **NSA/DoD *Priority Logs for SIEM Ingestion* (May 2025)**.
  2. **Audit Retention (`AU-11`) & CSO Offboarding Export**: **DISA DoD CC SRG v1r5 / CSP SRG V1R7 (30 June 2026) / DoD RMF `AU-11`** and **CNSSI 1253** (`>= 1y` total / `>= 90d` online; `18m` Five Eyes/NSA Joint CSI; `5y` NSS/SAMI under `CNSSI 1253`; `3y`/`5y`/`10y` NATO `LMA6-1`). Per `CSP SRG V1R7 Sec. 5.2.3 & 5.7`, the CSP retains `AU-2` audit content for the `AU-11` period, shares it with the Mission Owner, and **exports all Mission Owner data and relevant `AU-2`/`AU-11` audit logs in a standard, nonproprietary format upon CSO termination/offboarding**.
  3. **Continuous Monitoring & Cyberspace Defense (`DTM-24-001`)**: **DoDI 8530.01 Cybersecurity Service Provider (`CSSP`)**, **`DTM-24-001` (Feb 27, 2024 - `DCD` / `BCD` / `MCD` / `CSP` Cyber Defense)**, **Army Regulation `AR 25-2`** (`AUNP 2.0`), and Joint Cyber Command and Control (`JCC2`) / CSSP telemetry rollups to `USCYBERCOM` / `JFHQ-DODIN`.
  4. **Asset Coverage & OT Security**: **DoD Zero Trust Pillar 2 (Device)** inventories (`ACAS`, `HBSS / ESS`, passive OT `NPE` under **`OT ZT 2.1.1`**) and **NSA/DoD `CSI_HARDENING_OT_WITH_ZT` (Oct 2026)**.
  5. **AI Governance & Insider Threat (`CNSSD 504`)**: **DoD Responsible AI (RAI) Strategy (CDAO)**, **CNSSD 504 / EO 13587 DODIN User Activity Monitoring (`UAM`, `PM-12`, `AT-2(2)`, `V1R7 Sec. 6.8`)**, and **`OT ZT 5.4.1` Outcome 2**.
* **`FedRAMP High` vs. `DISA DoD CC SRG v1r5` (Sept 2025) & `Cloud Service Provider (CSP) SRG V1R7` (30 June 2026) Cloud Reciprocity, `SCCA`/`CNAP` Architecture & `CNSSI 1253 HHx` Control Crosswalk (`cyber.mil/dccs/dccs-documents`)**:
  * **Authoritative DoD/DoW Cloud Baseline Formulas & SRG Split (`DoD SRG Control Crosswalk v1.0` & `CSP SRG V1R7 Sec. 1.1, 3.7, 4.4, 6.4`)**:
    - `CSP SRG V1R7` (30 June 2026, "Developed by DISA for the DoW") splits CSP/CSO Provisional Authorization (`PA`) requirements from Mission Owner technical requirements (governed by **`Cloud Computing Mission Owner SRG`**). CSPs in continuous monitoring must submit a **POA&M within `30d`** and transition within **`6-12m`** (`Sec. 4.4`), and mitigate **Critical/High findings within `30d`** and **Moderate within `90d`** (`Sec. 6.4`).
    - **`IL4 (Mod)`** = `FedRAMP Moderate (Rev. 5)` + `DoD FedRAMP+ Overlay (Table D-1)` + `DoD GRRs`
    - **`IL4 (High)`** = `FedRAMP High (Rev. 5)` + `DoD FedRAMP+ Overlay (Table D-1)` + `DoD GRRs` *(Per `V1R7 Sec. 5.10.2`, `IL4` and `IL5` baselines cover all `NIST SP 800-171` controls for DIB `CUI`/`CDI` except **`CM-7(4)`** and **`IR-2(1)`**).*
    - **`IL5 (NSS)`** = `FedRAMP High (Rev. 5)` + `DoD FedRAMP+ Overlay (Table D-1)` + **`CNSSI 1253 HHx Baseline with NSS Controls`** + `DoD GRRs`
    - **`IL6 (Classified)`** = `IL5 (NSS)` + **`CNSSI 1253 Attachment 5 Classified Overlay`**
  * **DISA DCCS Architecture (`SCCA FRD v2.9`, `CNAP Reference Design`, & `Mission Owner PA-to-ATO CRM`)**:
    1. **Secure Cloud Computing Architecture (`SCCA FRD v2.9` - `BCAP`, `VDSS`, `VDMS`, `TCCM`)**:
       - **`BCAP` / `ICAP`**: North-south perimeter inspection and flow logging between the DISN (`NIPRNet`/`SIPRNet`) and CSP boundary.
       - **`VDSS`**: In-cloud WAF, TLS inspection, and IDS/IPS packet analysis (`Zeek`/`Suricata`/NGFW).
       - **`VDMS`**: In-cloud host management (`ACAS`/EDR) and **centralized log aggregation/analytics (`Bindplane OP` -> `Google SecOps` + DoD Component `CSSP`)**.
       - **`TCCM`**: Out-of-band privileged identity, CAC/PKI (`DoDI 8520.02` `SC-17` & `DODI 8520.03` Credential Strength `C`/`D`/`E`), and PAM session recording (`AU-14`).
    2. **Cloud Native Access Point (`CNAP Reference Design` - Zero Trust Alternative to Hardware `BCAP`)**:
       - Direct Zero Trust internet access to `IL4`/`IL5` workloads without `BCAP` hair-pinning (`DoD ZT Pillar 5 & 7`), enforcing `C2C`, CAC/FIDO2 mTLS, proxy inspection, and streaming to **Google SecOps** and **`DoDI 8530.01` Cybersecurity Service Provider (`CSSP`)**.
    3. **Mission Owner (`MO`) Customer Responsibility Matrix (`CRM`), `PA`-to-`ATO` Handoff, `1-Hour` Incident Reporting & Automated Split-Key Forensics (`V1R7 Sec. 6.2`)**:
       - **CSP (`Google Cloud Assured Workloads IL4/IL5` `PA`)**: Owns physical/hypervisor/control-plane security (`NIST SP 800-193` platform firmware verification with VM/hypervisor configured to `disable/halt/stop execution` on integrity compromise [`Sec. 5.2.2.6`]) and exposes `GCP_CLOUDAUDIT` (`ADMIN_READ`), `AXT`, and `KAJ`.
       - **Mission Owner (`MO` via `VDMS`)**: Configures customer-controlled `DATA_READ`/`DATA_WRITE` audit logs, guest OS/container `STIG` audit policies, and app logs.
       - **Accredited DoD `CSSP` (`DoDI 8530.01`) & `V1R7 Sec. 6.2` `1-Hour` IR / Split-Key Forensics**: Receives a continuous read-only SIEM feed (`AU-9(6)`, `AU-16(2)`, `IR-4(8)`/`(14)`) to maintain the **`ATO`**. Under `V1R7 Sec. 6.2.2-6.2.3`, CSPs submit **initial incident reports within `1 hour`** of initial validity triage (`1h` PII breach; UTC timestamps): **`IL2-IL5` shared CSOs** report to **DHS `US-CERT` + `DIBNet` (`http://dibnet.dod.mil/`, `DFARS 252.239-7010` `ICF` via DoW ECA cert or `DCISE@DC3.mil`) + `MCD CSSP` (`JIMS`)**, whereas **`IL4-IL6` dedicated DoW infrastructure** reports **directly to `USCYBERCOM` / `JFHQ-DODIN`**. Per `Sec. 6.2.4.1-6.2.4.3` (`IR-4`, `IR-5(1)`, `SI-3(10)`, `SI-12`, `NISTIR 8006`), provide automated split-key forensic capture (VM state, memory, drive images, logs, `pcap`) encrypted with U.S. Government-exclusive keys.
  * **Control-by-Control Uplift Table (`FedRAMP High` / `IL4` -> `IL5 (NSS)` & `IL6 Classified`, `CC SRG v1r5` & `CSP SRG V1R7 Table D-1`)**:

| NIST 800-53r5 Control | Control Name | Baseline Selection | DoD `DSPAV` / `FedRAMP+` Parameter (`CC SRG v1r5` & `CSP SRG V1R7`) & Google SecOps Implementation |
| :--- | :--- | :---: | :--- |
| **`AU-5(1)`** | **Storage Capacity Warning** | **DoD `FedRAMP+` at `IL4-Mod`+** *(FR High in civilian)* | MO `DSPAV`: alert at **`75%` capacity or 1 mo before impact** (`V1R7 Table D-1` permits **`"CSP/CSO may use FedRAMP value"`** with `MA-6` & `PS-4`). Satisfied by elastic managed storage in Google SecOps + Bindplane OP `otelcol_exporter_queue_size`. |
| **`AU-9(5)` & `AU-9(6)`** | **Dual Auth (`AU-9(5)`) & Read-Only Audit (`AU-9(6)`)** | **`IL5 (NSS)` & `IL6`** *(Blank at FR High & IL4)* | Enforce **dual authorization** before deleting/moving audit records (`AU-9(5)`) and **read-only access** (`AU-9(6)`) via **GCS Bucket Lock (`WORM`) + IAM Dual-Control** and Google SecOps read-only auditor RBAC. |
| **`AU-14`, `14(1)`, `14(3)`** | **Session Audit (`AU-14`), Start-Up (`14(1)`), & Remote View (`14(3)`)** | **`IL5 (NSS)` & `IL6`** *(Blank at FR High & IL4)* | Record and remotely view user/admin session activity from start-up via **DoW OT ZT `1.4.1`/`1.5.1` PAM recording**, **`KUBERNETES_AUDIT` `RequestResponse` on `pods/exec`**, and **`ICS 500-27` / `CNSSD 504` UAM**. |
| **`AU-16`, `16(1)`, `16(2)`** | **Cross-Org Audit Logging, Identity (`16(1)`), & Sharing (`16(2)`)** | **`IL5 (NSS)` & `IL6`** *(Blank at FR High & IL4)* | Preserve individual identity across org boundaries and share audit records with external DoD cyber centers via **`DoDI 8530.01` Cybersecurity Service Provider (`CSSP`) / `JFHQ-DODIN` rollups** and Google SecOps `principal.namespace`. |
| **`AU-6(8)` & `AU-6(9)`** | **Full-Text Command Analysis (`6(8)`) & Non-Tech Correlation (`6(9)`)** | **`IL6 (Classified)`** *(Blank at IL4/IL5)* | Full-text indexing/search of privileged commands (`Windows 4688`, `PowerShell 4104`, `Linux AuditD execve` `-e 2`) in Google SecOps UDM (`target.process.command_line`). |
| **`MA-5(1)` to `MA-5(5)`** | **Remote Maintenance & Digital Escort Logging (`V1R7 Sec. 5.17`)** | **`MA-5(1)`**: `IL4`<br>**`MA-5(2)`-`(4)`**: `IL6`<br>**`MA-5(5)`**: `IL4-IL6` | Log **escort and escorted IDs, escorted country of origin and citizenship, command results (`success`/`failure`), and settings changed** (`AT-3` U.S. citizen escorts, no RDP proxy, prior written DISA AO approval for view-only, **EAR Country Group D [`15 CFR 740`] barred**). |
| **`IR-4(3)` & `IR-4(8)`** | **Continuity (`4(3)`) & External Correlation (`4(8)`)** | **`IL5 (NSS)` & `IL6`** *(Blank at FR High & IL4)* | `IR-4(3)` `DSPAV` follows **`CJCSM 6510.01B` App. A Enc. B**; `IR-4(8)` correlates incident data with **the National Manager (`DIRNSA`) through the Federal Cyber Center / DoD CSSP / `USCYBERCOM`**. |
| **`IR-4(12)`, `4(13)`, `4(14)`** | **Malware/Forensics (`12`), Behavior (`13`), & Formal SOC (`14`)** | **`IL5 (NSS)` & `IL6`** *(Blank at FR High & IL4)* | Mandates a formal **SOC (`IR-4(14)`)**, behavioral analysis (`IR-4(13)`), and malware/forensic analysis (`IR-4(12)`), satisfied by **Google SecOps Composite Detections + SOAR + Mandiant/VirusTotal GTI**. |
| **`SI-4(23)` & `SI-4(24)`** | **Host Devices (`4(23)`) & IOCs (`4(24)`)** | `SI-4(23)`: `IL4+`<br>`SI-4(24)`: **`IL5 (NSS)` & `IL6`** | `SI-4(23)` requires host EDR across all in-scope system components; `SI-4(24)` mandates automated IOC ingestion (**Google SecOps `GCP_THREATINTEL` & `OT ZT 7.5.1`/`7.5.2`**). |
| **`SI-7(8)`, `7(9)`, `7(10)`** | **Integrity Audit (`8`), Boot Verification (`9`), & Firmware (`10`)** | **`IL5 (NSS)` & `IL6`** *(Blank at FR High & IL4)* | Boot verification and firmware protection across all capable hosts and hypervisors (`NIST SP 800-193` halt on compromise per `V1R7 Sec. 5.2.2.6`) alerting **`ISSO/ISSM`** (**ESXi `TPM 2.0` `execInstalledOnly=TRUE`**, **BMC Redfish**, **OT EWS FIM `OT ZT 4.4.3`**). |
| **`CA-7(3)`, `7(5)`, `7(6)`** | **CONMON: Trend (`3`), Consistency (`5`), & Automation (`6`)** | **`IL5 (NSS)` & `IL6`** *(Blank at FR High & IL4)* | Automated continuous monitoring trend and consistency analysis across controls via Google SecOps dashboards and scheduled SOAR playbooks. |
| **`AC-7`, `IA-5(1)`, `PS-3(4)`, `SA-9(5)`, `SC-12(6)`, `SC-18(3)`/`(4)`** | **Lockouts (`AC-7`), MFA (`IA-5(1)`), U.S. Persons/Soil (`PS-3(4)`, `SA-9(5)`), KMS (`SC-12(6)`), Mobile Code (`SC-18`)** | **DoD `FedRAMP+` Overlay (`Table D-1`)** | `AC-7`: lock privileged accounts after **`3` failed attempts at `IL2/IL4/IL5`** (`5` `SIPR token` at `IL6`, admin unlock; `10` attempts / `30m` auto-unlock for rate-limited nonprivileged users); `IA-5(1)`: **`>= 15` chars** quarterly (`DODI 8520.03` MFA Strength `C`/`D`/`SIPR`); `PS-3(4)`/`SA-9(5)`: **all CSP staff with system access are admins** (`Tier 1` `IL2`, `Tier 3` `IL4/IL5`, `Tier 3+classified` & `Tier 5` key cyber at `IL6`; exempt from `DoDM 8140.03` under `AT-3`) on U.S. soil (**Assured Workloads** + **`AXT`** + **FIPS 140-3 L3 HSM `CMEK` [`SC-12(6)`]** + **`NIST SP 800-88 Rev 2` cryptographic erase [`MP-6(3)`/`(8)`]**); `SC-18(3)`/`(4)`: block mobile code & prompt on embedded-code Office/email docs (`IL5/IL6`). |

### B. Consolidated Matrix of Specialized Federal, IC/SAP, NATO, DIB, SLED & Critical Infrastructure Logging Standards

| Standard / Authority | Target Customer & Mission Scope | Mandatory Retention (`AU-11`) | Unique Logging & Review Invariants | Google SecOps + GCS WORM Architectural Play |
| :--- | :--- | :--- | :--- | :--- |
| **1. IRS Pub 1075** (`Sec. 9.3.2` / `Ex. 7`) | **FTI:** IRS, Treasury, SSA, State Revenue, Unemployment, Child Support, & Medicaid (`SLED`). | **`7 Years` (`84m`)** | Log all FTI access (`AU-2`/`AU-12`), weekly/monthly review (`AU-6`), SysAdmin vs. Auditor separation (`AU-9`). | **Dual Replication (`Pattern 2`):** `365d` hot SecOps + **`7-year` GCS Archive Bucket Lock (`WORM`)**. |
| **2. FBI CJIS Policy** (`v5.9.4` / `v6.0`, `Sec. 5.4` / `AU`) | **CJI:** FBI, DOJ (`DEA`, `ATF`, `USMS`), DHS, DoD LE (`DC3`, `NCIS`, `CID`), State/Local Police & Courts. | **`>= 1 Year`** *(or until legal holds clear)* | `NIST 800-53r5`: **weekly audit review (`AU-6`)**, clocks synced within **`100ms` (`AU-8`)**, log all CJI access/queries. | **Zero Cold Storage Needed:** Default **`365-day` hot indexed tier** satisfies `1-year` `AU-11`; ms UTC skew rules verify `AU-8`. |
| **3. `ICS 500-27`, `CNSSD 504`, `JSIG` (`DoDM 5205.07`), & NATO (`V1R7 Sec. 5.15`)** | **IC, `SAPs`, `TS/SCI` / Gray Cloud** (National Security & Intelligence Enclaves) & **NATO CIS (`NCCA` Layer)**. | **`5 Years`** (`CNSSI 1253`/`JSIG` & `NS CIS`)<br>**`10 Years`** (`CTS CIS`)<br>**`3 Years`** (`NC/NR/NU CIS`) | **CI & Insider Threat (`CNSSD 504`)**: `UAM`, session recording, **USB & print spool logging**, `CDG` logs. **NATO (`LMA6-1` / `CSC-LOG-02-06`)**: `POS2-10` dedicated admin servers, `IAM8-2`/`IAM8-5` disable on termination or deployment `> 30d`. | **3-to-10-Year CI & Coalition Lookback:** Pair `365d` hot SecOps Entity Graph (badge/HR/print/USB) with **`3/5/10-year` BigQuery / GCS WORM**. |
| **4. CISA `BOD 25-01` & `SCuBA` (`ScubaGoggles`)** | **All FCEB Agencies** & SLED/DoD for **Google Workspace (`GWS`)** and **Microsoft 365 (`M365`)**. | **`>= 3m` Searchable / `>= 12m` Retrievable** + **`18m` Gemini** (`GWS.GEMINI.3.2v1`) | All 6 `GWS.COMMONCONTROLS.14.1v1` feeds (`WORKSPACE_ACTIVITY`), 30 `13.1v1` rules (`WORKSPACE_ALERTS`), `GWS.GEMINI.3.1v1`/`3.2v1` (`18m`), `GWS.ASSUREDCONTROLS.1.1v1`/`1.2v1`, and **M365 Purview (`MailItemsAccessed`, `FileDownloaded`, `SignInLogs`)**. | **Native 1P GWS + M365 Ingestion:** SecOps ingests `WORKSPACE_ACTIVITY` & `WORKSPACE_ALERTS` natively (`365d` hot) and normalizes M365 `OFFICE_365` + `AZURE_AD`. |
| **5. DFARS `252.204-7012(e)`, `CMMC 2.0`, & `800-171r3`/`800-172`** | **DIB** primes/subs & **GOCO Army Ammunition Plants/Depots** handling `CUI` / `CDI`. | **`90 Days` Post-Report Hold** (`7012(e)`) + **`1 Year`** (`CMMC`) | **72-Hour `DIBNet` Report + 90-Day Hold:** Preserve images, pcaps, and logs **`>= 90 days`** post-report for **`DC3`** forensics; off-system immutable storage (`800-172 3.3.2e`). | **Immutable Evidence Vault:** Stream DIB / GOCO telemetry to SecOps (`IL5` / FR High) + GCS WORM for `800-172` and `DC3` holds. |
| **6. CMS `MARS-E v2.2` / `ARC-AMPE` & `HIPAA`** (`45 CFR § 155.1210`) | **Healthcare:** HHS/CMS, **VA (`Directive 6500`)**, **DHA**, 50 State Medicaid (`MES`) / Exchanges. | **`6 Years` (HIPAA)** to **`10 Years` (`MARS-E`)** | Retain ePHI access logs and security audit trails for **`6 to 10 years`** for False Claims Act and Medicaid fraud lookbacks. | **10-Year WORM Archive:** Route security events to SecOps (`365d` hot) and replicate ePHI access logs to **10-year GCS Archive WORM**. |
| **7. NERC `CIP-007-6` (`R4`) & `CIP-008-6`** | **BES & Hydropower OT:** DOE, `BPA`, `WAPA`, `TVA`, **U.S. Army Corps of Engineers (`USACE`)**. | **`90 Consecutive Calendar Days`** (`CIP-007-6 R4.3`) | **Statutory daily FERC civil penalties**: log all login attempts and detected malware (`R4.1`) and **formally review logs every `15 calendar days` (`R4.4`)**. | **15-Day SOAR Sign-Off:** Run a scheduled **Google SecOps SOAR playbook** every 14 days to summarize BES logs and record auditor sign-off. |
| **8. NARA `GRS 3.2`** (`Items 030, 031, 035, 050`) | **All Federal Agencies** (`44 U.S.C. Ch. 31`). | **`3 Years` Post-Closure (`050`)** / **`6 Years` (`031`)** | **Item `031`**: **`6 years`** post-account-termination; **Item `050`**: **`3 years`** post-incident-closure for confirmed breach records. | **Case-Linked Legal Hold:** Export confirmed SOAR incident case logs into a dedicated GCS bucket with a **`3-year` post-closure lock**. |

*For the Automated `AU-6` & `NERC CIP-007-6 R4.4` Periodic Audit Review SOAR Playbook Pattern (`7-Day` / `15-Day` Cadence), see [03_zero_trust_visibility_cdm_and_ai_governance.md](03_zero_trust_visibility_cdm_and_ai_governance.md).*
