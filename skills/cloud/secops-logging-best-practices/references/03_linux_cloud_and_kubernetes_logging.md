# Linux, Cloud Control Plane & Kubernetes Audit Logging Best Practices

<!-- disableFinding(LINE_OVER_80) -->

This module details practitioner logging configs, parser invariants, and High-Density UDM Hunting Selectors for Linux servers, Cloud Control Planes (GCP, AWS, Azure/Entra ID), and Kubernetes clusters, grounded in **NSA/DoD May 2025 Practitioner Guidance**, **NIST SP 800-92 Rev. 1**, and **CISA Advisories (`AA26-237A`, `AA24-057A`)**.

## Contents

* [1. Linux Server Auditing (AUDITD vs. LINUX_SYSMON)](#1-linux-server-auditing-auditd-vs-linux_sysmon): Lines 15-47
* [2. Cloud Control Plane and DNS Telemetry Invariants (GCP_CLOUDAUDIT and GCP_DNS)](#2-cloud-control-plane-and-dns-telemetry-invariants-gcp_cloudaudit-and-gcp_dns): Lines 48-69
* [3. Kubernetes Audit Logging and Interactive Subresource Forensics (KUBERNETES_AUDIT)](#3-kubernetes-audit-logging-and-interactive-subresource-forensics-kubernetes_audit): Lines 70-85
* [4. High-Density UDM Hunting Selectors (Linux, Cloud and K8s)](#4-high-density-udm-hunting-selectors-linux-cloud-and-k8s): Lines 86-94
* [5. CISA BOD 25-01 and SCuBA Mandatory SaaS Telemetry (Google Workspace and Microsoft 365)](#5-cisa-bod-25-01-and-scuba-mandatory-saas-telemetry-google-workspace-and-microsoft-365): Lines 95-142

## 1. Linux Server Auditing (AUDITD vs. LINUX_SYSMON)

Linux servers power cloud control planes, container hosts, and appliances. Standard `/var/log/auth.log` or `/var/log/secure` captures SSH logins but misses binary execution, priv-esc, and file tampering.

### A. Mandatory Collection Baseline: AuditD Immutable Rules (`-e 2`) or Sysmon for Linux

* **AuditD (`log_type = "AUDITD"`)**:
  * Configure `/etc/audit/rules.d/audit.rules` for 64-bit/32-bit `execve`/`execveat` on human login sessions (`-a always,exit -F arch=b64 -S execve,execveat -F auid>=1000 -F auid!=unset -k exec_monitor`), kernel modules (`init_module`, `finit_module`, `delete_module`), and `/etc/sudoers` edits, locked with **`-e 2`** at EOF so root cannot disable auditing without rebooting.
  * Enable `PROCTITLE` records to emit hex-encoded full CLIs alongside `SYSCALL`.
* **Sysmon for Linux (`log_type = "LINUX_SYSMON"`)**:
  * Emits structured XML/JSON matching Windows Sysmon (`Event ID 1` Process Create, `Event ID 3` Network Connect, `Event ID 11` File Create).

### B. Critical UDM Parser Discrepancies (Linux vs. Windows)
Account for three schema differences between Windows and Linux parsers in Google SecOps:

1. **User Identity Field Location**:
   * Windows `WINDOWS_SYSMON` Event ID 1 populates `principal.user.userid`.
   * Linux `LINUX_SYSMON` Event ID 1 populates **`target.user.userid`** (leaving `principal.user.userid` NULL).
   * Linux `AUDITD` populates the human login username (`auid`) in **`about.user.user_display_name`** and numeric effective UID in `target.user.userid`.
   * **Cross-Platform Coalesce Rule**: Always extract the acting user via `strings.coalesce($e.about.user.user_display_name, $e.target.user.userid, $e.principal.user.userid)`.
2. **Repeated File Name Field (`file.names`)**:
   * In UDM, `target.process.file` uses repeated `names` (plural), NOT `name` (singular). Use `.file.names = "bash"` or regex on `.file.full_path`.
3. **AuditD Missing Command Line Fallback**:
   * If `PROCTITLE` is truncated or unparsed, `target.process.command_line` may be NULL in `AUDITD`. Always anchor rules on `target.process.file.full_path` first.

### C. Debian 12 ("Bookworm") Missing `rsyslog` Dual-Emission Pattern (`NIX_SYSTEM` vs. `JOURNALD`) & Bindplane Receiver Routing

* **Root Cause**: Debian 12 ("Bookworm") ships with `systemd-journald` only (`rsyslog` absent by default), leaving `/var/log/auth.log` at `0 bytes`. When `observiq-otel-collector` tails `/var/log/auth.log` via `filelog/secure-logs` (`chronicle_log_tag: nix_system`), Python `syslog.syslog(syslog.LOG_AUTH)` calls only reach `JOURNALD` (`STATUS_UPDATE`) and never trigger `filelog` for `NIX_SYSTEM` (`NETWORK_CONNECTION`).
* **`SyslogDualEmitter` Python Solution**: Sanitize `\r`/`\n`/control chars (preventing CWE-117 log injection), call `syslog.syslog(syslog.LOG_AUTH|syslog.LOG_INFO, safe_payload)`, and atomically append RFC 3164 lines (`<38>Mmm dd HH:MM:SS <host> <ident>[<pid>]: ...`) to `/var/log/auth.log` (`0640`, `O_NOFOLLOW`) if `st_size` does not increase.
* **Bindplane OP (`observiq-otel-collector`) Receiver, Homogeneous `routing` Connector & `googlecloudexporter` Invariants**:
  * **Homogeneous Per-Log-Type Routing (`routing/journald`)**: In `/opt/observiq-otel-collector/config.yaml`, `filelog/auditd-logs` tails `/var/log/audit/audit.log` (`chronicle_log_tag: auditd` -> `AUDITD`), `filelog/secure-logs` tails `/var/log/auth.log` (`chronicle_log_tag: nix_system` -> `NIX_SYSTEM`), and `journald/journald-logs` splits `systemd-journald` records via the OTel `routing` connector into dedicated homogeneous `batch` pipelines (`send_batch_max_size`, never mixing log types): `body["SYSLOG_IDENTIFIER"] == "sysmon"` -> `chronicle_log_tag = "linux_sysmon"` (`LINUX_SYSMON`), others -> `chronicle_log_tag = "journald"` (`JOURNALD`).
  * **Non-Root Collector ACLs & `googlecloudexporter` Cloud Logging Sinks (`sinks/bp_*_logs`)**: Run `observiq-otel-collector` non-root (`setfacl -m u:otel:r /var/log/auth.log /var/log/audit/audit.log` or `CAP_DAC_READ_SEARCH`), omit hardcoded `project:` on `exporters.googlecloud` (ADC with `roles/logging.logWriter`, `log.default_log_name` fallback, `metric.service_resource_labels: false`, `resourcedetection` `[gcp, system]` -> `gce_instance`/`k8s_container`), and exclude Terraform provisioning of the baseline Bindplane sinks (`projects/<proj>/sinks/bp_(auditd|gcs_vpn_config_access|hw_logs|iap|journald|k8s_audit|k8s|keycloak|linux_sysmon|pfsense_syslogs|secure|vpc)_logs`) from `GCP_CloudAudit_LoggingRemoved` / `Gcp Log Sink Create` alerts.

## 2. Cloud Control Plane and DNS Telemetry Invariants (GCP_CLOUDAUDIT and GCP_DNS)

### A. GCP Cloud Audit (`log_type = "GCP_CLOUDAUDIT"`) Parser Gotchas

1. **No `textPayload` in Cloud Audit**: `GCP_CLOUDAUDIT` originates from structured `protoPayload`, never `textPayload`. Querying `extracted.fields["textPayload"]` returns zero results; search native UDM fields (`target.resource.name`, `metadata.product_event_type`, `principal.user.userid`).
2. **The `action = "BLOCK"` Reconnaissance Trap**:
   * The Google SecOps parser sets `security_result.action = "BLOCK"` and `security_result.severity = "ERROR"` for **any failed or rejected API call**, including benign business-logic errors (gRPC code `9` `FAILED_PRECONDITION`, code `3` `INVALID_ARGUMENT`, HTTP `400`/`409`) even when IAM succeeded (`authorization_granted = "true"`).
   * **True Permission Denial Invariant**: Detect IAM recon or unauthorized access strictly on **gRPC status code `7` (`PERMISSION_DENIED`)**:
     `security_result.detection_fields["status_code"] = "7"` (or `principal.user.attribute.labels["authorization_granted"] != "true"`).
3. **Deprecated Cloud Fields**: Never use deprecated `principal.cloud.project` or `principal.asset.attribute.cloud.vpc`; use `principal.resource_ancestors.name` and `additional.fields["source_network"]`.

### B. GCP Cloud DNS (`log_type = "GCP_DNS"`) 3-Event-Type Union

* The `GCP_DNS` parser splits DNS queries across three UDM event types:
  1. `NETWORK_DNS`: Standard VM A/AAAA lookups (`source_type = "gce-vm"`).
  2. `GENERIC_EVENT`: FQDN firewall object lookups and forwarding zones lacking `sourceIP`.
  3. `STATUS_UPDATE`: Root/NS private zone queries (`target_name = "default-deny"`).
* **Mandatory DNS Hunting Rules**:
  * Anchor on `metadata.log_type = "GCP_DNS"` without restricting `event_type = "NETWORK_DNS"`.
  * Query indexed `network.dns.questions.name` (`DOMAIN_NAME`), **never** unindexed `extracted.fields["jsonPayload.queryName"]` (unindexed raw scan with trailing root dots `.` breaking `$` anchors).
  * Exclude Windows TPM 2.0 AIK SCEP queries (`not re.regex($e.network.dns.questions.name, "(?i)\\.microsoftaik\\.azure\\.net\\.?$")`) from high-entropy tunneling rules.

## 3. Kubernetes Audit Logging and Interactive Subresource Forensics (KUBERNETES_AUDIT)

1. **The `cluster-admin` Description False-Positive Trap**:
   * In `KUBERNETES_AUDIT`, `security_result.description` holds the RBAC reason (`"RBAC: allowed by ClusterRoleBinding ... of ClusterRole cluster-admin..."`).
   * **Never match `security_result.description = /cluster-admin/` to detect priv-esc**, as it fires on benign `GET`/`LIST` actions by existing admins or CI/CD controllers.
   * **Correct RBAC Modification Selector**: Anchor on `target.resource.resource_subtype = /^(clusterrolebindings|rolebindings)$/`, mutating audit/HTTP verbs `network.http.method = /^(create|update|patch|POST|PUT|PATCH)$/ nocase`, and `($e.target.user.attribute.roles.name = "cluster-admin" or re.regex($e.extracted.fields["textPayload"], "\"roleRef\":\\s*\\{[^}]*\"name\":\\s*\"cluster-admin\""))` (covers both native GKE `protoPayload` role mappings and raw Bindplane/filelog JSON payloads).
2. **Port-Forwarding (`/portforward`) Protocol Blind Spot & Host Correlation**:
   * Kubernetes `/portforward` upgrades HTTP to SPDY/WebSocket (`HTTP 101`); the target container port is negotiated in binary frames and **never appears in `KUBERNETES_AUDIT`**.
   * **Correlate with Node Telemetry**: Pair `KUBERNETES_AUDIT` (`target.url = /\/portforward/`) with host `LINUX_SYSMON` Event ID 3 (`kubelet` or `containerd-shim` connecting to `127.0.0.1:<TARGET_PORT>`).
   * **Never Exclude Controllers on Interactive Subresources**: Never exclude `system:node:` or `system:serviceaccount:kube-system:` from `/exec`, `/attach`, or `/portforward` rules; their presence signals node cert compromise or container escape.
3. **Kubernetes `audit-policy.yaml` Level Tiering & Secret Redaction**:
   * Set **`level: Metadata`** for **`secrets`**, **`configmaps`**, **`serviceaccounts/token`**, and **`tokenreviews`** above broad `RequestResponse` rules (first-match-wins), while keeping **`level: RequestResponse`** for **`pods/exec`**, **`pods/attach`**, **`pods/portforward`**, and **`clusterrolebindings`** (`rolebindings`).
   * **`serviceaccounts/token` Subresource Omission Trap (`CWE-532`)**: Protecting `secrets` and `tokenreviews` does **not** cover `serviceaccounts/token` (`TokenRequest`). Leaving it at `RequestResponse` logs live RS256 bearer JWTs in `responseObject.status.token` across `audit.log`, Cloud Logging, and SIEM (enabling cluster or WIF `sts.googleapis.com` impersonation during the 15-60m TTL) and inflates `KUBERNETES_AUDIT` volume by ~75% per event.
   * **Remediation & Triage Tiering**: Keep `serviceaccounts/token` in Google SecOps for `T1528` (`kubectl create token`) at `level: Metadata` (or `level: Request` on `serviceaccounts/token` only to retain `requestObject.spec.audiences`/`expirationSeconds` without `responseObject.status.token`; never use `Request` on `secrets`/`tokenreviews`), optionally setting routine `system:nodes`/`system:kube-controller-manager` `create` rotations to `level: None`. Since `TokenRequest` JWTs expire in 15-60m, updating `audit-policy.yaml` resolves exposure without CA/Secret rotation or historical SIEM log purges.
4. **NSA `CSI_HARDENING_OT_WITH_ZT` (Oct 2026) OT EWS & PLC Logging**: See [04_network_appliances_csa250204_and_protective_monitoring.md](04_network_appliances_csa250204_and_protective_monitoring.md) Specification 5.

## 4. High-Density UDM Hunting Selectors (Linux, Cloud and K8s)

| Threat / Attack Pattern|Authoritative UDM `log_type` & `event_type`|High-Density UDM Field Predicates|Mandatory False-Positive Exclusions |
| :---|:---|:---|:--- |
| **1. GCP IAM Permission Denial / Recon Sweep (`T1069.003`)**|`log_type = "GCP_CLOUDAUDIT"`<br>`($e.metadata.event_type = "RESOURCE_READ" or $e.metadata.event_type = "GENERIC_EVENT")`|`security_result.detection_fields["status_code"] = "7"` AND `principal.user.attribute.labels["authorization_granted"] != "true"` (Threshold: `>= 15` distinct API methods in 5m)|Exclude benign gRPC status codes (`3`, `5`, `9`) and known Terraform/Config Connector drift-check service accounts. |
| **2. OAuth Service Principal Secret Injection (`AA26-237A` / `T1098.001`)**|`($e.metadata.log_type = "AZURE_AD" or $e.metadata.log_type = "GCP_CLOUDAUDIT")`<br>`event_type = "RESOURCE_PERMISSIONS_CHANGE"`|`re.regex($e.metadata.product_event_type, "(?i)(Add service principal credentials|Update application - Certificates and secrets|google.iam.admin.v1.CreateServiceAccountKey)")`|Require SOAR HITL ticket verification (`OMB M-25-21`) if executed outside approved CI/CD identities. |
| **3. Kubernetes Rogue `cluster-admin` Binding (`T1078.004`)**|`log_type = "KUBERNETES_AUDIT"`<br>`event_type = "RESOURCE_PERMISSIONS_CHANGE"`|`target.resource.resource_subtype = /^(clusterrolebindings|rolebindings)$/` AND `network.http.method = /^(create|update|patch|POST|PUT|PATCH)$/ nocase` AND `($e.target.user.attribute.roles.name = "cluster-admin" or re.regex($e.extracted.fields["textPayload"], "\"roleRef\":\\s*\\{[^}]*\"name\":\\s*\"cluster-admin\""))`|Exclude bootstrap `system:masters` during initial cluster provisioning window. |
| **4. Linux Reverse Shell & `/dev/tcp` Execution (`T1059.004`)**|`($e.metadata.log_type = "AUDITD" or $e.metadata.log_type = "LINUX_SYSMON")`<br>`event_type = "PROCESS_LAUNCH"`|`re.regex($e.target.process.command_line, "(?i)(/dev/tcp/|nc\\s+-e|bash\\s+-i\\s+>&|socat\\s+TCP:|python.*socket\\.connect)")`|None (High-confidence malicious indicator; immediate SOAR host isolation candidate). |

## 5. CISA BOD 25-01 and SCuBA Mandatory SaaS Telemetry (Google Workspace and Microsoft 365)

Established after the 2023 Storm-0558 / Midnight Blizzard breaches, **CISA `BOD 25-01`** (*Implementing Secure Practices for Cloud Services*) and **`SCuBA`** (`cisagov/ScubaGoggles`, `cisagov/ScubaGear`) mandate SaaS audit log export and identity/OAuth/AI/sovereign hardening across **`GWS`** and **`M365`**:

### A. Google Workspace (`GWS` SCuBA `ScubaGoggles` -> `WORKSPACE_ACTIVITY`, `WORKSPACE_ALERTS`, & BigQuery Export)

1. **6 Mandatory Native SIEM Log Streams (`GWS.COMMONCONTROLS.14.1v1` & `14.2v1`, `NIST SI-4(5)` / `AU-11` / `T1562.008`)**:
   * Per **`GWS.COMMONCONTROLS.14.1v1`**, stream 6 GWS Admin SDK Reports API (`id.applicationName`) feeds to SIEM (`log_type = "WORKSPACE_ACTIVITY"`), retained per **`14.2v1`** (updated June 2026 for **`OMB M-26-14`** / **CISA `LRA`**: **`>= 3 months` searchable**, **`>= 12 months` retrievable**; met by Google SecOps `365-day` hot tier):
     1. **`admin`**: Super Admin grants (`ASSIGN_ROLE`), SSO changes, OU edits, Takeout toggles, Multi-Party Approval (`MPA`), and Gmail forwarding/routing rules.
     2. **`groups_enterprise`**: External member additions (`ADD_GROUP_MEMBER`), visibility changes, and collaborative inbox edits.
     3. **`login`**: Interactive logins, `2SV`/FIDO2 challenges (`login_challenge_method`), "trust this device" (`1.5v1`), and `login_failure`.
     4. **`token` (`T1550.001`)**: OAuth client token grants (`authorize`), revocations, and API scopes (`security_result.detection_fields["scope"]` / `target.resource.attribute.labels["scope"]`).
     5. **`saml`**: Federated IdP assertions, post-SSO challenges (`3.1v1`/`3.2v1`), and SAML failures.
     6. **`context_aware_access`**: Device-posture, IP, and geo Zero Trust access blocks (`2.1v1`).
   * *(Recommended)*: Also ingest **`drive`** (`change_user_access`, `change_document_visibility`, `download`, `rule_trigger`) and **`rules`** (DLP/system rules).
2. **`GWS.COMMONCONTROLS.13.1v1` (`BOD 25-01` Mandatory System-Defined Alerting Rules -> `WORKSPACE_ALERTS`, `NIST SI-4(5)` / `T1562.001`)**:
   * Enable all **30 CISA-mandated System-Defined Alerting Rules** (`log_type = "WORKSPACE_ALERTS"` / `id.applicationName = "rules"`):
     - **Identity, Admin & Auth**: `Government-backed attacks`, `Super admin password reset`, `SSO profile added`, `SSO profile updated`, `User granted Admin privilege`, `User's Admin privilege revoked`, `Suspicious programmatic login`, `Suspicious login`, `Suspicious device activity`, `Leaked password`, `Account suspension warning`, `User suspended (Google identity alert)`, `User suspended due to suspicious activity`, `User suspended for spamming`, `User suspended for spamming through relay`.
     - **Exfiltration, Posture & Email**: `Domain data export initiated`, `Drive settings changed`, `Email settings changed`, `Calendar settings changed`, `Mobile settings changed`, `Device compromised`, `Google Operations`, `Phishing in inboxes due to bad allowlist`, `Phishing message detected post-delivery`, `Malware message detected post-delivery`, `Gmail potential employee spoofing`, `User-reported phishing`, `Suspicious message reported`, `Spike in user-reported spam`, `Rate limited recipient`.
3. **CISA SCuBA `Gemini for Google Workspace` Baseline (`GWS.GEMINI.1.1v1` - `4.1v1`)**:
   * **`1.1v1` & `2.1v1`**: Set Gemini access **`OFF` for unlicensed users** (`1.1v1`) and **disable Gemini Beta** (`2.1v1`).
   * **`3.1v1` & `3.2v1` (`18-Month` AI Retention)**: **Enable Gemini conversation history (`3.1v1`)** and set **retention `>= 18 months` (`3.2v1`)** (`OMB M-25-21`, `CISA LRA Sec 5.5`, Joint CSI `18m`).
   * **`4.1v1`**: Set external Gemini conversation sharing to **`OFF`**.
4. **CISA SCuBA `Assured Controls` (`GWS.ASSUREDCONTROLS.1.1v1` - `2.1v1`) & Data Regions (`GWS.COMMONCONTROLS.15.1v1`/`15.2v1`)**:
   * **`1.1v1` & `1.2v1`**: Enable **Access Approvals (`1.1v1`)** and **restrict support to U.S.-based Google staff (`1.2v1` `Access Management`)**.
   * **`15.1v1`, `15.2v1`, & `2.1v1`**: Set storage region to **United States (`15.1v1`)**, enforce in-region processing (`15.2v1`), and **disable cross-region processing (`2.1v1`)**.
5. **High-Priority `ScubaGoggles` Identity, OAuth, Drive & Gmail Hardening Invariants**:
   * **Identity & Super Admins (`GWS.COMMONCONTROLS.1.1v1`-`1.5v1`, `4.1v1`, `6.1v1`-`6.2v1`, `8.1v1`-`8.2v1`, `9.1v1`, `17.1v1`)**: Require FIDO2/Passkey MFA (`1.1v1`), **prohibit SMS/Voice MFA (`1.3v1`)**, disable "Allow user to trust device" (`1.5v1`), force re-auth after **`12 hours` (`4.1v1`)**, use **cloud-only admin accounts** separate from on-prem AD (`6.1v1`), keep **strictly `2 to 8` Super Admins (`6.2v1`)** in **Advanced Protection (`9.1v1`)** with **self-recovery disabled (`8.1v1`)**, and enable **Multi-Party Approval (`MPA`, `17.1v1`)**.
   * **OAuth, Takeout & DLP (`10.1v1`-`10.5v1`, `12.1v1`, `18.1v1`-`18.2v1`)**: Restrict third-party APIs (`10.1v1`), **prohibit user consent even to low-risk OAuth scopes (`10.2v1`)**, **do not trust unconfigured internal apps (`10.3v1`)**, block unconfigured third-party/less-secure apps (`10.4v1`/`10.5v1`), **disable Google Takeout (`12.1v1`)**, and enforce **`Block`-mode DLP across Drive, Calendar, Chat, and Gmail (`18.1v1`/`18.2v1`)**.
   * **Drive & Gmail (`GWS.DRIVEDOCS.1.1v1`, `1.8v1`, `5.1v1`-`5.2v1`; `GWS.GMAIL.1.1v1`, `11.1v1`, `12.1v1`, `18.1v1`-`18.3v1`)**: Restrict external Drive sharing to allowlisted domains (`1.1v1`), default `"Private to owner"` (`1.8v1`), limit Drive for Desktop (`5.1v1`) with **ransomware corruption monitoring (`5.2v1`)**, enable **Email Log Search (`ELS`) BigQuery Export**, and disable mail delegation (`1.1v1`), external auto-forwarding (`11.1v1`), per-user outbound gateways (`12.1v1`), and spam-bypass lists (`18.1v1`-`18.3v1`).

### B. Microsoft 365 (`M365` SCuBA Baseline -> `OFFICE_365` & `AZURE_AD`)

1. **Mandatory Licensing & Enablement (`Set-AdminAuditLogConfig -UnifiedAuditLogIngestionEnabled $true`)**:
   * Per `BOD 25-01`, enable **Microsoft Purview Audit (Standard)** and **(Premium)** across all licensed users, streaming Unified Audit Logs (`OFFICE_365`) and Entra ID (`AZURE_AD`) into Google SecOps:
     * **`MailItemsAccessed` (Purview Audit Premium)**: Post-Storm-0558 mailbox forensics (`metadata.product_event_type = "MailItemsAccessed"`), recording forged-token or Graph API `Mail.Read` syncs (`Operation = "MailItemsAccessed"`, `InternetMessageId`).
     * **`Send`, `New-InboxRule`, `Set-InboxRule`, `UpdateInboxRules`**: Detects exfiltration forwarding (`ForwardTo`, `ForwardAsAttachmentTo`, `RedirectTo`) and BEC phishing.
     * **`FileDownloaded`, `FileAccessed`, `SharingSet` (`SharePoint` / `OneDrive`)**: Tracks bulk document staging before exfiltration.
     * **Entra ID `SignInLogs` (Interactive, Non-Interactive, Service Principal, Managed Identity)**: Enable **Service Principal** and **Managed Identity Sign-In Logs** (often off by default in Azure Diagnostic Settings) to catch OAuth secret abuse (`AA26-237A`).

### C. High-Density UDM Hunting Selectors (`CISA BOD 25-01` / `SCuBA` `ScubaGoggles`)

| SaaS Threat / SCuBA Drift Pattern (`BOD 25-01`)|Authoritative UDM `log_type` & `event_type`|High-Density UDM Field Predicates|Mandatory False-Positive Exclusions |
| :---|:---|:---|:--- |
| **1. Google Workspace Unconfigured / High-Risk OAuth Grant (`GWS.COMMONCONTROLS.10.1v1`-`10.4v1` / `T1550.001`)**|`log_type = "WORKSPACE_ACTIVITY"`<br>`event_type = "USER_RESOURCE_ACCESS"` (`token`)|`metadata.product_event_type = "authorize"` AND `re.regex($e.target.resource.attribute.labels["scope"], "(?i)(mail\\.google\\.com|gmail\\.|drive|admin\\.directory|cloud-platform|spreadsheets)")`|Exclude admin-allowlisted `client_id` values (`$e.target.resource.id`) verified in GWS Admin OAuth App Access Control. |
| **2. GWS Super Admin Ceiling (`2-8`), SSO Tampering, Takeout & MPA Drift (`GWS.COMMONCONTROLS.6.2v1`, `12.1v1`, `13.1v1`, `17.1v1`)**|`($e.metadata.log_type = "WORKSPACE_ACTIVITY" or $e.metadata.log_type = "WORKSPACE_ALERTS")`<br>`($e.metadata.event_type = "USER_CHANGE_PERMISSIONS" or $e.metadata.event_type = "SETTING_MODIFICATION" or $e.metadata.event_type = "ALERT")`|`re.regex($e.metadata.product_event_type, "(?i)^(ASSIGN_ROLE|CREATE_SSO_PROFILE|UPDATE_SSO_PROFILE|DELETE_SSO_PROFILE|TOGGLE_SERVICE_ENABLED|CHANGE_APPLICATION_SETTING|DOMAIN_DATA_EXPORT_INITIATED|SUPER_ADMIN_PASSWORD_RESET)$")`|Verify `MPA` (`17.1v1`) sign-off and confirm active `_SEED_ADMIN_ROLE` (`Super Admin`) assignments stay between `2` and `8` cloud-only accounts (`6.1v1`/`6.2v1`). |
| **3. GWS External Auto-Forwarding, Outbound Gateway & Spam Bypass (`GWS.GMAIL.11.1v1`, `12.1v1`, `18.1v1`)**|`log_type = "WORKSPACE_ACTIVITY"`<br>`event_type = "SETTING_MODIFICATION"` (`admin` / `user_accounts`)|`re.regex($e.metadata.product_event_type, "(?i)(CHANGE_EMAIL_SETTING|ADD_FORWARDING_ADDRESS|ENABLE_AUTO_FORWARDING|CHANGE_GMAIL_SETTING)")` AND `re.regex($e.security_result.description, "(?i)(forwarding|outbound_gateway|bypass_spam|hide_warnings)")`|Exclude approved internal compliance archiving routes within the verified primary domain. |
| **4. M365 Purview `MailItemsAccessed` via Non-Interactive Graph / App Token (`T1114.002`)**|`log_type = "OFFICE_365"`<br>`event_type = "EMAIL_UNCATEGORIZED"` (or `USER_RESOURCE_ACCESS`)|`metadata.product_event_type = "MailItemsAccessed"` AND `re.regex($e.additional.fields["ClientAppId"], "^[0-9a-f-]{36}$")` AND `additional.fields["IsThrottled"] = "false"`|Exclude Microsoft Exchange Online first-party service principals (`00000002-0000-0ff1-ce00-000000000000`) and approved eDiscovery appliances. |
