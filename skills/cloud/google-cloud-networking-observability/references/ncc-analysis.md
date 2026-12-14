# Network Connectivity Center (NCC) Analysis Reference

Use Network Connectivity Center (`networkconnectivity.googleapis.com`, which is
disabled by default—if disabled, report that the project owns no hubs or spokes
and ask the user before enabling it) alongside VPC routing, Cloud Router BGP,
Policy-Based Routes, and Private Service Connect controls to diagnose missing
hub routes, inactive cross-project spoke proposals, spoke export/import
filtering, star-topology group isolation, asymmetric site-to-site data transfer,
non-transitive VPC Network Peering, Policy-Based Route overrides, regional
routing-VPC dynamic route limits, and blocked PSC connection propagation.
Validate resource names (`[a-z]([-a-z0-9]*[a-z0-9])?`), project IDs or numeric
project numbers (`[0-9]+`, as returned by `name.segment(1)`), spoke resource
URIs (`projects/{spoke_project}/locations/{location}/spokes/{spoke_name}`),
spoke `etag` tokens (opaque strings without whitespace, quotes, or control
characters), IPv4/IPv6 CIDR literals (including comma-separated CIDR lists and
range keywords such as `ALL_PRIVATE_IPV4_RANGES`, `ALL_IPV4_RANGES`, or
`ALL_IPV6_RANGES`), and RFC 3339 UTC timestamps before substituting placeholders
into shell commands or filters.

## Contents

