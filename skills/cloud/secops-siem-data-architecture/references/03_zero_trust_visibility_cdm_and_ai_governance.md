# Zero Trust Visibility (IT & DoW OT), CDM Denominators & AI Governance

<!-- disableFinding(LINE_OVER_80) -->

This module synthesizes **CISA Zero Trust Maturity Model v2.0** (April 2023), **NSA Cybersecurity Information Sheet `CSI_HARDENING_OT_WITH_ZT`** (*Hardening Department of War [DoW] Critical Operational Technology [OT] Environments with Zero Trust [ZT] Principles*, `U/OO/6070841-26 | PP-26-4325`, October 8, 2026), **CISA Continuous Diagnostics and Mitigation (CDM)** asset denominators (`HWAM`/`SWAM`/`MNGEVT`), **OMB Memorandum M-25-21**, **EO 14409 / EO 14434**, and **CISA LRA Sections 5.5 and 10**.

---

## 1. Zero Trust Maturity Model v2.0 & DoW OT Zero Trust Cross-Cutting Visibility

In both **CISA's Zero Trust Maturity Model v2.0** (April 2023 - structured across **5 Pillars** [`Identity`, `Devices`, `Networks`, `Applications & Workloads`, `Data`], **3 Cross-Cutting Capabilities** [**`Visibility and Analytics`**, **`Automation and Orchestration`**, and **`Governance`**], and **4 Maturity Stages** [**`Traditional` -> `Initial` -> `Advanced` -> `Optimal`**]) and the **DoD/DoW Zero Trust Framework** (7 pillars, 45 capabilities, and 84 OT Target-Level Activities distilled into 26 high-impact activities in **NSA `CSI_HARDENING_OT_WITH_ZT`**), **`Visibility and Analytics`**, **`Automation and Orchestration`**, and **`Governance`** are foundational cross-cutting capabilities across every pillar. A SIEM/SOAR architecture cannot achieve Zero Trust `Advanced`/`Target` or `Optimal` maturity if it treats IT, Cloud, Mobility (`MDM`), and OT telemetry as disconnected silos.

| Zero Trust Pillar (CISA ZTMM v2.0 / DoW ZT) | Traditional / Initial Maturity | Advanced / DoW OT Target Maturity (320-Day Mandate) | Optimal Zero Trust Maturity |
| :--- | :--- | :--- | :--- |
| **Identity / User (`OT ZT 1.1.1-1.8.1`)** | Static Active Directory / IdP login logs; shared/local "must-run" OT accounts. | Continuous risk-based authentication (`USER_LOGIN`), phishing-resistant MFA (`1.3.1`), PAM session recording for third-party/OEM vendors (`1.4.1`, `1.5.1`), and smart controller `view` vs. `change` role separation (`1.7.1`). | Real-time Entity Risk Scoring dynamically adjusts PBAC/ABAC Conditional Access policies and triggers automated SOAR session revocation upon anomalous behavior. |
| **Devices (`OT ZT 2.1.1-2.7.1`)** | Periodic vulnerability scans; unmanaged BYOD/IoT/OT blind spots. | Daily ingestion of **CDM HWAM/SWAM** and **passive OT Non-Person Entity (NPE) inventories (`2.1.1`)** into SIEM Entity Graph (`ENTITY_CONTEXT`), **proxy-based Comply-to-Connect (`C2C`, `2.2.1`)** for agentless OT hardware, and OT EDR/IDS (`2.7.1`). | Continuous cryptographic attestation (TPM 2.0 AIK health) fused with real-time EDR behavioral telemetry (`PROCESS_LAUNCH`) and automated device config verification (`2.6.2`). |
| **Applications & Workloads (`OT ZT 3.1.1, 3.3.1`)** | Basic web server logs; container and PLC ladder logic internals opaque. | Comprehensive Cloud Audit (`GCP_CLOUDAUDIT`), Kubernetes RBAC/exec (`KUBERNETES_AUDIT`), OAuth Service Principal (`T1098.001`) monitoring, and **OT Application/Code Inventory (`3.1.1`)** with unused PLC logic disabled (`3.3.1`). | Immutable runtime workload observability, ephemeral container pre-recycle log capture, and cryptographic PLC ladder logic hash verification before/after maintenance windows. |
| **Data (`OT ZT 4.1.1, 4.4.1, 4.4.3, 4.4.5`)** | No visibility into sensitive file access, OT historians, or EW staging. | Object-level access auditing (`FILE_READ`, `FILE_COPY`, DLP `4.4.1`), **OT Data Tagging (`4.1.1`)**, **OT Database Inventory (`4.4.5`)**, and **SIEM-integrated File Integrity Monitoring (`4.4.3`)** on Engineering Workstations (CAD drawings, SOPs, PLC code). | Continuous data-in-use/in-motion classification tags fused with egress volume baselines to halt unauthorized bulk exfiltration. |
| **Networks & Environment (`OT ZT 5.3.1-5.4.3`)** | Perimeter firewall logs only; flat IT/OT networks; active scan disruption risk. | **OT Plane (`5.3.1`)**, **Base/Camp/Post/Station (`B/C/P/S`, `5.3.2`)**, and **Micro-Segmentation (`5.4.1`)** validated safely via **passive SPAN/TAP monitoring (`5.3.1`)** so Purdue Level 0/1 devices are never disrupted; time-sensitive OT data in transit protected via enclaves/brokers (`5.4.3`). | Full east-west packet/flow visibility (`NETWORK_FLOW`) and **CTI-driven SIEM/SOAR enforcement (`7.1.2`, `7.5.1`, `7.5.2`)** across Enterprise IT, Operational IT, and Process Control planes. |

