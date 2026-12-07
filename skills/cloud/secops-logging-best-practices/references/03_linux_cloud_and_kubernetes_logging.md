# Linux, Cloud Control Plane & Kubernetes Audit Logging Best Practices

<!-- disableFinding(LINE_OVER_80) -->

This module details practitioner logging configs, parser invariants, and High-Density UDM Hunting Selectors for Linux servers, Cloud Control Planes (GCP, AWS, Azure/Entra ID), and Kubernetes clusters, grounded in **NSA/DoD May 2025 Practitioner Guidance**, **UK NCSC *Logging for Detection of Compromised Cloud Environments***, **NIST SP 800-92 Rev. 1**, and **CISA Advisories (`AA26-237A`, `AA24-057A`)**.

## Contents

* [1. Linux Server Auditing (AUDITD vs. LINUX_SYSMON)](#1-linux-server-auditing-auditd-vs-linux_sysmon): Lines 14-47
* [2. UK NCSC Compromised Cloud Logging, Cloud Audit, DNS and Posture Alerts](#2-uk-ncsc-compromised-cloud-logging-cloud-audit-dns-and-posture-alerts): Lines 48-78
* [3. Kubernetes Audit Logging and Interactive Subresource Forensics (KUBERNETES_AUDIT)](#3-kubernetes-audit-logging-and-interactive-subresource-forensics-kubernetes_audit): Lines 79-91
* [4. High-Density UDM Hunting Selectors (Linux, Cloud, Posture and K8s)](#4-high-density-udm-hunting-selectors-linux-cloud-posture-and-k8s): Lines 92-100

## 1. Linux Server Auditing (AUDITD vs. LINUX_SYSMON)

Linux servers power cloud control planes, container hosts, and appliances. Standard `/var/log/auth.log` or `/var/log/secure` captures SSH logins but misses binary execution, priv-esc, and file tampering.

### A. Mandatory Collection Baseline: AuditD Immutable Rules (`-e 2`), Container Escape Syscalls & Sysmon for Linux

* **AuditD (`log_type = "AUDITD"`)**:
  * Configure `/etc/audit/rules.d/audit.rules` for 64-bit/32-bit `execve`/`execveat` on human login sessions (`-a always,exit -F arch=b64 -S execve,execveat -F auid>=1000 -F auid!=unset -k exec_monitor`), kernel modules (`init_module`, `finit_module`, `delete_module`), and `/etc/sudoers` edits, locked with **`-e 2`** at EOF so root cannot disable auditing without rebooting.
  * **Container Host Escape & CRI Socket Auditing (`ANSSI-BP-028` & `NSA/CISA K8s v1.2`)**: On Kubernetes nodes, audit escape syscalls (`-a always,exit -F arch=b64 -S unshare,setns,ptrace,bpf,mount -F auid!=unset -k container_escape`), watch CRI sockets and `/etc/kubernetes/` + `/var/lib/kubelet/` + `/var/lib/etcd/` (`-p rwxa` / `-p wa`), and enforce `/etc/sysctl.d/99-k8s-hardening.conf` (`kernel.kptr_restrict=2`, `kernel.dmesg_restrict=1`, `kernel.yama.ptrace_scope=1`, `kernel.unprivileged_bpf_disabled=1`, `net.core.bpf_jit_harden=2`, `fs.protected_symlinks=1`, `fs.protected_hardlinks=1`, `fs.suid_dumpable=0`).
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
  * **Non-Root Collector ACLs & `googlecloudexporter` Cloud Logging Sinks (`sinks/bp_*_logs`)**: Run `observiq-otel-collector` non-root (`setfacl -m u:otel:r /var/log/auth.log /var/log/audit/audit.log` or `CAP_DAC_READ_SEARCH`), omit hardcoded `project:` on `exporters.googlecloud` (ADC with `roles/logging.logWriter`, `log.default_log_name` fallback, `metric.service_resource_labels: false`, `resourcedetection` `[gcp, system]` -> `gce_instance`/`k8s_container`), and exclude Terraform provisioning of baseline Bindplane sinks (`projects/<proj>/sinks/bp_(auditd|gcs_vpn_config_access|hw_logs|iap|journald|k8s_audit|k8s|keycloak|linux_sysmon|pfsense_syslogs|secure|vpc)_logs`) from log-sink modification alerts.

## 2. UK NCSC Compromised Cloud Logging, Cloud Audit, DNS and Posture Alerts

### A. UK NCSC *Logging for Detection of Compromised Cloud Environments* & Access Transparency (`AXT`)

Per the **UK NCSC *Logging for Detection of Compromised Cloud Environments*** guidance and **Cloud Security Principles (`2.1`, `5.1`, `5.3`, `11`, `13`, `14`)**:
1. **Customer-Owned Day-1 Cloud Logging & Out-of-Band SIEM Export**: Cloud providers secure underlying hypervisors, while customers own enabling, exporting, and retaining tenant control-plane (`ADMIN_READ`), high-value data-plane (`DATA_READ`/`DATA_WRITE`), Non-Human Identity (service-account/workload-identity token minting), and audit-sink tampering (`T1562.008` `DeleteSink`/`UpdateSink`/`StopLogging`) logs in an independent SIEM (`Google SecOps` + WORM archive) covering attacker dwell time.
2. **Provider Support Access Auditing (`Access Transparency` / `AXT`)**: Enable GCP **Access Transparency** (`cloudaudit.googleapis.com/access_transparency` in `GCP_CLOUDAUDIT`) and Google Workspace **`access_transparency`** (`WORKSPACE_ACTIVITY` `evt.name = "ACCESS"` -> `USER_RESOURCE_ACCESS`) paired with **Access Approval** (`additional.fields["access_approval_request_ids"]`) so every provider support/engineering action is cryptographically justified and audited within the tenant's sovereign jurisdiction (never applying U.S.-only data-region pins to UK/EU sovereign workloads).

### B. GCP Cloud Audit (`log_type = "GCP_CLOUDAUDIT"`) & Posture/Vulnerability Alert Enum Invariants

1. **No `textPayload` in Cloud Audit**: `GCP_CLOUDAUDIT` originates from structured `protoPayload`, never `textPayload`. Querying `extracted.fields["textPayload"]` returns zero results; search native UDM fields (`target.resource.name`, `metadata.product_event_type`, `principal.user.userid`).
2. **The `action = "BLOCK"` Reconnaissance Trap**:
   * The Google SecOps parser sets `security_result.action = "BLOCK"` and `security_result.severity = "ERROR"` for **any failed or rejected API call**, including benign business-logic errors (gRPC code `9` `FAILED_PRECONDITION`, code `3` `INVALID_ARGUMENT`, HTTP `400`/`409`) even when IAM succeeded (`authorization_granted = "true"`).
   * **True Permission Denial Invariant**: Detect IAM recon or unauthorized access strictly on **gRPC status code `7` (`PERMISSION_DENIED`)**:
     `security_result.detection_fields["status_code"] = "7"` (or `principal.user.attribute.labels["authorization_granted"] != "true"`).
3. **Deprecated Cloud Fields**: Never use deprecated `principal.cloud.project` or `principal.asset.attribute.cloud.vpc`; use `principal.resource_ancestors.name` and `additional.fields["source_network"]`.
4. **Valid Posture & Alert UDM `EventType` Enum Invariant (`udm.proto` `EventType`)**:
   * `"ALERT"` and `"SECURITY_RESULT"` are **not** valid UDM `EventType` enum values in Google SecOps (assigning `"ALERT"` to `metadata.event_type` fails YARA-L 2.0 compilation).
   * Cloud vulnerability, posture, threat, and Alert Center findings (`GCP_SECURITYCENTER_VULNERABILITY`, `GCP_SECURITYCENTER_MISCONFIGURATION`, `GCP_SECURITYCENTER_THREAT`, `WORKSPACE_ALERTS`, `GCP_MODEL_ARMOR`) emit valid semantic `EventType` values - specifically **`SCAN_VULN_HOST`** (host/container vulnerability and CVE posture findings) or **`GENERIC_EVENT`** / **`USER_CHANGE_PERMISSIONS`** / **`SETTING_MODIFICATION`** - paired with **`security_result.category_details`** (alert source/finding category) and **`security_result.alert_state = "ALERTING"`** (excluding muted findings via `security_result.detection_fields["mute"] != "MUTED"`).

### C. GCP Cloud DNS (`log_type = "GCP_DNS"`) 3-Event-Type Union

* The `GCP_DNS` parser splits DNS queries across three UDM event types:
  1. `NETWORK_DNS`: Standard VM A/AAAA lookups (`source_type = "gce-vm"`).
  2. `GENERIC_EVENT`: FQDN firewall object lookups and forwarding zones lacking `sourceIP`.
  3. `STATUS_UPDATE`: Root/NS private zone queries (`target_name = "default-deny"`).
* **Mandatory DNS Hunting Rules**:
  * Anchor on `metadata.log_type = "GCP_DNS"` without restricting `event_type = "NETWORK_DNS"`.
  * Query indexed `network.dns.questions.name` (`DOMAIN_NAME`), **never** unindexed `extracted.fields["jsonPayload.queryName"]` (unindexed raw scan with trailing root dots `.` breaking `$` anchors).
  * Exclude Windows TPM 2.0 AIK SCEP queries (`not re.regex($e.network.dns.questions.name, "\\.microsoftaik\\.azure\\.net\\.?$") nocase`) from high-entropy tunneling rules.

## 3. Kubernetes Audit Logging and Interactive Subresource Forensics (KUBERNETES_AUDIT)

1. **The `cluster-admin` Description False-Positive Trap & GKE `GCP_CLOUDAUDIT` Split**:
   * In `KUBERNETES_AUDIT`, `security_result.description` holds the RBAC reason (`"RBAC: allowed by ClusterRoleBinding ... of ClusterRole cluster-admin..."`); **never match `security_result.description = /cluster-admin/` to detect priv-esc**.
   * **Correct RBAC Modification Selector**: For `KUBERNETES_AUDIT` (Bindplane/filelog JSON), filter on `($e.metadata.event_type = "USER_RESOURCE_CREATION" or $e.metadata.event_type = "USER_RESOURCE_UPDATE_CONTENT" or $e.metadata.event_type = "USER_RESOURCE_ACCESS")`, `target.resource.resource_subtype = /^(clusterrolebindings|rolebindings)$/`, `network.http.method = /^(create|update|patch|POST|PUT|PATCH)$/ nocase`, and `re.regex($e.extracted.fields["textPayload"], "\"roleRef\":\\s*\\{[^}]*\"name\":\\s*\"cluster-admin\"")`. For native GKE `protoPayload` events (`GCP_CLOUDAUDIT`), match `($e.metadata.event_type = "RESOURCE_CREATION" or $e.metadata.event_type = "RESOURCE_WRITTEN")`, `target.resource.resource_subtype = "k8s_cluster"`, `re.regex($e.metadata.product_event_type, "^io\\.k8s\\.authorization\\.rbac\\.v1\\.(clusterrolebindings|rolebindings)\\.(create|patch|update)$")`, and `target.user.attribute.roles.name = "cluster-admin"`.
2. **Port-Forwarding (`/portforward`) Protocol Blind Spot & Host Correlation**:
   * Kubernetes `/portforward` upgrades HTTP to SPDY/WebSocket (`HTTP 101`); the target container port is negotiated in binary frames and **never appears in `KUBERNETES_AUDIT`**.
   * **Correlate with Node Telemetry**: Pair `KUBERNETES_AUDIT` (`target.url = /\/portforward/`) with host `LINUX_SYSMON` Event ID 3 (`kubelet` or `containerd-shim` connecting to `127.0.0.1:<TARGET_PORT>`). Never exclude `system:node:` or `system:serviceaccount:kube-system:` from `/exec`, `/attach`, or `/portforward` rules.
3. **Kubernetes `audit-policy.yaml` Level Tiering, Secret Redaction & DISA STIG V2R6 (`V-242403`) Variance**:
   * Set **`level: Metadata`** for **`secrets`**, **`configmaps`**, **`serviceaccounts/token`**, and **`tokenreviews`** above broad `RequestResponse` rules (first-match-wins), while keeping **`level: RequestResponse`** for **`pods/exec`**, **`pods/attach`**, **`pods/portforward`**, **`pods/ephemeralcontainers`**, **`nodes/proxy`**, **`clusterrolebindings`** (`rolebindings`), and admission webhooks.
   * **`serviceaccounts/token` Subresource Omission Trap (`CWE-532`)**: Protecting `secrets` and `tokenreviews` does **not** cover `serviceaccounts/token` (`TokenRequest`). Leaving it at `RequestResponse` logs live RS256 bearer JWTs in `responseObject.status.token` (15-60m TTL) and inflates `KUBERNETES_AUDIT` volume by ~75%. Keep `serviceaccounts/token` at `level: Metadata` (or `level: Request` on `serviceaccounts/token` only; never `Request` on `secrets`/`tokenreviews`), documenting a risk-mitigated `V-242403` variance (`CCI-000130`-`000135`, `CCI-000172`) paired with `--audit-log-maxage=30`, `DynamicAuditing=false`, and Kubelet `streamingConnectionIdleTimeout: 5m`.
4. **OT EWS & SaaS Baselines**: For OT EWS logging (`NSA CSI_HARDENING_OT_WITH_ZT`), see [04_network_appliances_csa250204_and_protective_monitoring.md](04_network_appliances_csa250204_and_protective_monitoring.md) Specification 5. For full **CISA `BOD 25-01` (`ScubaGoggles`), UK NCSC `AXT`, & M365 Purview SaaS baselines**, see [05_saas_workspace_scuba_and_m365.md](05_saas_workspace_scuba_and_m365.md).

## 4. High-Density UDM Hunting Selectors (Linux, Cloud, Posture and K8s)

| Threat / Attack Pattern|Authoritative UDM `log_type` & `event_type`|High-Density UDM Field Predicates|Mandatory False-Positive Exclusions |
| :---|:---|:---|:--- |
| **1. GCP IAM Permission Denial / Recon Sweep (`T1069.003`)**|`log_type = "GCP_CLOUDAUDIT"`<br>`($e.metadata.event_type = "RESOURCE_READ" or $e.metadata.event_type = "GENERIC_EVENT")`|`security_result.detection_fields["status_code"] = "7"` AND `principal.user.attribute.labels["authorization_granted"] != "true"` (Threshold: `>= 15` distinct API methods in 5m)|Exclude benign gRPC status codes (`3`, `5`, `9`) and known Terraform/Config Connector drift-check service accounts. |
| **2. OAuth Service Principal Secret Injection (`AA26-237A` / `T1098.001`)**|`($e.metadata.log_type = "AZURE_AD_AUDIT" or $e.metadata.log_type = "GCP_CLOUDAUDIT")`<br>`($e.metadata.event_type = "USER_CHANGE_PASSWORD" or $e.metadata.event_type = "SERVICE_MODIFICATION" or $e.metadata.event_type = "USER_RESOURCE_CREATION")`|`re.regex($e.metadata.product_event_type, "(Add service principal credentials|Update application - Certificates and secrets|google\\.iam\\.admin\\.v1\\.CreateServiceAccountKey)") nocase`|Require SOAR HITL ticket verification (`OMB M-25-21` / `DoD RAI`) if executed outside approved CI/CD identities. |
| **3. Kubernetes Rogue `cluster-admin` Binding (`T1078.004`)**|`log_type = "KUBERNETES_AUDIT"`<br>`($e.metadata.event_type = "USER_RESOURCE_CREATION" or $e.metadata.event_type = "USER_RESOURCE_UPDATE_CONTENT" or $e.metadata.event_type = "USER_RESOURCE_ACCESS")` *(or `GCP_CLOUDAUDIT` `RESOURCE_CREATION`/`RESOURCE_WRITTEN`)*|`KUBERNETES_AUDIT`: `target.resource.resource_subtype = /^(clusterrolebindings|rolebindings)$/` AND `network.http.method = /^(create|update|patch|POST|PUT|PATCH)$/ nocase` AND `re.regex($e.extracted.fields["textPayload"], "\"roleRef\":\\s*\\{[^}]*\"name\":\\s*\"cluster-admin\"")`|Exclude bootstrap cluster-provisioning identities strictly during initial cluster creation window. |
| **4. Linux Reverse Shell & `/dev/tcp` Execution (`T1059.004`)**|`($e.metadata.log_type = "AUDITD" or $e.metadata.log_type = "LINUX_SYSMON")`<br>`event_type = "PROCESS_LAUNCH"`|`re.regex($e.target.process.command_line, "(/dev/tcp/|nc\\s+-e|bash\\s+-i\\s+>&|socat\\s+TCP:|python.*socket\\.connect)") nocase`|None (High-confidence malicious indicator; immediate SOAR host isolation candidate). |
| **5. Cloud Vulnerability / Posture & Workspace Alert Drift (Valid `SCAN_VULN_HOST` / `GENERIC_EVENT` Replacement for Invalid `"ALERT"`)**|`($e.metadata.log_type = "GCP_SECURITYCENTER_VULNERABILITY" or $e.metadata.log_type = "GCP_SECURITYCENTER_MISCONFIGURATION" or $e.metadata.log_type = "WORKSPACE_ALERTS")`<br>`($e.metadata.event_type = "SCAN_VULN_HOST" or $e.metadata.event_type = "GENERIC_EVENT" or $e.metadata.event_type = "USER_CHANGE_PERMISSIONS" or $e.metadata.event_type = "SETTING_MODIFICATION")`|`security_result.alert_state = "ALERTING"` AND `re.regex($e.security_result.category_details, "(Admin console|Google Identity|Domain wide takeout|PUBLIC_BUCKET_ACL|OPEN_FIREWALL|CVE-)") nocase`|Exclude muted posture findings (`$e.security_result.detection_fields["mute"] = "MUTED"`) and `MPA`-approved Workspace admin actions (see [05_saas_workspace_scuba_and_m365.md](05_saas_workspace_scuba_and_m365.md)). |