- [1. Hub, Group, and Spoke Discovery (Step 1)](#1-hub-group-and-spoke-discovery-step-1) (lines 32-90)
- [2. Spoke Route Export, Import, and Topology Checks (Step 2)](#2-spoke-route-export-import-and-topology-checks-step-2) (lines 94-171)
- [3. Hybrid Spokes, Site-to-Site Transfer, and Dynamic Routing Mode (Step 3)](#3-hybrid-spokes-site-to-site-transfer-and-dynamic-routing-mode-step-3) (lines 175-246)
- [4. Policy-Based Routes, VPC Network Peering, and PSC Propagation (Step 4)](#4-policy-based-routes-vpc-network-peering-and-psc-propagation-step-4) (lines 250-307)
- [5. Hub Quota and Hybrid Data-Transfer Metrics (Cloud Monitoring REST)](#5-hub-quota-and-hybrid-data-transfer-metrics-cloud-monitoring-rest) (lines 311-380)
- [6. Common Root Causes and Remediations](#6-common-root-causes-and-remediations) (lines 384-398)
- [Reference Documentation](#reference-documentation) (lines 402-414)

---

## 1. Hub, Group, and Spoke Discovery (Step 1)

List all hubs in the project first to check topology mode (`MESH` vs. `STAR`),
Private Service Connect propagation (`exportPsc`), and attached routing VPC
count:

```bash
gcloud network-connectivity hubs list \
  --project={project_id} --limit=50 --quiet \
  --format="table(name.basename(),policyMode,presetTopology,exportPsc,routingVpcs.len())"
```

List every spoke associated with a hub—projecting both `PROJECT` and `LOCATION`
segments so cross-project spoke URIs
(`projects/{spoke_project_id}/locations/global/spokes/{spoke_name}`) and
regional hybrid spoke locations are immediately visible:

```bash
gcloud network-connectivity hubs list-spokes {hub_name} \
  --project={project_id} --limit=100 --quiet \
  --format="table(name.basename(),name.segment(1):label=PROJECT,name.segment(3):label=LOCATION,spokeType,state,group.basename(),reasons[].code.list())"
```

> **Pre-Filter `--limit` Warning**: `hubs list-spokes` applies `--limit` to the
> API pager **before** any client-side `--filter` runs. Never combine `--filter`
> with `--limit` on `hubs list-spokes`; if 100 spokes are returned, omit
> `--limit` or use `spokes describe` so spokes beyond 100 are not silently
> hidden.

> **Omitted Default-False Fields and Detailed View Rules**:
> - Boolean fields set to `false` (`exportPsc`, `siteToSiteDataTransfer`) are
>   omitted in YAML/JSON and render blank or `False` in `table(...)` /
>   `value(...)` output.
> - `hubs list-spokes` defaults to `--view=basic`, which omits
>   `linkedVpcNetwork`, `linkedProducerVpcNetwork`, `linkedVpnTunnels`,
>   `linkedInterconnectAttachments`, and `linkedRouterApplianceInstances`. Pass
>   `--view=detailed` **together with a single `--spoke-locations` value**
>   (`global` for VPC and Private Services Access producer VPC spokes, or
>   `{region}` for hybrid spokes), or run `spokes describe`:

```bash
# Detailed VPC spoke and Private Services Access (PSA) producer VPC spoke export filters (global location):
gcloud network-connectivity hubs list-spokes {hub_name} \
  --project={project_id} --view=detailed --spoke-locations=global --limit=100 --quiet \
  --format="table(name.basename(),spokeType,state,group.basename(),linkedVpcNetwork.includeExportRanges.list():label=INCL_EXPORT,linkedVpcNetwork.excludeExportRanges.list():label=EXCL_EXPORT,linkedProducerVpcNetwork.includeExportRanges.list():label=PROD_INCL,linkedProducerVpcNetwork.excludeExportRanges.list():label=PROD_EXCL)"

# Detailed hybrid spoke (VPN, Router Appliance [RA], Cloud Interconnect VLAN attachment [ICA]) settings in a region:
gcloud network-connectivity hubs list-spokes {hub_name} \
  --project={project_id} --view=detailed --spoke-locations={region} --limit=100 --quiet \
  --format="table(name.basename(),spokeType,state,linkedVpnTunnels.siteToSiteDataTransfer:label=VPN_S2S,linkedVpnTunnels.includeImportRanges.list():label=VPN_IMPORT,linkedRouterApplianceInstances.siteToSiteDataTransfer:label=RA_S2S,linkedRouterApplianceInstances.includeImportRanges.list():label=RA_IMPORT,linkedInterconnectAttachments.siteToSiteDataTransfer:label=ICA_S2S,linkedInterconnectAttachments.includeImportRanges.list():label=ICA_IMPORT)"
```

Inspect spoke groups and auto-accept project lists on a hub:

```bash
gcloud network-connectivity hubs groups list \
  --hub={hub_name} --project={project_id} --limit=20 --quiet \
  --format="table(name.basename(),state,routeTable.basename(),autoAccept.autoAcceptProjects.list())"
```

---

## 2. Spoke Route Export, Import, and Topology Checks (Step 2)

List route tables on the hub (`default` for `MESH`; `center` and `edge` for
`STAR`), then inspect active routes inside the relevant route table:

```bash
gcloud network-connectivity hubs route-tables list \
  --hub={hub_name} --project={project_id} --limit=20 --quiet \
  --format="table(name.basename(),state)"
```

> **Multi-Region Dynamic Route and `--limit` Filtering**: When a routing VPC
> uses `GLOBAL` dynamic routing mode, each `DYNAMIC_ROUTE` prefix appears once
> per Google Cloud region (`30+` entries per prefix) and can crowd out
> `VPC_PRIMARY_SUBNET` routes under small `--limit` caps. Always run an
> **uncapped CIDR filter** before concluding a specific subnet is absent from a
> hub route table with more than `100` routes:

```bash
# Subnet and PSC propagated routes overview (capped at 100):
gcloud network-connectivity hubs route-tables routes list \
  --hub={hub_name} --route_table={route_table_name} \
  --project={project_id} --filter="type!=DYNAMIC_ROUTE" --limit=100 --quiet \
  --format="table(ipCidrRange,type,state,location.basename(),spoke.basename(),nextHopVpcNetwork.uri.basename():label=NEXT_HOP_VPC)"

# Exact uncapped presence check for a target subnet CIDR:
gcloud network-connectivity hubs route-tables routes list \
  --hub={hub_name} --route_table={route_table_name} \
  --project={project_id} --filter="type!=DYNAMIC_ROUTE AND ipCidrRange={subnet_cidr}" --quiet \
  --format="table(ipCidrRange,type,state,location.basename(),spoke.basename(),nextHopVpcNetwork.uri.basename():label=NEXT_HOP_VPC)"

# Dynamic routes programmed in a specific region:
gcloud network-connectivity hubs route-tables routes list \
  --hub={hub_name} --route_table={route_table_name} \
  --effective-location={region} --project={project_id} \
  --filter="type=DYNAMIC_ROUTE" --limit=100 --quiet \
  --format="table(ipCidrRange,type,state,location.basename(),spoke.basename(),nextHopVpnTunnel.uri.basename():label=NEXT_HOP_VPN,nextHopRouterApplianceInstance.uri.basename():label=NEXT_HOP_RA,nextHopInterconnectAttachment.uri.basename():label=NEXT_HOP_ICA)"
```

### VPC Spoke Export Filter Semantics

Inspect an individual VPC spoke or producer VPC spoke (`--global`, in the
spoke's owning project) when a subnet is missing from the hub route table:

```bash
gcloud network-connectivity spokes describe {spoke_name} \
  --global --project={spoke_project_id} --quiet \
  --format="yaml(name,etag,hub,group,spokeType,state,reasons,linkedVpcNetwork,linkedProducerVpcNetwork)"
```

- **Default `includeExportRanges` (`ALL_PRIVATE_IPV4_RANGES`)**: When
  `includeExportRanges` is omitted, NCC exports all Google Cloud **private IPv4
  ranges**: RFC 1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), RFC 6598
  (`100.64.0.0/10`), RFC 6890 (`192.0.0.0/24`), RFC 5737 (`192.0.2.0/24`,
  `198.51.100.0/24`, `203.0.113.0/24`), RFC 7526 (`192.88.99.0/24`), RFC 2544
  (`198.18.0.0/15`), and RFC 5735/1112 (`240.0.0.0/4`). **Privately Used Public
  IPv4 (PUPI) subnets** (any other valid subnet CIDR outside those private
  ranges) are **silently omitted** unless
  `includeExportRanges` adds the specific CIDR
  (`--include-export-ranges=ALL_PRIVATE_IPV4_RANGES,{pupi_cidr}`, preferred for
  least privilege, up to 16 entries; `--include-export-ranges` replaces the
  entire `includeExportRanges` list rather than appending, so restate any
  existing custom PUPI CIDRs or `ALL_IPV6_RANGES` alongside the new range) or
  `ALL_IPV4_RANGES` (equivalent to `0.0.0.0/0`, which exports every current and
  future public-range subnet in the VPC to all hub spokes).
- **`excludeExportRanges`**: Explicitly suppresses matching CIDRs or CIDR
  supersets from being exported to the hub even when sibling subnets in the same
  VPC spoke export normally.
- **`STAR` Preset Topology**: Spokes in `groups/center` exchange routes with all
  spokes (`center` and `edge`), whereas spokes in `groups/edge` import routes
  **only from `center` spokes** (`edge` route table never contains routes from
  other `edge` spokes). Both a hub's `presetTopology` and a spoke's `group` are
  immutable after creation.
- **Cross-Project Spoke Proposals**: When a spoke is proposed from another
  project whose ID/number is not in the target group's `autoAcceptProjects`, the
  spoke remains `state: INACTIVE` with `reasons[].code: PENDING_REVIEW` until a
  principal holding `roles/networkconnectivity.hubAdmin`
  (`networkconnectivity.groups.acceptSpoke`) runs `hubs accept-spoke`.

---

## 3. Hybrid Spokes, Site-to-Site Transfer, and Dynamic Routing Mode (Step 3)

For HA VPN (`VPN_TUNNEL`), Cloud Interconnect VLAN attachment
(`INTERCONNECT_ATTACHMENT`), and Router Appliance (`ROUTER_APPLIANCE`) regional
spokes, inspect the spoke, the routing VPC's `routingMode`, and the Cloud Router
BGP state together:

```bash
# 1. Inspect regional hybrid spoke settings:
gcloud network-connectivity spokes describe {spoke_name} \
  --region={region} --project={project_id} --quiet \
  --format="yaml(name,hub,group,state,reasons,linkedVpnTunnels,linkedInterconnectAttachments,linkedRouterApplianceInstances)"

# 2. Compare routingMode (REGIONAL vs GLOBAL) across routing VPC and spoke VPCs:
gcloud compute networks list \
  --project={project_id} --limit=50 --quiet \
  --format="table(name,routingConfig.routingMode)"

# 3. Check Cloud Router BGP peer state and pre-policy advertised prefixes (compact destRange projection):
gcloud compute routers get-status {router_name} \
  --region={region} --project={project_id} --quiet \
  --format="yaml(result.bgpPeerStatus[].name,result.bgpPeerStatus[].status,result.bgpPeerStatus[].state,result.bgpPeerStatus[].advertisedRoutes[].destRange)"

# 4. Inspect post-policy outbound BGP routes sent to a peer (and inbound routes learned from the peer).
# NOTE: `list-bgp-routes` applies `--limit` to the API pager before client-side `--filter`. Never combine `--filter` with `--limit`;
# when checking a specific CIDR on sessions with >100 routes, pass server-side `--destination-range={target_cidr}` (and omit `--limit`):
gcloud compute routers list-bgp-routes {router_name} \
  --region={region} --peer={peer_name} --address-family=IPV4 \
  --route-direction=OUTBOUND --project={project_id} --limit=100 --quiet \
  --format="table(destination.prefix,origin,med,asPaths[].asns.list():label=AS_PATH)"

gcloud compute routers list-bgp-routes {router_name} \
  --region={region} --peer={peer_name} --address-family=IPV4 \
  --route-direction=INBOUND --project={project_id} --limit=100 --quiet \
  --format="table(destination.prefix,origin,med,asPaths[].asns.list():label=AS_PATH)"
```

### Critical Hybrid Exchange Rules

- **Empty Default `includeImportRanges` and BGP Subnet Advertisement
  (Cloud-to-On-Premises Gap)**: Without site-to-site data transfer, hybrid
  spokes default to an **empty** `includeImportRanges` list (with
  `siteToSiteDataTransfer: true`, the default imports only transit dynamic
  routes from other site-to-site spokes and **no** hub VPC subnet ranges). Even
  when a VPC spoke subnet is `ACTIVE` in the hub route table and the hybrid
  spoke **exports** on-premises dynamic routes to the hub, advertising hub VPC
  spoke subnets over BGP to the on-premises peer requires **both**:
  1. Setting `includeImportRanges` on the hybrid spoke (explicit target
     CIDRs—making sure to retain other sites' prefixes if
     `siteToSiteDataTransfer: true`, as explicit CIDRs replace the default
     transit import—or `ALL_IPV4_RANGES`), **and**
  2. Subnet range advertisement enabled on the Cloud Router BGP session
     (`DEFAULT` advertisement mode, or `CUSTOM` mode with `ALL_SUBNETS`
     included; sessions advertising only custom IP ranges will not advertise
     imported hub subnets unless added as custom ranges).
  Workloads inside the routing VPC itself still succeed under `DEFAULT` BGP mode
  because Cloud Router advertises local routing-VPC subnets directly.
- **Bidirectional `siteToSiteDataTransfer`**: Site-to-site route exchange and
  data transfer across two hybrid spokes requires `siteToSiteDataTransfer: true`
  on **both** hybrid spokes (and only in supported site-to-site regions; see
  `locations.md` below). If enabled on only one spoke, VPC spokes still
  reach both sites, while the Cloud Router suppresses cross-site BGP
  re-advertisement between the two hybrid spokes (`siteToSiteDataTransfer` is
  immutable after spoke creation).
- **Routing VPC `routingMode` Governs Cross-Region Dynamic Routes**: In dynamic
  route exchange with VPC spokes, the **routing VPC's** dynamic routing mode—not
  the workload VPC spoke's mode—determines where hybrid dynamic routes are
  programmed and which spoke subnets are advertised. If the routing VPC is
  `REGIONAL`, dynamic routes from a hybrid spoke in a given region are
  programmed only in that region (workloads in other regions inside a `GLOBAL`
  VPC spoke get no dynamic route, and spoke subnets in other regions are not
  advertised over BGP).

---

## 4. Policy-Based Routes, VPC Network Peering, and PSC Propagation (Step 4)

When hub and spoke states look healthy, check higher-precedence routing,
non-transitive VPC Network Peering, and Private Service Connect propagation
status:

```bash
# 1. Policy-Based Routes (evaluated BEFORE subnet, static, and NCC hub routes!):
gcloud network-connectivity policy-based-routes list \
  --project={project_id} --limit=50 --quiet \
  --format="table(name.basename(),priority,network.basename(),virtualMachine.tags.list():label=VM_TAGS,interconnectAttachment.region:label=ICA_REGION,filter.protocolVersion,filter.ipProtocol,filter.srcRange,filter.destRange,nextHopIlbIp,nextHopOtherRoutes,warnings[].code.list())"

# 2. Standard VPC Network Peering attached to any spoke VPC:
gcloud compute networks describe {vpc_name} \
  --flatten=peerings --project={project_id} --quiet \
  --format="table(peerings.name,peerings.network.basename():label=PEER_VPC,peerings.state,peerings.exportCustomRoutes,peerings.importCustomRoutes,peerings.exportSubnetRoutesWithPublicIp)"

# 3. Private Service Connect consumer endpoints and NCC propagation status:
gcloud compute forwarding-rules list \
  --project={project_id} --limit=50 --quiet \
  --format="table(name,region.basename(),network.basename(),IPAddress,target.basename(),pscConnectionStatus,allowPscGlobalAccess)"

gcloud network-connectivity hubs query-status {hub_name} \
  --project={project_id} --limit=100 --quiet
```

- **Policy-Based Route Shadowing**: Policy-Based Routes (`policy-based-routes`)
  execute **before** VPC subnet routes and NCC spoke routes (Google Cloud
  forbids standard VPC static routes from hiding NCC peering subnet ranges,
  whereas Policy-Based Routes can intercept them and redirect traffic to an
  unhealthy or non-forwarding internal passthrough Network Load Balancer
  [`nextHopIlbIp`] backed by network virtual appliances [NVAs]). Always check
  `VM_TAGS` and `ICA_REGION` so routes scoped to non-matching tags or
  interconnect attachments are ruled out, and check lower-numbered priority
  rules with `nextHopOtherRoutes: DEFAULT_ROUTING`.
- **Non-Transitive Standard VPC Network Peering (and `STAR` Edge Exception)**: A
  VPC spoke cannot export subnet or custom routes learned over standard VPC
  Network Peering to an NCC hub (even if `exportCustomRoutes` /
  `importCustomRoutes` are `True`). A VPC peered with an existing VPC spoke
  cannot be attached as a standard VPC spoke unless **both** spokes are in
  `groups/edge` of a `STAR` hub (where VPC Network Peering between two `edge`
  spokes is explicitly allowed because NCC does not connect `edge` spokes to
  each other); Private Services Access (PSA) service-producer peerings use
  `linked-producer-vpc-network`.
- **PSC Connection Propagation (`exportPsc` and `hubs query-status`)**:
  Cross-spoke access to a PSC consumer endpoint (`ACCEPTED` forwarding rule
  targeting a service attachment) works only with VPC spokes and requires
  `exportPsc: true` on the hub, plus `--allow-psc-global-access` on the
  consumer forwarding rule cross-region. Reaching propagated PSC endpoints
  from on-premises over hybrid spokes requires the hub to have a **single**
  routing VPC (`routingVpcs.len() == 1` in Step 1) that is itself attached as a
  VPC spoke (hubs with two or more routing VPCs cannot attach those routing
  VPCs as VPC spokes and cannot propagate PSC connections to on-premises). Use
  `hubs query-status` (`READY`, `PROPAGATING`, or `ERROR_*` codes) and verify
  the endpoint IP is not inside the hosting spoke's `excludeExportRanges`, does
  not use a PUPI address, and is not in `groups/edge` of a `STAR` hub (which
  propagates PSC endpoints only to `center` spokes; propagation is also
  asynchronous).

---

## 5. Hub Quota and Hybrid Data-Transfer Metrics (Cloud Monitoring REST)

Query GA quota usage/exceeded counters
(`networkconnectivity.googleapis.com/quota/*`) or hybrid data-transfer
throughput (`networking.googleapis.com/*`) via `list_timeseries` MCP or the
Cloud Monitoring v3 REST API. Set `{alignment_period}` (such as `60s` or `300s`)
and `{per_series_aligner}` to match the metric kind below, and omit `pageSize`
so Cloud Monitoring uses its `100,000`-point default per page (paginate with
`pageToken` if `nextPageToken` is returned):

- **Hub and RouteTable Quota Metrics (`GA` — `usage` and `limit` are `GAUGE`
  `INT64` aligned with `ALIGN_MAX`; `exceeded` is `DELTA` `INT64` aligned with
  `ALIGN_SUM`)**:
  - `networkconnectivity.googleapis.com/quota/active_vpc_spokes_per_hub/{usage,limit,exceeded}`
    (`networkconnectivity.googleapis.com/Hub`)
  - `networkconnectivity.googleapis.com/quota/routes_per_route_table/{usage,limit,exceeded}`
    (`networkconnectivity.googleapis.com/RouteTable`)
  - `networkconnectivity.googleapis.com/quota/dynamic_route_prefixes_per_hub_route_table_per_route_region/{usage,limit,exceeded}`
    (`networkconnectivity.googleapis.com/RouteTable`, label `route_region`)
  - `networkconnectivity.googleapis.com/quota/static_routes_per_hub/{usage,limit,exceeded}`
    (`networkconnectivity.googleapis.com/Hub`)
- **Hybrid Data-Transfer Metrics (`GA` — `DELTA` `INT64` in bytes, aligned with
  `ALIGN_SUM` or `ALIGN_RATE`, plus `crossSeriesReducer=REDUCE_SUM` across
  series)**:
  - `networking.googleapis.com/vpn_tunnel/{egress,ingress}_bytes_count`
    (`resource.type="vpn_tunnel"`)
  - `networking.googleapis.com/interconnect_attachment/{egress,ingress}_bytes_count`
    (`resource.type="interconnect_attachment"`)
  - `networking.googleapis.com/router_appliance/gateway/{egress,ingress}_bytes_count`
    (`resource.type="gce_instance"`)
  - Metric label `local_resource_type`: only `VPN`, `ICA`, and
    `ROUTER_APPLIANCE` report site-to-site data transfer (`GCE_VM` reports
    traffic to or from VM instances; `OTHER` covers other endpoints).

```bash
# Include the User-Agent suffix from references/attribution.md when executing directly.
(
  RESP=$(mktemp) || exit 1
  trap 'unset TOKEN; rm -f "$RESP"' EXIT
  fetch_ts() {
    : >"$RESP"
    printf 'header = "Authorization: Bearer %s"\n' "$1" | \
      curl -sS --max-time 30 -K - -o "$RESP" -w '%{http_code}' -G \
        --data-urlencode 'filter=metric.type="{metric_type}" AND resource.type="{resource_type}"' \
        --data-urlencode "interval.startTime={start_time}" \
        --data-urlencode "interval.endTime={end_time}" \
        --data-urlencode "aggregation.alignmentPeriod={alignment_period}" \
        --data-urlencode "aggregation.perSeriesAligner={per_series_aligner}" \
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

---

## 6. Common Root Causes and Remediations

| Observed Evidence | Root Cause | Recommended Fix (for the user to run after approval) |
| :--- | :--- | :--- |
| PUPI subnet (outside the private IPv4 ranges) absent from uncapped hub route table check; spoke `includeExportRanges` omits it | Default `ALL_PRIVATE_IPV4_RANGES` omits Privately Used Public IPv4 ranges | Prefer least privilege: `gcloud network-connectivity spokes linked-vpc-network update {spoke_name} --global --include-export-ranges=ALL_PRIVATE_IPV4_RANGES,{pupi_cidr} --project={spoke_project_id}` (use `linked-producer-vpc-network update` for PSA producer VPC spokes; the flag replaces the entire `includeExportRanges` list, so restate any existing custom PUPI CIDRs or `ALL_IPV6_RANGES`; `ALL_IPV4_RANGES` is equivalent to `0.0.0.0/0` and exports every current/future public-range subnet to all hub spokes; cross-project updates outside `autoAcceptProjects` require `gcloud network-connectivity hubs accept-spoke-update {hub_name} --spoke={spoke_uri} --spoke-etag={etag} --project={project_id}`) |
| Specific subnet absent from uncapped hub route table check; listed in `excludeExportRanges` | Spoke export filter excludes the subnet | Run `gcloud network-connectivity spokes linked-vpc-network update {spoke_name} --global --exclude-export-ranges={remaining_excluded_cidrs} --project={spoke_project_id}` (use `linked-producer-vpc-network update` for PSA producer VPC spokes; the flag replaces the entire list—restate all remaining exclusions, or pass `--exclude-export-ranges=""` to clear all exclusions; cross-project updates outside `autoAcceptProjects` enter `UPDATE_PENDING_REVIEW` until a hub admin runs `gcloud network-connectivity hubs accept-spoke-update {hub_name} --spoke={spoke_uri} --spoke-etag={etag} --project={project_id}`) |
| `presetTopology: STAR` and both source and destination spokes are in `groups/edge` | `STAR` topology isolates `edge` spokes from each other | Recreate the shared-service spoke in `--group=center`, route via a network virtual appliance (NVA) in `center`, allow direct VPC Network Peering between the two `edge` spokes, or create a new `MESH` hub and recreate the spokes (`presetTopology` and `group` are immutable; schedule downtime when recreating active spokes and pre-coordinate `hubs accept-spoke` or `autoAcceptProjects` for cross-project spokes so traffic does not stall in `PENDING_REVIEW`) |
| Cross-project spoke shows `state: INACTIVE` and `reasons[].code: PENDING_REVIEW` | Hub group lacks `autoAcceptProjects` for the spoke project and `roles/networkconnectivity.hubAdmin` has not accepted | Verify the proposing project ID and spoke CIDR ranges, then run `gcloud network-connectivity hubs accept-spoke {hub_name} --spoke={spoke_uri} --project={project_id}`. Separately, only if all future spokes from `{spoke_project_id}` in `{group_name}` should bypass manual review, run `gcloud network-connectivity hubs groups update {group_name} --hub={hub_name} --add-auto-accept-projects={spoke_project_id} --project={project_id}` |
| VPC spoke reaches both VPN / Router Appliance (RA) / Cloud Interconnect VLAN attachment (ICA) sites, but Site A cannot reach Site B; one spoke has `siteToSiteDataTransfer` false | Asymmetric `siteToSiteDataTransfer` disables cross-site BGP re-advertisement | Recreate the hybrid spoke that has `siteToSiteDataTransfer` disabled with `--site-to-site-data-transfer` (`siteToSiteDataTransfer` is immutable, and both spokes must be in supported site-to-site locations; schedule downtime or stage replacement tunnels first, and pre-coordinate `hubs accept-spoke` for cross-project spokes) |
| Hybrid spoke exports dynamic routes to the hub, but VPC spoke subnets are absent from Cloud Router outbound BGP advertisements (`includeImportRanges` omits spoke CIDRs or BGP session omits subnet advertisement) | Hybrid spoke does not import hub VPC spoke subnets by default (or Cloud Router custom BGP advertisement omits subnet ranges) | Run `gcloud network-connectivity spokes {spoke_subcommand} update {spoke_name} --region={region} --include-import-ranges={existing_and_target_spoke_cidrs} --project={project_id}` (where `{spoke_subcommand}` is `linked-vpn-tunnels`, `linked-router-appliances`, or `linked-interconnect-attachments`; **overwrite warning**: `--include-import-ranges` replaces the entire existing list, so restate **every** currently imported VPC spoke CIDR plus transit prefixes if `siteToSiteDataTransfer: true`, or pass `ALL_IPV4_RANGES`; cross-project hybrid spoke filter updates outside `autoAcceptProjects` require `hubs accept-spoke-update`), **and** verify the Cloud Router BGP session advertises subnet ranges |
| Hybrid dynamic routes appear only in the hybrid spoke's region (`routes list --effective-location={other_region}` omits them) while the routing VPC has `routingMode: REGIONAL` | Routing VPC's `REGIONAL` dynamic routing mode restricts dynamic routes to the hybrid spoke's region | List all Cloud Routers in `{routing_vpc_name}` first to assess blast radius (switching to `global` advertises and programs dynamic routes across every region and can interrupt traffic), then run `gcloud compute networks update {routing_vpc_name} --bgp-routing-mode=global --project={project_id}` |
| Subnets in a third VPC peered to an NCC VPC spoke are missing from hub route tables (even with `exportCustomRoutes: true`) | Standard VPC Network Peering is non-transitive with NCC VPC spokes | Attach the third VPC directly to the NCC hub as a VPC spoke (keep peering only if both spokes are in `STAR` `groups/edge`, or use `linked-producer-vpc-network` for Private Services Access [PSA] producer networks). **Outage warning**: deleting an active VPC Network Peering drops live VPC-to-VPC traffic until the spoke is active and breaks GKE/PSA service peerings, custom static routes, and non-NCC hybrid attachments relying on that peering—verify no dependencies remain, schedule a maintenance window (or stage temporary HA VPN transit tunnels), and pre-coordinate cross-project `hubs accept-spoke` |
| Hub route is `ACTIVE`, yet `policy-based-routes list` matches the workload VM tags/scope and `destRange` | Policy-Based Route overrides NCC subnet routing (for example, redirecting traffic to an unhealthy or misconfigured next-hop ILB `nextHopIlbIp`) | Repair forwarding on the next-hop ILB/NVA if inspection is intended; otherwise stage a narrower replacement PBR before running `gcloud network-connectivity policy-based-routes delete {pbr_name} --project={project_id}`, or create a higher-priority `--next-hop-other-routes=DEFAULT_ROUTING` skip rule **explicitly scoped** with `--source-range`, `--destination-range`, and `--tags` or `--interconnect-attachment-region` (omitting them defaults to `0.0.0.0/0` VPC-wide and bypasses inspection) |
| PSC endpoint is `ACCEPTED` in its consumer VPC spoke, but remote hub spokes or on-premises hybrid peers cannot reach it | `exportPsc` false, `--allow-psc-global-access` missing cross-region, multi-routing-VPC or unattached routing VPC for hybrid access, `excludeExportRanges` / PUPI / `STAR` `edge` group blocker, or `hubs query-status` error | Check `hubs query-status {hub_name}`; enable hub propagation with `gcloud network-connectivity hubs update {hub_name} --export-psc --project={project_id}`, enable cross-region access on the consumer forwarding rule with `gcloud compute forwarding-rules update {forwarding_rule_name} --region={region} --allow-psc-global-access --project={consumer_project_id}`, ensure the endpoint IP is private and unexcluded, place shared PSC endpoints in `groups/center` on `STAR` hubs, and for hybrid spokes ensure a single routing VPC is also attached as a VPC spoke |
| Spoke attachment fails with overlapping CIDR conflict, or `dynamic_route_prefixes_per_hub_route_table_per_route_region/exceeded` is non-zero | Overlapping subnet CIDRs across hub spokes or hub route-table quota exhaustion | Exclude conflicting CIDRs via `--exclude-export-ranges` or re-address overlapping subnets; for route-table quota exhaustion, aggregate/filter hybrid BGP prefixes or scope `--include-import-ranges` / `--include-export-ranges` (all spoke filter flags replace the entire existing list—describe the spoke first and restate every entry to preserve, and accept cross-project updates via `hubs accept-spoke-update`) |

---

## Reference Documentation

- [VPC spokes overview](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/vpc-spokes-overview.md)
- [Spoke export filters](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/spoke-filters-overview.md)
- [Preset connectivity topologies (Mesh and Star)](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/connectivity-topologies.md)
- [Dynamic route exchange with VPC spokes](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/dynamic-route-exchange-with-vpc-spokes.md)
- [Propagated Private Service Connect connections](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/psc-propagated-connection-overview.md)
- [Router appliance overview](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/ra-overview.md)
- [Supported NCC locations](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/locations.md)
- [Review proposed VPC spokes](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/how-to/vpc-review-proposed-spokes.md)
- [Policy-based routes overview](https://docs.cloud.google.com/vpc/docs/policy-based-routes.md)
- [Viewing NCC logs and metrics](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/how-to/viewing-logs-metrics.md)
- [Troubleshoot Network Connectivity Center](https://docs.cloud.google.com/network-connectivity/docs/network-connectivity-center/support/troubleshooting.md)