### B. Purdue Levels 0-3.5 Passive SPAN/TAP ICS Ingestion, Unidirectional Time Sync & 72-Hour Diode/DMZ Disk Buffer Sizing

* **Passive SPAN/TAP ICS Protocol Normalization (`OT ZT 5.3.1` & `7.1.2`)**: Never run active scans against Purdue Level 0/1 PLCs/RTUs. Use hardware optical TAPs or switch SPAN ports feeding **Zeek / Corelight / Dragos / Nozomi / Claroty** (`BRO_JSON`, `DRAGOS`, `NOZOMI_GUARDIAN`, `CLAROTY_CTD`) sensors to normalize **Modbus (`TCP/502`)**, **Siemens `S7comm` (`TCP/102`)**, **DNP3 (`TCP/20000`)**, and **EtherNet/IP (`TCP/44818`)** into Google SecOps UDM.
* **Unidirectional IT-to-OT Time Synchronization (`NTP` `UDP/123` / `PTP`, Joint CSI Aug 2024)**: Per the August 2024 Joint CSI (*Best Practices for Event Logging and Threat Detection*), time synchronization in UTC ISO 8601 (`2026-10-21T01:38:00.000Z`) must flow **strictly unidirectionally from the Enterprise IT / Stratum-1 GPS reference clock into the OT enclave (or from an isolated OT GPS primary reference clock), and NEVER from OT back into IT**, preventing adversaries from abusing time-sync channels for cross-zone C2 or timestomping OT Sequence-of-Events (`SOE`) logs.
* **Level 3.5 OT DMZ Unidirectional Data Diode & 72-Hour Persistent Buffer Sizing (`OT ZT 5.4.3`)**: Place a hardened **Bindplane OP** collector in the **Level 3.5 OT DMZ** behind the unidirectional optical data diode with persistent disk queuing (`file_storage` / `sending_queue`) sized for a **72-hour (3-day) tactical WAN outage** via `Persistent_Buffer_GB = Daily_OT_Volume_GB x 3 days x 1.25`.

---

## 2. CISA CDM HWAM/SWAM & DoW OT NPE Inventory (`2.1.1`) as the Coverage Denominator

A critical architectural law established in **OMB M-26-14 Appendix B (Requirement 4)**, **Appendix C**, and **NSA `CSI_HARDENING_OT_WITH_ZT` (`OT ZT Activity 2.1.1`)** is that **an organization cannot measure or claim logging maturity without an authoritative asset and account denominator**.

### A. The Denominator Rule (IT, IoT & Agentless OT NPEs)

