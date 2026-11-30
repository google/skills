# Network Appliances (Joint CSA 250204) & Threat-Driven Protective Monitoring

<!-- disableFinding(LINE_OVER_80) -->

This module operationalizes the **FBI, CISA, UK NCSC, ASD/ACSC, CCCS, and NCSC-NZ Joint Cybersecurity Advisory CSA 250204** (*Guidance on digital forensics and protective monitoring specifications for producers of network devices and appliances*, February 4, 2025) alongside the **UK NCSC Logging and Protective Monitoring Guidance** and **CISA Advisories (`AA26-194A`, `AA24-060A`, `AA26-222A`)**.

---

## 1. Overcoming the Network Appliance "EDR Blind Spot" (Joint CSA 250204)

Perimeter routers, VPN concentrators (Ivanti Connect Secure, FortiGate SSL-VPN, Palo Alto GlobalProtect, Cisco ASA/FTD), firewalls, and Network-Attached Storage (NAS) devices represent the most dangerous visibility gap in enterprise networks:

1. **No Traditional EDR Support**: Closed-source appliance operating systems do not support host EDR agents.
2. **Volatile Memory & Log Tampering**: Advanced threat actors (`Volt Typhoon`, `Salt Typhoon`, `ArcaneDoor`) deploy memory-resident implants (`Line Dancer`, `UPSTYLE`) that intercept system calls, wipe local `/var/log` files, or hook built-in vendor Integrity Checker Tools (ICT) to report a clean status (`AA24-060A`).

### Mandatory Protective Monitoring Specifications (CSA 250204 Baseline)
To defend network appliances and non-EDR VPN routers before and after compromise, enforce four architectural specifications:

* **Specification 1: Immediate Out-of-Band mTLS Syslog (RFC 5425) & NetFlow/IPFIX Streaming to Bindplane OP**:
  * Appliances must stream authentication events, administrative CLI/WebGUI commands, firmware/configuration modifications, and crash dumps **immediately in real time** over **out-of-band mTLS syslog (RFC 5425)** AND stream **NetFlow/IPFIX** connection telemetry directly to an isolated collector (**Bindplane OP**). Never rely on local disk ring buffers.
* **Specification 2: Cryptographic Firmware & Runtime Memory Verification**:
  * Schedule daily automated out-of-band hash comparisons of running OS images, bootloaders, and configuration files against golden vendor SHA-256 manifests stored offline.
* **Specification 3: Inside-Out East-West Egress Monitoring from the VPN Internal Interface IP (NetFlow / IPFIX / Zeek)**:
  * Because an attacker controlling an edge appliance can mute its outbound syslog, defenders must monitor the appliance **from the internal network side** (via NetFlow/IPFIX streaming to Bindplane OP, an independent network tap / Zeek sensor, or internal firewall rules) covering all traffic originating from the **VPN internal interface IP** (or router/firewall internal interface IP).
  * Alert immediately if the VPN/edge appliance internal interface IP initiates east-west connections to Domain Controllers or Tier-0 servers over SMB (`445`), LDAP (`389`/`636`), WinRM (`5985`/`5986`), RDP (`3389`), RPC (`135`), or SSH (`22`) outside of explicit authentication proxy flows.
* **Specification 4: End-of-Life (EOL) & Management Plane Isolation (`AA26-194A`) & Safe WireGuard State Dumps**:
  * Per CISA `AA26-194A` (FSB Center 16 router exploitation), disable all unencrypted management protocols (Telnet, HTTP, SNMPv1/v2c, Cisco Smart Install port `4786`) and never expose appliance management interfaces to the public internet.
  * When dumping active WireGuard interface and peer tunnel states (`wg show all dump`) for support tickets, always redact private keys (`<REDACTED_PRIVKEY>`), preshared keys (`<REDACTED_PSK>`), and public keys (`srv_pub_key_N` and `peer_pub_key_N`):
    `wg show all dump | awk -F'\t' 'OFS="\t" {if (NF==5) {$2="<REDACTED_PRIVKEY>"; $3="srv_pub_key_" (++s)} if (NF==9) {$2="peer_pub_key_" (++p); if ($3!="(none)") $3="<REDACTED_PSK>"} print}'`
* **Specification 5: Non-EDR Smart Controllers (`OT ZT 1.7.1`), OT Engineering Workstations (`EWS`), & Out-of-Band Server BMCs (`iDRAC` / `iLO` / `Redfish`)**:
  * Enforce separate **`view` vs. `change` access levels** (`OT ZT 1.7.1`) and config change verification (`2.6.2`) on industrial smart controllers via passive SPAN/TAP sensors (`BRO_JSON`, `DRAGOS`, `NOZOMI_GUARDIAN`) and proxy-based Comply-to-Connect (`C2C`, `2.2.1`).
  * Under NSA `CSI_HARDENING_OT_WITH_ZT` (Oct 2026) Activities `4.4.1`, `4.4.3`, and `7.1.2`, log all OT Engineering Workstation (EWS) USB/removable media peripheral connections, transient PLC programming sessions (`S7comm` `TCP/102`, `Modbus` `TCP/502`, `EtherNet/IP` `TCP/44818`), and FIM on PLC logic files (`.ACD`, `.L5X`, `.S7P`).
  * Isolate out-of-band server BMCs (`Dell iDRAC`, `HPE iLO`, `Supermicro IPMI` / `Redfish`) on a dedicated management VLAN, stream Redfish/syslog audit logs (virtual media mounts, firmware flashes, local BMC user changes) over **RFC 5425 mTLS syslog to Bindplane OP**, and apply **inside-out east-west egress monitoring** alerting on any outbound connection initiated by a BMC IP.

