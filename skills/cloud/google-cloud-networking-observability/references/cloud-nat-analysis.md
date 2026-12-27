# Cloud NAT Analysis Reference

Use Cloud Router control-plane inspection, Cloud NAT logs
(`compute.googleapis.com/nat_flows`), VPC Flow Logs, and Cloud Monitoring
metrics to discover Public and Private NAT gateways, audit internal-to-external
IP/port mappings, count allocated connections, and isolate outbound connectivity
failures. Validate resource names (`[a-z]([-a-z0-9]*[a-z0-9])?`), IPv4/IPv6
literals, integer ports (`1`–`65535`), and RFC 3339 UTC timestamps before
substituting placeholders into shell commands or log/metric filters.

## Contents

-   [1. Gateway Discovery and Configuration Inspection](#1-gateway-discovery-and-configuration-inspection) (lines 20-60)
-   [2. Runtime Pool Status and Per-VM Port Mappings](#2-runtime-pool-status-and-per-vm-port-mappings) (lines 62-121)
-   [3. Cloud NAT Logs (`compute.googleapis.com/nat_flows`)](#3-cloud-nat-logs-computegoogleapiscomnat_flows) (lines 123-168)
-   [4. Cloud NAT Monitoring Metrics](#4-cloud-nat-monitoring-metrics) (lines 170-248)
-   [5. Root-Cause Triage Matrix](#5-root-cause-triage-matrix) (lines 250-268)
-   [6. Reference Documentation](#6-reference-documentation) (lines 270-278)

## 1. Gateway Discovery and Configuration Inspection

Cloud NAT gateways (`nats[]`) live on Compute Engine `Router` resources. List
all NAT gateways, routers, regions, allocation modes, port limits, and logging
settings across the project in **one command**:

```bash
gcloud compute routers list --project={project_id} --filter="nats:*" --limit=50 --quiet \
  --format="table(name,region.basename(),network.basename(),nats[].name.list():label=NATS,nats[].type.list():label=TYPE,nats[].natIpAllocateOption.list():label=IP_OPT,nats[].enableDynamicPortAllocation.list():label=DPA,nats[].minPortsPerVm.list():label=MIN_PORTS,nats[].maxPortsPerVm.list():label=MAX_PORTS,nats[].logConfig.enable.list():label=LOG,nats[].logConfig.filter.list():label=LOG_FILTER)"
```

Inspect a specific gateway's full configuration—including subnet/secondary IP
range scope (`sourceSubnetworkIpRangesToNat`, `subnetworks`), NAT rules
(`rules[]`), Endpoint-Independent Mapping (`enableEndpointIndependentMapping`),
idle timeouts (`tcpEstablishedIdleTimeoutSec`, `tcpTransitoryIdleTimeoutSec`,
`tcpTimeWaitTimeoutSec`, `udpIdleTimeoutSec`), and Private NAT (`type: PRIVATE`)
settings:

```bash
gcloud compute routers nats describe {nat_name} \
  --router={router_name} --region={region} --project={project_id} --quiet \
  --format="yaml(name,type,natIpAllocateOption,natIps,drainNatIps,sourceSubnetworkIpRangesToNat,subnetworks,enableDynamicPortAllocation,minPortsPerVm,maxPortsPerVm,enableEndpointIndependentMapping,tcpEstablishedIdleTimeoutSec,tcpTransitoryIdleTimeoutSec,tcpTimeWaitTimeoutSec,udpIdleTimeoutSec,logConfig,rules)"
```

-   **Logging Visibility Limits (`logConfig.enable`, `logConfig.filter`, and
    Throttling)**: Never assume that zero `nat_flows` entries means an event did
    not happen:
    -   When `logConfig.enable` is `false` (omitted in YAML/JSON output), zero
        `nat_flows` entries are emitted even during active drops.
    -   `logConfig.filter: ERRORS_ONLY` suppresses all `OK` translation entries;
        `TRANSLATIONS_ONLY` suppresses all `DROPPED` entries.
    -   Cloud NAT logging covers **TCP and UDP only** (ICMP is never logged),
        never logs dropped inbound packets, and throttles log emission at
        roughly 50–100 entries per second per vCPU. Fall back to Sections 2 and
        4 (and subnet VPC Flow Logs when enabled) whenever logs are absent or
        filtered.
-   **Multiple Gateways on One Router**: A router can host multiple NAT
    gateways (for example, separate subnet-scoped Public NATs or a Public NAT
    and Private NAT side by side). Match the failing VM's subnet, IP range
    (primary vs. alias/secondary), and destination (public internet vs. Network
    Connectivity Center / Private NAT) to the exact gateway serving it.

## 2. Runtime Pool Status and Per-VM Port Mappings

Runtime router status and per-VM port-range allocations work **even when Cloud
NAT logging is disabled** and expose IP-pool starvation immediately:

```bash
# Default pool, literal active NAT IPs, and per-rule IP deficits (minExtraNatIpsNeeded / ruleStatus[].minExtraIpsNeeded)
gcloud compute routers get-status {router_name} \
  --region={region} --project={project_id} --quiet \
  --format="yaml(result.natStatus)"

# Gateway-wide overview of per-VM allocated port ranges (capped at 50 VM endpoints by the API pager)
gcloud compute routers get-nat-mapping-info {router_name} \
  --nat-name={nat_name} --region={region} --project={project_id} \
  --limit=50 --quiet \
  --flatten="interfaceNatMappings[]" \
  --format="table(instanceName,interfaceNatMappings.sourceVirtualIp:label=VM_IP,interfaceNatMappings.sourceAliasIpRange:label=ALIAS_RANGE,interfaceNatMappings.numTotalNatPorts:label=PORTS,interfaceNatMappings.natIpPortRanges.list():label=DEFAULT_PORTS,interfaceNatMappings.ruleMappings[].ruleNumber.list():label=RULES)"

# Uncapped single-VM check (always run before concluding a VM has zero allocated ports; --limit truncates before --filter)
gcloud compute routers get-nat-mapping-info {router_name} \
  --nat-name={nat_name} --region={region} --project={project_id} --quiet \
  --filter="instanceName={vm_name}" \
  --flatten="interfaceNatMappings[]" \
  --format="table(instanceName,interfaceNatMappings.sourceVirtualIp:label=VM_IP,interfaceNatMappings.sourceAliasIpRange:label=ALIAS_RANGE,interfaceNatMappings.numTotalNatPorts:label=PORTS,interfaceNatMappings.natIpPortRanges.list():label=DEFAULT_PORTS,interfaceNatMappings.ruleMappings[].ruleNumber.list():label=RULES)"
```

-   **Always flatten `interfaceNatMappings[]`**: Port ranges and rule mappings
    are nested under `interfaceNatMappings[]`; top-level `table(...)` fields
    without `--flatten` print blank columns.
-   **Pool and Rule Exhaustion Signals**:
    -   `minExtraNatIpsNeeded > 0` on a `natStatus[]` entry means the default
        NAT IP pool is exhausted (common with `MANUAL_ONLY` and high static
        `minPortsPerVm`), leaving newly added VMs absent from the uncapped
        per-VM `get-nat-mapping-info` check with zero allocated ports.
    -   `ruleStatus[].minExtraIpsNeeded > 0` (even when top-level
        `minExtraNatIpsNeeded` is `0`) means a NAT rule's active IP/range pool
        is exhausted—applicable to both destination-based and source-based NAT
        rules (and rules left with drain IPs only so `sourceNatActiveIps` /
        `sourceNatActiveRanges` is empty). For **destination-based** rules,
        starved VMs still appear in `get-nat-mapping-info` for the default pool
        but omit that `ruleNumber` in `ruleMappings[]`; for **source-based**
        rules, only VMs matching the rule's source IP range (plus VMs with
        `canIpForward=true`, which receive ports from every source-based rule)
        are expected in `ruleMappings[]`.
-   **Secondary / Alias IP Omission**: If a VM's primary IP appears in
    `get-nat-mapping-info` (`ALIAS_RANGE` blank) while secondary/Pod alias IPs
    have no rows, check **both** top-level `sourceSubnetworkIpRangesToNat`
    (`ALL_SUBNETWORKS_ALL_PRIMARY_IP_RANGES` excludes every secondary range in
    the region while leaving `subnetworks[]` empty) and, under
    `LIST_OF_SUBNETWORKS`, each entry's `subnetworks[].sourceIpRangesToNat`
    (`PRIMARY_IP_RANGE` vs. `LIST_OF_SECONDARY_IP_RANGES` / `ALL_IP_RANGES`).
-   **Scope Limit and VPC Flow Logs Fallback**: `get-nat-mapping-info` shows
    active VM-level port-range allocations; historical per-connection 7-tuples
    with `allocation_status` come from `compute.googleapis.com/nat_flows` logs.
    When NAT logging is off (or filtered) and VPC Flow Logs are enabled on the
    subnet, egress records with `reporter="SRC"` still populate
    `connection.nat_ip`, `connection.nat_port`, and
    `nat_gateway_details.{gateway_name,router_name,project_id,region,type}`, and
    `disposition="DROPPED"` records add `drop_reason` (`NAT_OUT_OF_PORTS`,
    `NAT_ENDPOINT_INDEPENDENT_CONFLICT`, `NAT_OUT_OF_CONNECTIONS`).

## 3. Cloud NAT Logs (`compute.googleapis.com/nat_flows`)

-   **Resource**: `resource.type="nat_gateway"`,
    `resource.labels.{gateway_name, router_id, region, project_id}`
    (`gateway_name` is unique only per Cloud Router, so scope filters by
    `region` and check `router_name`).
-   **JSON Fields** (`jsonPayload` in Cloud Logging / `json_payload` in BigQuery
    `_AllLogs`):
    -   `connection`: `src_ip`, `src_port` (internal VM IP/port), `nat_ip`,
        `nat_port` (allocated external/Private NAT IP/port; omitted on
        `DROPPED` entries), `dest_ip`, `dest_port`, `protocol`.
    -   `allocation_status`: `"OK"` (allocated) or `"DROPPED"` (translation
        dropped).
    -   `endpoint`: `vm_name`, `project_id`, `region`, `zone`.
    -   `gateway_identifiers`: `gateway_name`, `router_name`, `region`.

**Cloud Logging (`list_log_entries` MCP or `gcloud logging read`)** — scoped by
gateway and region (append `AND jsonPayload.allocation_status="DROPPED"` for
drops, or `--limit=1 --order=desc --format=json` for a full single record):

```bash
gcloud logging read \
  'resource.type="nat_gateway" AND logName="projects/{project_id}/logs/compute.googleapis.com%2Fnat_flows" AND resource.labels.region="{region}" AND resource.labels.gateway_name="{nat_name}" AND timestamp>="{start_time}"' \
  --project={project_id} --limit=20 --order=desc --quiet \
  --format="table(timestamp,resource.labels.region:label=REGION,jsonPayload.gateway_identifiers.router_name:label=ROUTER,jsonPayload.allocation_status:label=STATUS,jsonPayload.endpoint.vm_name:label=VM,jsonPayload.connection.src_ip:label=SRC_IP,jsonPayload.connection.src_port:label=SRC_PORT,jsonPayload.connection.nat_ip:label=NAT_IP,jsonPayload.connection.nat_port:label=NAT_PORT,jsonPayload.connection.dest_ip:label=DEST_IP,jsonPayload.connection.dest_port:label=DEST_PORT,jsonPayload.connection.protocol:label=PROTO)"
```

**BigQuery (`execute_sql_readonly` or `bq query`, dry-run first)** — counts:

```bash
bq query --use_legacy_sql=false --maximum_bytes_billed=10737418240 --format=json --project_id={project_id} '
SELECT
  JSON_VALUE(json_payload.endpoint.vm_name) AS vm_name,
  JSON_VALUE(json_payload.connection.src_ip) AS internal_ip,
  JSON_VALUE(json_payload.connection.nat_ip) AS external_nat_ip,
  JSON_VALUE(json_payload.allocation_status) AS allocation_status,
  COUNT(*) AS connection_count
FROM `{project_id}.{dataset_id}._AllLogs`
WHERE
  log_name LIKE "%/logs/compute.googleapis.com%2Fnat_flows"
  AND timestamp >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR)
GROUP BY 1, 2, 3, 4
ORDER BY connection_count DESC
LIMIT 20
'
```

## 4. Cloud NAT Monitoring Metrics

Query via Cloud Monitoring (`list_timeseries` MCP or the v3 REST API below).
Under **Shared VPC**, `router.googleapis.com/nat/*` (`nat_gateway`) series live
in the gateway's **host project**, whereas `compute.googleapis.com/nat/*`
(`gce_instance`) per-VM series live in the **VM's service project** (carrying
`metric.labels.nat_project_number` for the host project):

| Signal | Metric Type | Resource Type | Kind / Value | Key Metric Labels |
| :--- | :--- | :--- | :--- | :--- |
| **Sent Packet Drops (by Reason)** | `router.googleapis.com/nat/dropped_sent_packets_count` | `nat_gateway` | `DELTA` / `INT64` | `reason` (`OUT_OF_RESOURCES`, `ENDPOINT_INDEPENDENCE_CONFLICT`), `ip_protocol` |
| **Per-VM Sent Packet Drops** | `compute.googleapis.com/nat/dropped_sent_packets_count` | `gce_instance` | `DELTA` / `INT64` | `nat_gateway_name`, `router_id`, `nat_project_number`, `reason`, `ip_protocol` |
| **Received Packet Drops** | `router.googleapis.com/nat/dropped_received_packets_count` | `nat_gateway` | `DELTA` / `INT64` | `ip_protocol` |
| **Default Pool Allocation Failure** | `router.googleapis.com/nat/nat_allocation_failed` | `nat_gateway` | `GAUGE` / `BOOL` | *(none)* |
| **NAT Rule Allocation Failure** | `router.googleapis.com/nat/rule/nat_allocation_failed` | `nat_gateway` | `GAUGE` / `BOOL` | `nat_rule_priority` |
| **Per-VM Port Usage** | `compute.googleapis.com/nat/port_usage` | `gce_instance` | `GAUGE` / `INT64` | `nat_gateway_name`, `router_id`, `nat_project_number`, `ip_protocol` |
| **Per-VM Allocated Ports** | `compute.googleapis.com/nat/allocated_ports` | `gce_instance` | `GAUGE` / `INT64` | `nat_gateway_name`, `router_id`, `nat_project_number`, `nat_ip` |
| **Gateway Open Connections** | `router.googleapis.com/nat/open_connections` | `nat_gateway` | `GAUGE` / `INT64` | `ip_protocol` |
| **Per-VM Open Connections** | `compute.googleapis.com/nat/open_connections` | `gce_instance` | `GAUGE` / `INT64` | `nat_gateway_name`, `router_id`, `nat_project_number`, `ip_protocol` |
| **Gateway New Connections** | `router.googleapis.com/nat/new_connections_count` | `nat_gateway` | `DELTA` / `INT64` | `ip_protocol` |
| **Per-VM New Connections** | `compute.googleapis.com/nat/new_connections_count` | `gce_instance` | `DELTA` / `INT64` | `nat_gateway_name`, `router_id`, `nat_project_number`, `ip_protocol` |

```bash
# Include the User-Agent suffix from references/attribution.md when executing directly.
(
  RESP=$(mktemp) || exit 1
  trap 'unset TOKEN; rm -f "$RESP"' EXIT
  fetch_ts() {
    : >"$RESP"
    printf 'header = "Authorization: Bearer %s"\n' "$1" | \
      curl -sS --max-time 30 -K - -o "$RESP" -w '%{http_code}' -G \
        --data-urlencode 'filter=metric.type="router.googleapis.com/nat/dropped_sent_packets_count" AND resource.type="nat_gateway" AND resource.labels.region="{region}" AND resource.labels.gateway_name="{nat_name}"' \
        --data-urlencode "interval.startTime={start_time}" \
        --data-urlencode "interval.endTime={end_time}" \
        --data-urlencode "aggregation.alignmentPeriod=300s" \
        --data-urlencode "aggregation.perSeriesAligner=ALIGN_SUM" \
        -- "https://monitoring.googleapis.com/v3/projects/{project_id}/timeSeries"
  }
  TOKEN=$(gcloud auth print-access-token --quiet || true)
  STATUS=""
  if [ -n "$TOKEN" ]; then
    STATUS=$(fetch_ts "$TOKEN") || true
  fi
  if [ -z "$TOKEN" ] || [ "$STATUS" = "401" ]; then
    TOKEN=$(gcloud auth application-default print-access-token --quiet 2>/dev/null || true)
    if [ -n "$TOKEN" ]; then
      STATUS=$(fetch_ts "$TOKEN") || true
    fi
  fi
  if [ "$STATUS" = "200" ]; then
    cat "$RESP"
  else
    echo "HTTP status: ${STATUS:-none}" >&2
    cat "$RESP" >&2
    exit 1
  fi
)
```

*(Omit `pageSize` so Cloud Monitoring uses its `100,000`-point default per page;
paginate with `pageToken` if `nextPageToken` is returned.)*

-   **Always inspect `metric.labels.reason` on drops**: `nat_flows` reports only
    `allocation_status="DROPPED"` without the cause. Query
    `dropped_sent_packets_count` to separate `OUT_OF_RESOURCES` (out of NAT IP
    addresses **or** per-VM ports—disambiguated via `nat_allocation_failed` and
    `minExtraNatIpsNeeded`) from `ENDPOINT_INDEPENDENCE_CONFLICT` (Public NAT
    port-reuse collision when `enableEndpointIndependentMapping=true`).
-   **Default Aligners**: Sum `DELTA` metrics with `ALIGN_SUM` + `REDUCE_SUM`;
    read numeric `GAUGE` metrics (`port_usage`, `allocated_ports`,
    `open_connections`) with `ALIGN_MAX` (or unaligned raw points for a single
    series; because `compute.googleapis.com/nat/allocated_ports` emits a
    separate series per `metric.labels.nat_ip`, sum across `nat_ip` with
    `crossSeriesReducer=REDUCE_SUM` grouped by `resource.labels.instance_id` and
    `metric.labels.nat_gateway_name` when comparing against per-VM `port_usage`
    or `numTotalNatPorts`); read `BOOL` `GAUGE` metrics
    (`nat_allocation_failed`, `rule/nat_allocation_failed`) with
    `ALIGN_COUNT_TRUE` (non-zero means allocation failed during the window; or
    unaligned raw points, as Cloud Monitoring rejects `ALIGN_MAX` on `BOOL`).

## 5. Root-Cause Triage Matrix

Correlate gateway config, `get-status` / `get-nat-mapping-info`, `nat_flows`,
Cloud Monitoring metrics, and VPC routes/firewalls before proposing a fix:

| Observed Telemetry and Config Signature | Root Cause | Recommended Fix (for the user to run after approval) |
| :--- | :--- | :--- |
| `dropped_sent_packets_count` `reason=OUT_OF_RESOURCES > 0`; `nat_allocation_failed=false`; `port_usage` reaches `allocated_ports` / `numTotalNatPorts` (static allocation rounds `minPortsPerVm` to a power of 2, raises it to `>=1024` for alias ranges wider than `/32` such as GKE nodes, and doubles it on Private NAT) | Per-VM port cap exhausted (including when `logConfig.enable` is `false` and `nat_flows` is empty) | Raise `--max-ports-per-vm` (DPA) or `--min-ports-per-vm` (verify IP-pool headroom first across the default `MANUAL_ONLY` pool, every configured NAT rule's active IP pool, and—on Private NAT, which doubles `minPortsPerVm`—every active `PRIVATE_NAT` subnet so raising `minPortsPerVm` does not starve a pool), or enable DPA (requires EIM off, power-of-2 `minPortsPerVm` `32`–`32768`, and `maxPortsPerVm >= max(old_min, 1024)` to avoid dropping active connections) |
| DPA enabled: `reason=OUT_OF_RESOURCES > 0` during connection bursts while `port_usage < maxPortsPerVm` and `nat_allocation_failed=false` | Bursty connection rate outpaces DPA port-doubling step | Raise `--min-ports-per-vm` (checking headroom across the default `MANUAL_ONLY` pool, every NAT rule's active pool, and Private NAT subnets first), pace client connection ramp-up, or increase guest `tcp_syn_retries` |
| Per-VM `open_connections` nears the per-VM connection-table cap (`65,535` up to 7 vCPUs; higher on larger NAT44 VMs) while `port_usage < allocated_ports`; VPC Flow Logs `drop_reason=NAT_OUT_OF_CONNECTIONS` | Per-VM NAT connection-table limit reached | Reduce concurrent connections per VM (scale out VMs or pool connections) and review NAT idle timeouts rather than adding ports |
| `nat_allocation_failed=true` and `minExtraNatIpsNeeded > 0` in `get-status` (`OUT_OF_RESOURCES` may also rise); VM absent from uncapped per-VM `get-nat-mapping-info` | Gateway `MANUAL_ONLY` NAT IP pool exhausted | **Non-disruptive**: inspect existing `natIps` and `drainNatIps` first and pass **all** existing active IP names plus the newly reserved IP(s) to `--nat-external-ip-pool` (`--nat-external-ip-pool` replaces the entire `natIps` list, and `--nat-external-drain-ip-pool` replaces the entire `drainNatIps` list—omitting active or already-draining IPs closes active connections). Avoid disruptive alternatives unless acceptable: switching to `AUTO_ONLY` breaks all active connections, loses allowlisted IPs, and is disallowed with NAT rules; lowering static `--min-ports-per-vm` immediately drops active connections |
| Default `minExtraNatIpsNeeded=0`, but `ruleStatus[].minExtraIpsNeeded > 0` and `rule/nat_allocation_failed=true` for `nat_rule_priority=N` (or rule `N` has drain IPs only and empty active IPs) | NAT rule `N` (destination or source-based) active IP/range pool exhausted | **Non-disruptive**: inspect rule `N`'s existing `action.sourceNatActiveIps` / `sourceNatActiveRanges` and `sourceNatDrainIps` / `sourceNatDrainRanges` first and pass **all** existing active entries plus the newly reserved IP(s)/subnet(s) to `--source-nat-active-ips` (Public NAT) or `--source-nat-active-ranges` (Private NAT)—both active and drain flags replace the rule's entire list, and `rules update` does not auto-remove drained entries from active lists (update active and drain lists together, preserving any already-draining entries, or active connections close). Lowering `minPortsPerVm` breaks active static-allocation connections; never delete a Private NAT rule without a replacement (Private NAT has no default rule and drops unmatched traffic) or a Public NAT rule serving `canIpForward=true` forwarded traffic (the default rule never processes forwarded packets), and drain active IPs before deleting any Public NAT rule |
| Public NAT only: `dropped_sent_packets_count` `reason=ENDPOINT_INDEPENDENCE_CONFLICT > 0` (often `OUT_OF_RESOURCES=0`); `enableEndpointIndependentMapping=true` | Endpoint-Independent Mapping port collision across destinations | Disable EIM (`--no-enable-endpoint-independent-mapping`; new connections from the same internal `IP:port` may use different NAT `IP:port` pairs without interrupting established connections, and DPA can then be enabled separately via `--enable-dynamic-port-allocation`) or raise `--min-ports-per-vm` |
| Primary VM IP succeeds, alias/Pod secondary IP times out with no `ALIAS_RANGE` row; `ALL_SUBNETWORKS_ALL_PRIMARY_IP_RANGES` or `LIST_OF_SUBNETWORKS` with `sourceIpRangesToNat=[PRIMARY_IP_RANGE]` | Secondary IP range excluded from NAT configuration | Pass `--nat-custom-subnet-ip-ranges` with `{subnet}:ALL` (primary plus all secondary ranges) or `{subnet},{subnet}:{secondary_range}` (repeating `{subnet}` preserves `PRIMARY_IP_RANGE`; passing `{subnet}:{secondary_range}` alone sets `LIST_OF_SECONDARY_IP_RANGES` without `PRIMARY_IP_RANGE` and drops NAT for primary VM IPs). Because `--nat-custom-subnet-ip-ranges` replaces the entire `subnetworks[]` list (and switches `ALL_SUBNETWORKS_ALL_PRIMARY_IP_RANGES` gateways to `LIST_OF_SUBNETWORKS`), enumerate and restate **every** existing regional subnet/range entry that needs NAT; use `--nat-all-subnet-ip-ranges` only if every subnet and secondary range in the region should use this gateway |
| Private NAT (`type=PRIVATE`): failing subnet has no Private NAT mappings to hybrid/NCC destinations | Failing subnet omitted from Private NAT `subnetworks[]`, rule mismatch, or unsupported protocol/path (Private NAT supports TCP/UDP only—`ping`/ICMP fails by design—drops traffic matching no rule, and does not support VPC Network Peering) | Rule out ICMP/`ping` tests and VPC Network Peering destinations first; then add `{subnet}:ALL` in `--nat-custom-subnet-ip-ranges` (which sets API `ALL_IP_RANGES`—do not pass `:ALL_IP_RANGES` to `gcloud`, which treats `ALL_IP_RANGES` as a literal secondary range name—and restate all existing `subnetworks[]` entries) or update the Private NAT rule |
| Long-lived idle TCP sessions reset (`ECONNRESET` / `RST`); `0` `dropped_sent_packets_count`, often rising `dropped_received_packets_count` (peer packets arriving after mapping expiry), low `port_usage`, `tcpEstablishedIdleTimeoutSec` below workload idle interval (default `1200s`) | Cloud NAT evicting idle TCP mapping before session resumes | Raise `--tcp-established-idle-timeout` (default `1200s`) and/or enable OS/application TCP keepalives shorter than the NAT timeout |
| Zero `nat_flows` entries for the destination IP, `0` NAT drops, and a custom static route (`compute routes list`), BGP dynamic route (`routers get-status` `result.bestRoutes`, such as `0.0.0.0/0` or `0.0.0.0/1`+`128.0.0.0/1`), Policy-Based Route (`network-connectivity policy-based-routes list`), or egress firewall (`networks get-effective-firewalls`) intercepts traffic | Higher-precedence route or egress firewall/policy rule blocks or redirects traffic before Cloud NAT | Remove or narrow the shadowing static/BGP/Policy-Based Route, or adjust the blocking egress firewall/policy rule |
| `nat_flows` (or `reporter="SRC"` VPC Flow Logs) shows `OK` translation with a literal `nat_ip` to the destination IP, `0` NAT drops, and VPC egress firewalls/routes are clean | External destination or upstream network blocking or not allowlisting the NAT egress IP (outside Google Cloud) | Share the literal active NAT IPs from `routers get-status` (`userAllocatedNatIps`, `autoAllocatedNatIps`, `ruleStatus[].activeNatIps`; note `nats describe` `natIps` holds URLs and `AUTO_ONLY` future IPs cannot be predicted—use `MANUAL_ONLY` for peer allowlists) |
| Calls to other external HTTPS endpoints log `OK` with the Cloud NAT IPv4 in `nat_flows`, while calls to global Google APIs (`*.googleapis.com`, not `*.rep.googleapis.com`) fail with HTTP `403` source-IP rejections | Public Cloud NAT never translates traffic to global Google APIs, and Private Google Access stays in effect on every subnet range the gateway covers (even with `--no-enable-private-ip-google-access`), so Google APIs never see the Cloud NAT IPv4 | Prefer IAM, OAuth 2.0, or service account authentication (or VPC Service Controls) over source-IP restrictions. To keep an IP-restricted API key, add the VPC's `/96` IPv6 prefix, [taken from the address in the error message](https://developers.google.com/maps/api-security-best-practices), to the key's allowlist with `gcloud services api-keys update projects/{project_id}/locations/global/keys/{key_id} --append --allowed-ips={prefix}` (without `--append`, the flag replaces every existing entry). Never use a prefix shorter than `/96`, which would authorize other VPCs, and expect the range to change without notice. If a fixed IPv4 source is required, send the Google API calls through an explicit forward proxy VM that has a static external IPv4 address. Assigning one to the VM itself also works, but moves the VM's other internet traffic off the Cloud NAT IPv4 and breaks any allowlist that expects it. Google Cloud does not support routing Google API traffic to an NVA or other custom next hop |

## 6. Reference Documentation

-   [Cloud NAT logs and metrics](https://docs.cloud.google.com/nat/docs/monitoring.md)
-   [Cloud NAT product interactions](https://docs.cloud.google.com/nat/docs/nat-product-interactions.md)
-   [Troubleshoot Cloud NAT](https://docs.cloud.google.com/nat/docs/troubleshooting.md)
-   [Cloud NAT ports and IP addresses](https://docs.cloud.google.com/nat/docs/ports-and-addresses.md)
-   [Tune Cloud NAT configuration](https://docs.cloud.google.com/nat/docs/tune-nat-configuration.md)
-   [Cloud NAT rules overview](https://docs.cloud.google.com/nat/docs/nat-rules-overview.md)
-   [Private NAT for Network Connectivity Center](https://docs.cloud.google.com/nat/docs/about-private-nat-for-ncc.md)