* Centralized **CISA CDM HWAM (Hardware Asset Management)**, **SWAM (Software Asset Management)**, and **DoW OT Non-Person Entity (`NPE`, `OT ZT 2.1.1`)** repositories (populated via Snipe-IT, ServiceNow, and **passive OT network discovery** from Dragos, Nozomi, Claroty, or Zeek) must be updated **at least daily** and ingested into the SIEM as entity context (`SNIPE_IT`, `DRAGOS`, `NOZOMI_GUARDIAN`, `CLAROTY_CTD`).
* Per **NSA `OT ZT 2.1.1`, `1.1.1`, `3.1.1`, and `4.4.5`**, the OT baseline must record asset criticality, operational function, make/model, OS/firmware version, IP/MAC, physical location, authorized ports/protocols, interoperating Enterprise/Operational IT applications (`3.1.1`), OT databases (`4.4.5`), and all **local, shared, "must-run", and service accounts (`1.1.1`)** targeted for migration or decommissioning (`1.2.1`).
* Logging coverage percentage is strictly calculated as:
  `Coverage_% = (Unique_Active_Assets_Emitting_Required_Baseline_Logs_in_SIEM / Total_Active_IT_OT_IoT_Assets_Recorded_in_HWAM_SWAM_and_OT_NPE) x 100`
* **Enforcing CISA LRA Section 7 Dual-Layer Schema Design**: Proving zero telemetry blind spots requires both asset-level coverage (`>= 90%` daily active heartbeats) and field-level schema fidelity under **CISA LRA Section 7 Dual-Layer Schema Design** (simultaneous Schema-on-Write **UDM normalization** into semantic entities + **unaltered raw log (`raw_log`) preservation** and GCS Bucket Lock WORM archival so zero vendor-specific fields are dropped to schema over-flattening).

### B. M-26-14 Appendix C Maturity Thresholds

* **Level 1 (Basic)**: Ad-hoc log collection; `< 80%` asset visibility; manual asset tracking.
* **Level 2 (Intermediate)**: **`>= 80%` of IT/OT/IoT assets** in HWAM/SWAM have required baseline logs actively searchable/retrievable in the SIEM.
* **Level 3 (Advanced - 320-Day Mandate)**: **`>= 90%` of IT/OT/IoT assets** in HWAM/SWAM have required logs searchable/retrievable, combined with transit/rest encryption and cryptographic hash verification.
* **Level 4 (Optimal)**: **`>= 95%` of IT/OT/IoT assets** covered, automated silent-asset discovery, ML/AI-tuned composite alerting, Just-in-Time (JIT) administrative access, and two-gate retirement approvals.

### C. Eliminating the "Unknown Asset Owner" Failure Mode (`AA26-237A` & `OT ZT 4.1.1`)
In CISA Advisory `AA26-237A` (*A Tale of Two SOCs*), Organization A's SOC analysts closed a genuine Tier-0 SCCM lateral movement alert as a false positive because they could not identify the system's owner or function in chat.

* **Architectural Fix**: Fuse CDM HWAM/SWAM, **DoW OT NPE (`2.1.1`) / Data Tagging (`4.1.1`)**, and **MNGEVT** (Manage Events `who, what, when, where`) attributes directly into **Google SecOps Entity Graph** (`$entity.graph.entity.hostname = $e.principal.hostname`).
* Every alert automatically displays `asset_criticality = "TIER_0_HVA"`, industrial process function, and authoritative owner contact handles. Configure SOAR playbooks to **block Tier-1 analysts from closing any Tier-0/HVA or OT Process Control alert without cryptographic Asset Owner approval**.

---

## 3. OMB M-25-21 & EO 14409/14434 AI / "Super Intelligence" (SI) Governance (LRA Sections 5.5 & 10)

Modern SIEM data architecture must address Artificial Intelligence and frontier **"Super Intelligence" (SI)** (defined in **EO 14434** and **EO 14409**, cited in **NSA `CSI_HARDENING_OT_WITH_ZT`**) from two distinct angles: (1) **Governing AI/SOAR automation inside the SOC and OT enclaves**, and (2) **Monitoring AI workloads deployed across the enterprise**.