---

## 2. Firewall & Router Parser Invariants (`PFSENSE`, `PAN_FIREWALL`, `FORTINET_FIREWALL`)

### A. Netgate pfSense Plus (`log_type = "PFSENSE"`, Parser v5.0) Gotchas

1. **Split-Brain Hostname Field**: Kernel events (`appname="kernel"`, `STATUS_UPDATE`) populate `principal.hostname`, whereas userland root events (`appname="root"`, `GENERIC_EVENT`) populate `intermediary.hostname`. Always coalesce: `strings.coalesce($e.principal.hostname, $e.intermediary.hostname, $e.principal.asset.hostname)`.
2. **Eliminating Link-Flap / State-Flush Scan False Positives**:
   * When WAN links flap (`dpinger` alarms) or firewall rules reload, `pf` flushes active state table entries. Subsequent returning UDP DNS/NTP packets (`principal.port = 53/123`) and mid-stream TCP packets (`PA`, `A`, `FA` with `data_length > 0`) hit Default Deny (`tracker = 1000000103`), mimicking a massive port scan.
   * **Evasion-Proof Scan Filter**: To detect real Nmap SYN (`-sS`), ACK (`-sA`), or Maimon (`-sM`) scans while eliminating state-flush noise:
     * Exclude UDP source ports 53/123: `not ($e.network.ip_protocol = "UDP" and ($e.principal.port = 53 or $e.principal.port = 123))`.
     * Exclude TCP teardowns and payload-bearing segments: `not ($e.additional.fields["tcp_flags"] = "R" or $e.additional.fields["tcp_flags"] = "RA")` AND `not ($e.network.ip_protocol = "TCP" and $e.additional.fields["data_length"] != "0" and $e.additional.fields["data_length"] != "")`.

---

## 3. UK NCSC Threat-Driven Monitoring & Anti-Alert-Fatigue Design

The UK NCSC **Logging and Protective Monitoring** guidance establishes that effective security monitoring is measured by **mean time to detect true threats**, not gigabytes collected:

* **Rule 1: Work Backward from Consequence**: Map every ingested log field to a specific detection hypothesis or forensic question. If a high-volume log stream cannot be linked to a MITRE ATT&CK technique or THIRF pivot requirement, route it to cold archival storage or drop it at the edge.
* **Rule 2: Suppress Single-Event Noise via Composite Alerting (`AA26-237A`)**:
  * High-frequency reconnaissance events (port probes, failed SMB logons, `whoami`/`net group` discovery commands) must never page Tier-1 analysts directly.
  * Configure single-event discovery rules as non-alerting building blocks (`alert_state = "NOT_ALERTING"`) that emit risk scores into **Google SecOps Entity Risk** or trigger a **Composite Alert** only when 2+ distinct MITRE tactics (e.g., Initial Access + Discovery + Lateral Movement) occur on the same asset within a 2-hour window.

---

## 4. High-Density Google SecOps UDM Hunting Selectors (Network Appliances)

| Threat / Attack Pattern | Authoritative UDM `log_type` & `event_type` | High-Density UDM Field Predicates | Mandatory False-Positive Exclusions |
| :--- | :--- | :--- | :--- |
| **1. Rogue Local Firewall Admin Creation (`CVE-2024-55591` / `AA26-222A`)** | `($e.metadata.log_type = "FORTINET_FIREWALL" or $e.metadata.log_type = "PAN_FIREWALL" or $e.metadata.log_type = "CISCO_ASA_FIREWALL")`<br>`($e.metadata.event_type = "USER_CREATION" or $e.metadata.event_type = "SETTING_CREATION")` | `re.regex($e.metadata.description, "(?i)(Add admin|admin profile|super_admin|forticloud-sync|local-user)")` AND `security_result.action = "ALLOW"` | Exclude authorized out-of-band Ansible/Terraform management IP addresses (`principal.ip in %authorized_mgmt_jump_hosts`). |
| **2. Compromised VPN/Router Internal East-West Pivot (`CSA 250204`)** | `($e.metadata.log_type = "BRO_JSON" or $e.metadata.log_type = "PAN_FIREWALL" or $e.metadata.log_type = "PFSENSE" or $e.metadata.log_type = "WINDOWS_SYSMON")`<br>`event_type = "NETWORK_CONNECTION"` | `principal.ip in %edge_appliance_internal_ips` AND `($e.target.port = 22 or $e.target.port = 135 or $e.target.port = 389 or $e.target.port = 445 or $e.target.port = 636 or $e.target.port = 3389 or $e.target.port = 5985 or $e.target.port = 5986)` AND `security_result.action = "ALLOW"` | Exclude explicitly documented LDAP/RADIUS authentication targets configured for VPN user authentication. |
| **3. Evasion-Proof Firewall Port Scan (`PFSENSE` / `PAN_FIREWALL`)** | `($e.metadata.log_type = "PFSENSE" or $e.metadata.log_type = "PAN_FIREWALL")`<br>`event_type = "NETWORK_CONNECTION"` | `security_result.action = "BLOCK"` AND `not ($e.network.ip_protocol = "UDP" and ($e.principal.port = 53 or $e.principal.port = 123))` AND `not ($e.additional.fields["tcp_flags"] = "R" or $e.additional.fields["tcp_flags"] = "RA")` AND `($e.additional.fields["data_length"] = "0" or $e.additional.fields["data_length"] = "")` (Threshold: `>= 50` distinct target ports in 5m) | Exclude authorized internal vulnerability scanners (`Nessus`, `Qualys`) in `%authorized_scanner_ips`. |
