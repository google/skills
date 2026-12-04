# Pipeline Engineering, Schema Normalization & Log Veracity

<!-- disableFinding(LINE_OVER_80) -->

This module details practitioner best practices for log collection pipelines, time synchronization, schema normalization, cryptographic integrity, and parser resilience. It synthesizes **NIST SP 800-92 Rev. 1 (Initial Public Draft)** (*Cybersecurity Log Management Planning Guide*), the **Joint CSI Best Practices for Event Logging and Threat Detection** (Aug 2024), and **CISA LRA Section 7**.

## Contents

* [1. NIST SP 800-92 Rev. 1 Playbook Lifecycle](#1-nist-sp-800-92-rev-1-playbook-lifecycle): Lines 19-28
* [2. Timestamp Hygiene and Time Synchronization Invariants](#2-timestamp-hygiene-and-time-synchronization-invariants): Lines 31-38
* [3. Dual-Layer Schema Design: UDM Normalization and Raw Recoverability](#3-dual-layer-schema-design-udm-normalization-and-raw-recoverability): Lines 41-47
* [4. Cryptographic Log Veracity and Chain of Custody (M-26-14 Appendix C)](#4-cryptographic-log-veracity-and-chain-of-custody-m-26-14-appendix-c): Lines 50-58
* [5. Pipeline Observability and Parser Drift Resilience (LRA Section 10)](#5-pipeline-observability-and-parser-drift-resilience-lra-section-10): Lines 61-66
* [6. Bindplane OP, Google SecOps Exporter and googlecloudexporter Reference](#6-bindplane-op-google-secops-exporter-and-googlecloudexporter-reference): Lines 69-99
* [7. OTTL Engineering, body State Machine and Detection-Safe Filtering](#7-ottl-engineering-body-state-machine-and-detection-safe-filtering): Lines 102-150

---

## 1. NIST SP 800-92 Rev. 1 Playbook Lifecycle

NIST SP 800-92r1 (*Cybersecurity Log Management Planning Guide*, Initial Public Draft) transitions log management from static compliance definitions to an operational **Playbook Model** (`Play INV` [Inventories], `Play TS` [Telemetry & Sources], `Play INF` [Infrastructure], and `Play OPS` [Operations & Review]) aligned with **NIST Cybersecurity Framework (CSF) 2.0** (`GV.PO`, `PR.PS-04`, `DE.CM`, `RS.AN`):

1. **Stage 1: Scope, Inventories & Prioritization (`Play INV` / `CSF 2.0 GV.PO` & `ID.AM`)**: Maintain living inventories of log source types (`HWAM`/`SWAM`/`NPE`), logging infrastructure, detection/THIRF use cases (MITRE ATT&CK / CISA KEV), shared cloud responsibility matrices (IaaS/PaaS/SaaS), mandates, and work roles (`TIER_0_HVA` asset owners).
2. **Stage 2: Generation, Telemetry Sources & Time Sync (`Play TS` / `CSF 2.0 PR.PS-04`)**: Capture telemetry across physical, virtual, cloud, mobility (`MDM`), and network/OT planes; enable audit policies (`4688` CLI, PowerShell `4104`, `DATA_READ`/`DATA_WRITE`); and enforce UTC ISO 8601 NTP/PTP time sync (unidirectional IT-to-OT).
3. **Stage 3: Collection, Transport & Buffering (`Play INF` / `CSF 2.0 PR.PS-04` & `PR.DS-02`)**: Deploy resilient forwarders (OpenTelemetry / Bindplane OP / WEF) with local store-and-forward disk queues (`72h` OT diode buffer) and FIPS 140-3 `mTLS` / TLS 1.3 transport encryption.
4. **Stage 4: Normalization, Enrichment & Immutable Storage (`Play INF` / `CSF 2.0 DE.CM` & `PR.PS-04`)**: Parse payloads into Google SecOps UDM while preserving unaltered raw logs (`raw_log`) and sequential SHA-256 batch hash chains (`H_n`) in immutable GCS Bucket Lock (`WORM`) storage.
5. **Stage 5: Continuous Operations, Validation & Review (`Play OPS` / `CSF 2.0 DE.CM` & `RS.AN`)**: Automate heartbeat monitoring to detect silent log drop-offs, detect parser drift, and enforce two-gate approval workflows prior to log expiration or source decommissioning.

---

## 2. Timestamp Hygiene and Time Synchronization Invariants

* **Mandatory UTC & ISO 8601**: Log in **Coordinated Universal Time (UTC)** (`Z` or `+00:00`) using **ISO 8601 extended format with millisecond/microsecond precision** (`2026-09-17T20:28:29.649Z`).
* **Dual Timestamp Recording & Clock Skew Detection**:
  1. `metadata.event_timestamp`: Exact time the event occurred on the source endpoint/appliance.
  2. `metadata.ingested_timestamp`: Time the log reached the central collector/SIEM.
  * Alert when `abs(metadata.ingested_timestamp - metadata.event_timestamp) > 15 minutes` (unless offline store-and-forward batching). Negative delta (`event_timestamp > ingested_timestamp`) indicates NTP drift or timestomping (`T1070.006`).

---

## 3. Dual-Layer Schema Design: UDM Normalization and Raw Recoverability

**CISA LRA Section 7** resolves the tension between **analytical speed** and **forensic completeness** via **Simultaneous Schema-on-Write Normalization + Raw Indexing** (avoiding slow schema-on-read regex scans and destructive schema-on-write field dropping):

1. **Normalized Semantic Layer (UDM)**: Maps events into standardized entities (`principal`, `target`, `src`, `dest`, `intermediary`, `observer`, `about`) and strongly typed enumerations (`metadata.event_type = "PROCESS_LAUNCH"`, `network.dns.questions.type = 1`) for cross-platform YARA-L detections.
2. **Recoverable Source-Native Context (`raw_log`)**: Attaches the unaltered original log string (`raw_log`) and dynamic key-value maps (`extracted.fields["..."]`, `additional.fields["..."]`) to every UDM event.

---

## 4. Cryptographic Log Veracity and Chain of Custody (M-26-14 Appendix C)

| Security Control | Architectural Implementation Standard | Threat Mitigated |
| :--- | :--- | :--- |
| **Encryption in Transit** | Enforce **TLS 1.3 (or mTLS with FIPS 140-3 modules)** between endpoints (WEF over HTTPS/Kerberos, Syslog-TLS RFC 5425, OTLP/gRPC) and Bindplane OP. Never use unencrypted UDP `514` across routable networks. | Packet sniffing (`T1040`) and MITM log injection. |
| **Cryptographic Hashing & Signing** | Compute sequential **SHA-256 hash chains** on log batches at the edge (Bindplane OP / WEC) using `H_n = SHA256(H_{n-1} || SHA256(Batch_n))` and record signed manifests in append-only GCS Bucket Lock WORM. | Post-compromise log deletion or selective line editing (`T1070.001` / `T1070.002`). |
| **Immutable WORM Storage** | Store raw archival copies in **GCS with Bucket Lock (`Compliance Mode`)**, satisfying SEC Rule 17a-4(f), FINRA, and FedRAMP High / DoD IL5 immutability. | Ransomware encryption or insider deletion of forensic buckets. |
| **Out-of-Band Collector Isolation** | Run collectors on hardened management subnets with no shared local admin credentials with monitored Active Directory domains. | Lateral movement from compromised DCs to wipe central syslog/SIEM servers. |

---

## 5. Pipeline Observability and Parser Drift Resilience (LRA Section 10)

* **Automated Heartbeat & Volume Anomaly Detection**: Monitor ingestion rates per `log_type` and `principal.hostname`. Trigger a SOAR ticket if a `TIER_0_HVA` (`Domain Controller`, `PKI CA`, `Firewall`) drops to `0` events over `15m`, or if daily volume deviates by `+-50%` from its 7-day rolling baseline.
* **Parser Failure & Unparsed Drop Monitoring**: Audit the ratio of `GENERIC_EVENT` fallback events and dead-letter queue (DLQ) drops to catch vendor log format drift before detections break.
* **Multi-Tenant MSSP & Shared Services Namespace Isolation (`ENTITY_CONTEXT`)**: Tag every tenant stream at Bindplane OP with `chronicle_namespace` (populating `principal.namespace`, `target.namespace`, and `entity.metadata.namespace` on `CDM HWAM/SWAM` and `Snipe-IT` `ENTITY_CONTEXT` feeds) and join on **both** IP/hostname and matching namespace (`$e.principal.namespace = $context.graph.entity.namespace`).

---

## 6. Bindplane OP, Google SecOps Exporter and googlecloudexporter Reference

### A. Google SecOps Partner Integration: Protocols (`https` vs. `grpc`), Standardization & Homogeneous Batching

1. **Exporter Protocol Selection (`protocol: https` vs. `protocol: grpc`) & Payload Ceilings**:

| Dimension | `protocol: https` (Google SecOps REST Ingestion API - Preferred) | `protocol: grpc` (Google SecOps gRPC Ingestion API - Legacy) |
| :--- | :--- | :--- |
| **Endpoint & Routing** | Regional REST API (`location: "us"`, `project: "<GCP_PROJECT_NUMBER>"`, `customer_id: "00000000-0000-4000-8000-000000000001"`). Traverses TLS `443` proxies cleanly. | Regional gRPC (`<region>-chronicle.googleapis.com:443`). Requires end-to-end HTTP/2 (`curl -iv --http2 https://<region>-chronicle.googleapis.com:443/`). |
| **Max Batch Size Ceiling** | **`4 MB` (`batch_request_size_limit: 4000000` bytes)** uncompressed ceiling (never exceed `4,000,000` bytes or HTTP `400` fails). | **`1 MB` (`batch_request_size_limit_grpc: 1048576` bytes)** ceiling (`send_batch_size: 1000`, `send_batch_max_size: 2000`, `timeout: 2s`). |
| **Authentication & IAM** | Supports **Workload Identity Federation (`WIF`)**, **ADC**, and **SA Impersonation** (`roles/chronicle.editor` or `chronicle.logs.import`) without static JSON keys. | Requires legacy **SecOps Ingestion API Key v2** JSON (`creds_file_path`). |
| **Mandatory Collector Version** | **BDOT `>= v1.94.2`** (earlier versions dropped batches on HTTP `429`/`502`/`504` instead of retrying). | All BDOT releases; upstream OTel Contrib uses `googlesecopsexporter` (`googlesecops`). |

2. **Raw Source Collection, Google SecOps Standardization Processor (`v1.64.0+`) & Homogeneous Batching**:
   * **Raw Unparsed Collection & Standardization**: Collect unaltered raw payloads (`raw: true` on `windowseventlog`, `raw_log_field: body`) and stamp three attributes via the **Google SecOps Standardization Processor**:
     1. **`chronicle_log_type`** (or `log_type` / `chronicle_log_tag` in Cloud Logging sinks): Selects the Google SecOps parser (`WINEVTLOG`, `WINDOWS_SYSMON`, `LINUX_SYSMON`, `AUDITD`, `PFSENSE`, `KEYCLOAK`).
     2. **`chronicle_namespace`**: Populates `principal.namespace` and `target.namespace`.
     3. **`chronicle_labels`** (`ingestion_labels`): Static key-value pairs (`environment: prod`) for Data RBAC (never inject high-cardinality UUIDs/IPs/timestamps, which fragment API batches).
   * **Homogeneous Batching via `routing` Connector**: Split multi-type inputs (e.g., Windows `Security`/`Sysmon`/`PowerShell`/`DNS` or Linux `systemd-journald` `SYSLOG_IDENTIFIER == "sysmon"`) via `connectors: routing/*` into homogeneous per-log-type pipelines (`[memory_limiter, filter/*, resourcedetection, transform/*, batch]`) using `send_batch_max_size` (never `max_batch_size`).

### B. OpenTelemetry `googlecloudexporter` (`exporters: googlecloud`) & Cloud Logging Sinks

1. **ADC Authentication & IAM Impersonation**: Enable `logging.googleapis.com` (`roles/logging.logWriter`), `monitoring.googleapis.com` (`roles/monitoring.metricWriter`), and `cloudtrace.googleapis.com` (`roles/cloudtrace.agent`). Omit `project:` under `exporters.googlecloud` so **ADC** resolves the project from the GCE/GKE Metadata Server (`169.254.169.254`), or use `impersonate:` (`target_principal`, `subject`, `delegates` with `roles/iam.serviceAccountTokenCreator`).
2. **Log Naming (`log.default_log_name`) & Monitored Resource Mapping (`resourcedetection`)**: Set `log.default_log_name` (`projects/<project_id>/logs/<default_log_name>`) for downstream `sinks/bp_(auditd|gcs_vpn_config_access|hw_logs|iap|journald|k8s_audit|k8s|keycloak|linux_sysmon|pfsense_syslogs|secure|vpc)_logs` filters. Pair `resourcedetection` (`detectors: [gcp, system]`, `hostname_sources: [os]`) with `googlecloudexporter` to map `cloud.account.id`, `cloud.region`, `cloud.availability_zone`, `host.id`, `k8s.cluster.name`, `k8s.namespace.name`, `k8s.pod.name`, and `k8s.container.name` to `gce_instance`/`k8s_container`/`k8s_node`/`k8s_pod` (`resource.labels.project_id`, `instance_id`, `node_id`, `zone`), deriving `attributes["bp_env_id"]` (`dev`, `test`, `preprod`, `prod`) via OTTL `IsMatch`.
3. **Cloud Monitoring Label Collision Hygiene**: Set `metric.service_resource_labels: false` (or deduplicate via `transform`) to prevent `"Duplicate label key encountered"` on `service_name`/`service_namespace`/`service_instance_id`, and use `metric.resource_filters` to selectively promote resource attributes.

### C. OpenTelemetry Collector Security Hardening, Troubleshooting & Go `pprof` Profiling

1. **Security Hardening**: Validate offline (`OIQ_OTEL_COLLECTOR_HOME=/opt/observiq-otel-collector /opt/observiq-otel-collector/observiq-otel-collector validate --config=/tmp/config.yaml`); run non-root (`otel` / `observiq-otel-collector` with `setfacl -m u:otel:r` or `AmbientCapabilities=CAP_DAC_READ_SEARCH`); inject secrets via `${env:SECOPS_SA_CREDS_PATH}` (`configopaque.String`) and redact `http.request.header.authorization`/cookies/PII via OTTL `delete_key`/`replace_pattern`; and bind diagnostics strictly to `127.0.0.1` (`health_check` `:13133`, Prometheus `:8888`, `pprof` `:1777`, `zPages` `:55679`, never `0.0.0.0`).
2. **Troubleshooting & `pprof`**: Place `memory_limiter` (`check_interval: 1s`, `limit_percentage: 75`, `spike_limit_percentage: 20`) first in every pipeline; monitor `http://127.0.0.1:8888/metrics` (`otelcol_receiver_accepted_log_records`, `otelcol_exporter_sent_log_records`, `otelcol_exporter_send_failed_log_records`, `otelcol_exporter_queue_size`); and inspect `http://127.0.0.1:1777/debug/pprof/` (`cpu.prof` `runtime.gcBgMarkWorker` / `chronicleexporter` gzip, `heap.prof` `batch`/`sending_queue` backpressure, `goroutine.txt` stalled HTTP/2 or proxy sockets).

---

## 7. OTTL Engineering, body State Machine and Detection-Safe Filtering

### A. Non-Negotiable OTTL Grammar & Function Taxonomy (`transform:2`, `filter-by-condition:3`, `secops_filter:2`)

1. **Lexical & Operator Invariants**:
   * **Double Quotes Only**: Enclose string literals and map keys in double quotes (`attributes["log_type"] == "WINEVTLOG"`). Single quotes (`'...'`) are syntax errors.
   * **Lowercase Word Booleans & `nil`**: Use lowercase `and`, `or`, `not` (never `&&`, `||`, `!`), `true`/`false`, and `nil` (never `null`, `NULL`, `None`). Wrap `or` groups in parentheses when combined with `and`.
   * **Double-Escaped Regex Backslashes**: OTTL unescapes string literals before compiling Go RE2 regexes; write `\d`, `\s`, `\b`, and `\.` as `\\d`, `\\s`, `\\b`, and `\\.` (`IsMatch(body.string, "(?i)\\bsshd\\[\\d+\\]")`).
   * **Log Context (`ottllog`) Root Paths**: `body` (`any`), `body.string` (`string`), `attributes`, `resource.attributes`, `instrumentation_scope`, `time`, `time_unix_nano`, `observed_time`, `observed_time_unix_nano`, `severity_number`, `severity_text`, `flags`, `trace_id`, `span_id`, `dropped_attributes_count`, and `cache` (per-item scratchpad map).
2. **Editors (`lowercase`) vs. Converters (`PascalCase`)**:
   * **Editors (Lowercase - Top-Level `transform:2` Statements Only)**: Mutate in-place (optionally `where <cond>`): `set(target, val)`, `delete_key(map, key)`, `delete_matching_keys(map, regex)`, `keep_keys(map, [keys...])`, `keep_matching_keys(map, regex)`, `replace_pattern(target, regex, repl)`, `replace_match(target, glob, repl)`, `replace_all_matches(map, glob, repl)`, `replace_all_patterns(map, "key"|"value", regex, repl)`, `merge_maps(targetMap, srcMap, "insert"|"update"|"upsert")`, `flatten(map)`, `truncate_all(map, limit)`, `limit(map, limit, [priorityKeys])`, `append(slice, val)`.
   * **Converters (PascalCase - Expressions & Filter Conditions)**: Return values/booleans without mutating: `IsMatch(target, regex)`, `HasPrefix(target, prefix)`, `HasSuffix(target, suffix)`, `IsMap(x)`, `IsString(x)`, `IsInt(x)`, `IsDouble(x)`, `IsBool(x)`, `IsList(x)`, `IsValidLuhn(x)`, `IsInCIDR(ip, [cidrs...])`, `Concat([vals...], delim)`, `Split(target, delim)`, `Substring(target, start, len)`, `ConvertCase(target, "lower"|"upper"|"snake"|"camel")`, `Trim(target)`, `ExtractPatterns(target, "(?P<name>...)")`, `ExtractGrokPatterns(target, grok, true)`, `Len(x)`, `ParseJSON(str)`, `ParseKeyValue(str, "=", " ")`, `ParseXML(str)`, `ParseSimplifiedXML(str)`, `ParseCSV(str, hdr)`, `Format(fmt, [args...])`, `Int(x)`, `Double(x)`, `String(x)`, `Bool(x)`, `SHA256(x)`, `SHA1(x)`, `MD5(x)`, `FNV(x)`, `Base64Decode(x)`, `UUID()`, `Now()`, `Time(str, fmt)`, `UnixSeconds(t)`, `UnixMilli(t)`, `UnixMicro(t)`, `UnixNano(t)`, `Duration(str)`.

### B. Pipeline `body` State Machine (`STRING` -> `MAP` -> `STRING`) & Silent Fail-Open Prevention (`error_mode: ignore`)

1. **Tracing `body` Type Transitions Across Bindplane Processors**:
   * **Stage 1 (Before `parse_json:3` - `body` is `STRING`)**: Raw text resides in `body` / `body.string`.
   * **Stage 2 (After `parse_json:3` - `body` is `MAP`)**: `parse_json:3` parses JSON into a structured map in `body`. Place `filter-by-condition:3` processors **immediately after `parse_json:3`** (before `copy_field_v2:3` and `google_secops_standardization:5`). Index map keys via `body["id.orig_h"]`, `body["id.resp_p"]`, `body["query"]`. **Never** pass `body` directly to `IsMatch(body, "...")` while `body` is a `MAP` (runtime type error).
   * **Stage 3 (After `google_secops_standardization:5` or `marshal:5` - `body` is `STRING`)**: Standardization serializes `body` back to a JSON string and stamps `attributes["chronicle_log_type"]`. Indexing `body["id.resp_p"]` after standardization evaluates to `nil`.
   * **Reorder Hazard (`error_mode: ignore`)**: Under `error_mode: ignore`, any type mismatch evaluates to `false` and **silently fails open** (retaining 100% of noisy logs).
2. **Nested Map Indexing vs. Flat Dotted Keys (`logProcessingPipelines` Silent Fail-Open)**:
   * `ParseJSON(body)` parses JSON objects into nested maps. Writing `body["protoPayload.methodName"]` looks for a literal top-level key containing a dot, evaluates to `nil`, and under `errorMode: IGNORE` **silently fails open**.
   * Always use nested bracket indexing: `body["protoPayload"]["methodName"]` and `body["protoPayload"]["authenticationInfo"]["principalEmail"]` (never `attributes["protoPayload..."]` for GCP Cloud Audit payloads, which reside in `body`).
3. **`error_mode: propagate` vs. `ignore` on `journald` Map Bodies & YAML `strconv.Unquote` Escaping**:
   * **Silent No-Op Trap (`replace_pattern` on Non-String Targets)**: Receivers like `journald` emit `body` as a structured `pcommon.Map` (keys `"MESSAGE"`, `"SYSLOG_IDENTIFIER"`, `"_HOSTNAME"`), not a `string`. Passing a non-string target to `replace_pattern(body, ...)` (or `body["MESSAGE"]` when `journald` serializes ANSI escape bytes as an integer slice `[27,91,...]`) returns `nil` **with zero error even when `error_mode: propagate` is set**, leaking 100% of credentials unless targeting `body["MESSAGE"]`.
   * **Batch-Drop Trap & Short-Circuit Guards**: Conversely, indexing `body["SYSLOG_IDENTIFIER"]` or `body["MESSAGE"]` on any `journald` record whose `body` is a `Str` or empty raises `"log bodies of type Str cannot be indexed"`, rejecting the **entire log batch** under `error_mode: propagate`. Always guard map indexing left-to-right with `IsMap(body)` and `IsString(body["MESSAGE"])` (`where IsMap(body) and body["SYSLOG_IDENTIFIER"] == "<unit>" and IsString(body["MESSAGE"])`).
   * **YAML Single-Quoted `'...'` vs. OTTL String Escaping**: In YAML single-quoted strings (`'...'`), backslashes are **100% literal** (only `''` escapes `'`; doubling `\"` to `\\"` breaks OTTL string lexing by closing `"..."` early). Only OTTL's Go `strconv.Unquote` unescapes once before compiling RE2: use **1 backslash** for quotes (`\"`), **2 backslashes** for regex brackets (`\\[` -> `\[`), and **4 backslashes** for JSON escaped chars (`\\\\.` -> `\\.`).

### C. Detection-Safe Filtering Denylist, Tuple Pinning, DNS `0x20` & Production Recipes

1. **Detection Safety & Tuple-Pinning Rules**:
   * **Never-Drop Lateral Movement / Poisoning Ports**: Never drop **`UDP/5355` (LLMNR)**, **`UDP/137`, `138`, `139` (NBT-NS - watch for `131` typos meant for `137`)**, **`445` (SMB)**, **`135` (MS-RPC)**, **`88` (Kerberos)**, or **`389`/`636` (LDAP/LDAPS)**. In multicast discovery filters, drop only **`1900` (SSDP)** and **`5353` (mDNS)**.
   * **Tuple Pinning & DNS `0x20` Case Normalization**: Fix noisy host daemons (`timesyncd`/`chrony`/`ndots`) first and pin stopgap OTTL filters to the exact `(body["id.orig_h"], body["id.resp_p"] == 53, ConvertCase(body["query"], "lower"))` tuple (never drop domains fleet-wide; always use `ConvertCase(..., "lower")` for DNS `0x20` mixed-case queries). Note that in Zeek (`BRO_JSON`), every `dns` event also writes a `conn` log on `id.resp_p == 53`, and never drop HTTPS (`443`) to shared cloud/CDN IPs without inspecting `ssl.server_name`.
2. **Validated OTTL Filter & Transform Recipes (Verify via `../scripts/validate_ottl.py`)**:
   * **Zeek (`BRO_JSON`) Post-`parse_json:3` Drops (`--body-state map`)**:
     * Broadcast/Multicast: `body["id.resp_h"] == "255.255.255.255" or IsMatch(body["id.resp_h"], "^(224|239)\\.\\d+\\.\\d+\\.\\d+$") or IsMatch(ConvertCase(body["id.resp_h"], "lower"), "^ff0[0-9a-f]:")`
     * Multicast Ports (`1900`/`5353` only): `body["id.resp_p"] == 1900 or body["id.resp_p"] == 5353`
     * Tuple-Pinned DNS Stopgap: `body["id.resp_p"] == 53 and ((IsMatch(ConvertCase(body["query"], "lower"), "^ntp\\.ubuntu\\.com(\\.example\\.internal)?$") and (body["id.orig_h"] == "192.0.2.10" or body["id.orig_h"] == "192.0.2.11")) or ((ConvertCase(body["query"], "lower") == "www.msftconnecttest.com" or ConvertCase(body["query"], "lower") == "ipv6.msftconnecttest.com") and body["id.orig_h"] == "192.0.2.10"))`
   * **Windows (`WINEVTLOG` Raw XML) & Linux (`NIX_SYSTEM`) Chaff (`--body-state string`)**:
     * Windows `4703`: `IsMatch(body.string, "<EventID>4703</EventID>") and IsMatch(body.string, "(?i)(C:\\\\Windows\\\\System32\\\\svchost\\.exe|C:\\\\Program Files\\\\Puppet Labs\\\\Puppet\\\\puppet\\\\bin\\\\ruby\\.exe)")`
     * Linux `multipathd`/`CRON`: `IsMatch(body.string, "multipathd\\[\\d+\\]:\\s+sda:\\s+(failed to get (sgio|sysfs|udev) uid|add missing path)") or IsMatch(body.string, "CRON\\[\\d+\\]:\\s+pam_unix\\(cron:session\\):\\s+session\\s+(opened|closed)\\s+for\\s+user\\s+root")`
   * **In-Pipeline Secret Redaction (`transform:2`, `--mode statement`)**:
     * Raw string body (`body.string`): `replace_pattern(body.string, "(?i)(authorization:\\s*bearer\\s+|password=|apikey=|api_key=|secret=)[^&\"'\\s]+", "$1REDACTED") where body.string != nil`
     * `journald` Map `body["MESSAGE"]` Go `http.Header` JSON arrays (covering raw non-`Bearer` mobile `Authorization` tokens, browser `Cookie` `session_token` JWTs, `Set-Cookie`, and `X-Api-Key` inside YAML `'...'`):
       `- 'replace_pattern(body["MESSAGE"], "(?i)\"(Authorization|Cookie|Set-Cookie|X-Api-Key)\":\\[\"(?:\\\\.|[^\"\\\\])*\"(?:,\"(?:\\\\.|[^\"\\\\])*\")*\\]", "\"$1\":[\"<REDACTED>\"]") where IsMap(body) and body["SYSLOG_IDENTIFIER"] == "api-gateway" and IsString(body["MESSAGE"])'`
     * **Post-Deploy Upstream Redaction Verification**: Never validate collector redaction solely against `metadata.description` (which may be masked downstream by a Google SecOps parser while raw logs in Cloud Logging, GCS WORM, and SecOps `raw` retain cleartext tokens). Run a post-restart negative RE2 sweep against `raw` (`raw = /"(Authorization|Cookie|Set-Cookie|X-Api-Key)":\["(?!<REDACTED>")/ nocase`) paired with a positive canary event.
   * **Bindplane REST API (`/v1`) & Native `logProcessingPipelines` API**:
     * Bindplane (`X-Bindplane-Api-Key`, `X-Bindplane-Account-ID`): `GET /v1/configurations/{name}`, `GET /v1/processors/{name}`, `POST /v1/apply` (`{"resources": [...]}` for `filter-by-condition:3`, `secops_filter:2`, `transform:2`), `POST /v1/rollout/{config_name}`.
     * Google SecOps Native Pipelines: `GET` / `PATCH https://{region}-chronicle.googleapis.com/v1alpha/projects/{project}/locations/{region}/instances/{customer_id}/logProcessingPipelines/{pipe_id}?updateMask=processors`.