### A. Governing High-Impact AI & SOAR Micro-Segmentation in the SOC/OT (OMB M-25-21, LRA Sec 10 & `OT ZT 5.4.1`)
Under **OMB Memorandum M-25-21** (which replaced M-24-10 under EO 14179), **EO 14409**, and **NSA `CSI_HARDENING_OT_WITH_ZT`**, AI and automated orchestration capabilities that influence security operations, legal chain-of-custody, network segmentation, or cyber-physical OT processes require three architectural safeguards:

1. **Derived Data Provenance & Immutability**:
   * Generative AI outputs (e.g., Gemini in SecOps natural-language-to-UDM translations, automated case summaries, or synthesized YARA-L rules) must be explicitly tagged as **derived analytical metadata**.
   * AI models must **never modify, overwrite, or summarize away underlying raw logs or normalized UDM records**. Every AI summary must cite the exact immutable event IDs (`metadata.id`) from which it was derived.
2. **Mandatory Human-in-the-Loop (HITL) Approval Gates (LRA Table 1 & `OT ZT Activity 5.4.1` Outcome 2)**:
   * While AI agents and SOAR playbooks can autonomously execute read-only enrichment, **OT CTI correlation (`7.5.1`, `7.5.2`)**, and case prioritization, **consequential response actions** (isolating production servers, revoking Domain Admin / Service Principal credentials, or modifying OT firewall/micro-segmentation rules) require an explicit **Human-in-the-Loop approval gate** within Google SecOps SOAR playbooks.
   * Specifically, **DoW `OT ZT Activity 5.4.1` (*Implement Micro Segmentation*, Outcome 2)** mandates that *"Automated policy changes are enabled following human approval"* so automated containment never triggers an uncoordinated physical safety shutdown on Level 0-2 industrial controllers.
3. **CAIO Oversight & Bias/Drift Auditing**:
   * Log all SOC AI prompts, model versions, and analyst accept/reject decisions to enable Chief AI Officer (CAIO) and Governance Board audits.

### B. Logging AI / SI Systems as Monitored Workloads (LRA Section 5.5, `AA26-251A` & EO 14409)
AI platforms, LLM endpoints, and SI-enabled industrial control pipelines are prime targets for prompt injection, data exfiltration, cyber-physical disruption, and **Industrial-Scale Model Distillation (`AA26-251A`)**. Per LRA Section 5.5 and NSA `CSI_HARDENING_OT_WITH_ZT`, SIEM architectures must ingest dedicated telemetry from AI workloads (via **Google Cloud Vertex AI Audit Logs**, **Model Armor**, and API Gateway logs):

* **Mandatory AI Telemetry Fields**:
  1. **Prompt & Completion Audit Logs**: Capture full input prompts, system instructions, and model completions (with PII/secret redaction applied at the Bindplane OP edge) to detect jailbreaks and sensitive data leakage.
  2. **Model Invocation & Parameter Telemetry**: Log `model_id`, `temperature`, `top_p`, token consumption rates, and request latency to identify automated high-velocity distillation scraping (`AA26-251A`).
  3. **Agent Tool-Call & Non-Human Identity Lineage**: Log every tool/function invocation executed by autonomous AI agents, mapping the non-human Service Account (`principal.user.userid`), OAuth scopes, and downstream IT/OT API targets before ephemeral serverless/container instances recycle.
  4. **CISA SCuBA `Gemini for Google Workspace` Baseline (`ScubaGoggles` `GWS.GEMINI.1.1v1` - `4.1v1`)**: For enterprise SaaS AI assistants, enforce **`GWS.GEMINI.1.1v1`** (set Gemini app access to `OFF` for unlicensed users), **`GWS.GEMINI.2.1v1`** (disable Gemini Beta features), **`GWS.GEMINI.3.1v1` & `3.2v1`** (**enable Gemini conversation history with a minimum `18-month` retention window**), and **`GWS.GEMINI.4.1v1`** (set external conversation sharing to `OFF`).

---

### C. Automated `AU-6` & `NERC CIP-007-6 R4.4` Periodic Audit Review SOAR Playbook Pattern (`7-Day` / `15-Day` Cadence)
Under **FBI CJIS v6.0 (`AU-6`)**, **IRS Pub 1075 (`AU-6`)**, and **NERC `CIP-007-6 R4.4`**, agencies must prove **documented periodic log review**:

* **Cadence**: **Weekly (`7-Day`)** for CJIS v6.0 & IRS Pub 1075 (`AU-6`); **every `15 calendar days`** (`14-day` SOAR cron) for NERC `CIP-007-6 R4.4` High/Medium BES Cyber Systems.
* **Google SecOps SOAR Compliance Playbook**:
  1. **Scheduled Query**: Cron runs a UDM Search / BigQuery rollup scoped to `ENTITY_CONTEXT` (`compliance_scope` matching `"CJIS_CJI"`, `"IRS_FTI"`, or `"NERC_BES_HIGH_MEDIUM"`) aggregating active log-emitting assets (`silent_sources = 0`), failed login bursts (`USER_LOGIN` `BLOCK`), privilege changes (`USER_CHANGE_PERMISSIONS`), and AV alerts (`ALERT` / `WINDOWS_DEFENDER_AV`).
  2. **HITL Auditor Gate & WORM Export**: Opens a `COMPLIANCE_AUDIT_REVIEW` SOAR Case assigned to **Security Auditor** (separated from `SysAdmin` per `IRS Pub 1075 AU-9`). On **Approve & Attest**, exports a signed JSON/PDF bundle (`review_id`, `window_start_utc`, `window_end_utc`, `assets_reviewed_count`, `summary_findings`, `auditor_userid`, `signed_timestamp_utc`, `sha256_digest`) to **GCS Bucket Lock (`WORM`)**.

---

## 4. Low-to-High Cross-Domain Solution (CDS / CNSSI 1253 SC-46) & SOAR Remote Agent Pattern

* **Strict Cross-Domain Boundary Invariant (`SC-46`)**: A Low-Side Google SecOps / SOAR tenant (`IL2`/`IL4`/`IL5`) **never** connects directly to a classified `IL6` (`SIPRNet`) or `TS/SCI` (`JWICS`) endpoint. All Low-to-High data transfers must traverse a **customer-accredited, NCDSMO Baseline List Cross-Domain Solution (`CDS`) guard** (e.g., **Forcepoint High Speed Guard [HSG]**, **Owl Cyber Defense / Tresys XD Bridge**, **General Dynamics TACDS**, or **Raytheon/Collins CDS**) or a one-way hardware optical data diode.
* **3-Stage SOAR Playbook + Remote Agent Pattern**:
  1. **Detect & Enrich on the Low Side**: Ingest high-volume raw telemetry (`TB/day`) into the Low-Side Google SecOps tenant (`IL2`/`IL4`/`IL5`) and correlate/enrich with Google Threat Intelligence (`GTI` / Mandiant). Never stream raw unparsed SIEM log volumes across a CDS guard (violates CDS bandwidth caps and fails deep-content inspection).
  2. **Sanitize & Format via SOAR Playbook + SOAR Remote Agent**: Use a Google SecOps SOAR playbook (automated or gated by a Human-in-the-Loop approval step) to strip nested/arbitrary fields, construct a flat, deterministic, schema-validated payload (**`STIX 2.1`**, **`CEF`**, flat **`JSON`**, or **`XML`** matching the CDS guard's XSD/JSON Schema filter), and transmit via a **SOAR Remote Agent** deployed in the customer's Low-Side boundary VPC/enclave over **mTLS REST Webhook, Syslog-TLS (`RFC 5425`), or SFTP drop folder** to the CDS Low-Side ingress interface.
  3. **CDS Guard Inspection & High-Side Ingestion**: The CDS guard validates cryptographic signatures and strict schema compliance (`SC-46`), transfers the curated alert/case/IOC bundle to the High Side, and forwards it into the High-Side SIEM/SOAR/C2 collector (e.g., Google Distributed Cloud Air-Gapped, High-Side SIEM, or `JCC2` / `Gabriel Nimbus`).
