# VPC Firewall Rules and Logging Analysis Reference

Use Compute Engine VPC firewall and policy inspection and Firewall Rules Logging
(`compute.googleapis.com/firewall`) to evaluate ingress and egress rule
precedence, attribute blocked or allowed connections to specific rules, detect
shadowed rules or non-matching tags, and verify cross-peering selector limits.
Validate VPC and VM names (`[a-z]([-a-z0-9]*[a-z0-9])?`), literal IPv4/IPv6
addresses, integer ports (`1`–`65535`), and RFC 3339 UTC timestamps before
substituting placeholders into shell commands or Logging filters.

## Contents

- [1. Control-Plane Rule Evaluation Order (Step 1)](#1-control-plane-rule-evaluation-order-step-1) (lines 22-117)
- [2. Aggregate Rule Activity and Denied Traffic in BigQuery (Step 2)](#2-aggregate-rule-activity-and-denied-traffic-in-bigquery-step-2) (lines 121-183)
- [3. Exploratory Log Lookup in Cloud Logging (Step 3)](#3-exploratory-log-lookup-in-cloud-logging-step-3) (lines 187-215)
- [4. Instance Firewall Drop Metric (Cloud Monitoring REST)](#4-instance-firewall-drop-metric-cloud-monitoring-rest) (lines 219-270)
- [5. Common Root Causes and Remediations](#5-common-root-causes-and-remediations) (lines 274-283)
- [Reference Documentation](#reference-documentation) (lines 287-296)

---

## 1. Control-Plane Rule Evaluation Order (Step 1)

List all firewall rules on the target VPC network sorted by numeric priority
(`0` highest precedence through `65535` lowest) and inspect both `INGRESS` and
`EGRESS` directions. With **Shared VPC**, pass the **host project** as
`{project_id}` for `firewall-rules list`, `networks describe`,
`networks get-effective-firewalls`, and the Step 2/3 firewall log queries (the
network, its firewall rules and policies, and their logs live in the host
project, while `jsonPayload.instance.project_id` in each log record is the
service project; across cross-project peered VPCs, destination `INGRESS` records
live in the destination network's project):

```bash
gcloud compute firewall-rules list \
  --project={project_id} --filter="network~/{vpc_name}$" \
  --sort-by=priority --quiet \
  --format="table(name,direction,priority,disabled,allowed[].map().firewall_rule().list():label=ALLOW,denied[].map().firewall_rule().list():label=DENY,sourceRanges.list():label=SRC_RANGES,destinationRanges.list():label=DST_RANGES,sourceTags.list():label=SRC_TAGS,sourceServiceAccounts.list():label=SRC_SA,targetTags.list():label=TGT_TAGS,targetServiceAccounts.list():label=TGT_SA,logConfig.enable:label=LOG)"
```

*(In very large VPCs, narrow by direction with `AND direction=INGRESS` or
`AND direction=EGRESS` rather than capping with `--limit=100`, which silently
hides higher-priority-number rules such as default priority `1000`.)*

Inspect both the source and destination VM instances (in each VM's owning
project) to compare their attached `tags.items`, `serviceAccounts[].email`, and
subnet IP addresses against the firewall rule selectors:

```bash
gcloud compute instances describe {vm_name} \
  --zone={zone} --project={vm_project_id} --quiet \
  --format="yaml(name,status,tags.items,serviceAccounts,networkInterfaces)"
```

### Evaluation Precedence and Selector Rules

1. **Both Directions Must Allow Traffic**: An outbound connection from VM A to
   VM B must be permitted by **egress** rules evaluated on VM A's network
   interface **and** by **ingress** rules evaluated on VM B's network interface.
   Always check `direction=EGRESS` rules on the client VPC even when destination
   `INGRESS` rules allow the port.
2. **Numeric Priority and Action Tie-Breaking**: Lower integers win
   (`priority=900` evaluates before `priority=1000`). At an identical priority
   integer, `DENY` actions take precedence over `ALLOW` actions. Disabled rules
   (`disabled=True`) are ignored.
3. **Implied VPC Rules (`65535`) and Protocol Scope**: Every VPC network ends
   with an implied `INGRESS` `DENY` all rule (`0.0.0.0/0`, priority `65535`) and
   an implied `EGRESS` `ALLOW` all rule (`0.0.0.0/0`, priority `65535`, unless
   overridden by an explicit `EGRESS` `DENY`). Implied rules **never** emit
   Firewall Rules Logging entries; such traffic is logged only when an explicit
   rule with logging enabled matches it first, under that rule's
   `rule_details.reference`. Firewall Rules Logging records **only TCP and UDP
   connections**, so ICMP tests such as `ping` never produce `ALLOWED` or
   `DENIED` entries.
4. **Target Tags and Service Accounts**: A rule with `targetTags` (or
   `targetServiceAccounts`) applies **only** to VMs carrying a matching tag (or
   primary service account). An `ALLOW` rule whose `targetTags` do not match the
   target VM never permits traffic, and a `DENY` rule whose `targetTags` do not
   match the target VM cannot block it.
5. **Cross-VPC Peering Tag and Service Account Boundary**: Network tags
   (`sourceTags`) and service accounts (`sourceServiceAccounts`) on VPC firewall
   rules are **local to a single VPC network** and do **not** propagate across
   VPC Network Peering, Network Connectivity Center spokes, or VPN tunnels.
   Across peered VPCs, VPC firewall rules match peered clients by CIDR
   (`sourceRanges`, preferring narrow client `/32` IPs or a dedicated client
   subnet), whereas IAM-governed **secure tags** in a network firewall policy
   can identify sources across VPC Network Peering and Network Connectivity
   Center VPC spokes.
6. **Hierarchical and Network Firewall Policies**: Hierarchical firewall
   policies are **always** evaluated before VPC firewall rules. Global and
   regional network firewall policies are evaluated after VPC firewall rules by
   default (`networkFirewallPolicyEnforcementOrder: AFTER_CLASSIC_FIREWALL`) or
   before them (`BEFORE_CLASSIC_FIREWALL`). Check the order and inspect
   effective rules across hierarchical policies, global network firewall
   policies, and VPC firewall rules (`networks get-effective-firewalls` omits
   **regional** network firewall policies—use the regional or per-NIC command
   below when checking a region or VM—and both `get-effective-firewalls`
   commands print `firewallPolicys` before classic `firewalls` regardless of
   `networkFirewallPolicyEnforcementOrder`):

```bash
gcloud compute networks describe {vpc_name} \
  --project={project_id} --quiet \
  --format="yaml(name,networkFirewallPolicyEnforcementOrder)"

gcloud compute networks get-effective-firewalls {vpc_name} \
  --project={project_id} --quiet

# Include regional network firewall policies for a region, or effective rules on a VM NIC:
gcloud compute network-firewall-policies get-effective-firewalls \
  --region={region} --network={vpc_name} \
  --project={project_id} --quiet

gcloud compute instances network-interfaces get-effective-firewalls {vm_name} \
  --zone={zone} --network-interface=nic0 \
  --project={project_id} --quiet
```

---

## 2. Aggregate Rule Activity and Denied Traffic in BigQuery (Step 2)

### Key Payload Fields (`compute.googleapis.com/firewall`)

- **Monitored Resource**: `resource.type="gce_subnetwork"` (used for classic VPC
  firewall rules, global and regional network firewall policies, and
  hierarchical organization/folder firewall policies).
- **JSON Payload Fields** (`jsonPayload` in Cloud Logging / `json_payload` in
  BigQuery `_AllLogs`):
  - `disposition`: `"ALLOWED"`, `"DENIED"`, or `"INTERCEPTED"` (base field;
    always populated even when classic `EXCLUDE_ALL_METADATA` is enabled).
  - `rule_details.reference`: Rule identifier (base field):
    `network:{vpc_name}/firewall:{rule_name}` for classic VPC rules,
    `network:{vpc_name}/firewallPolicy:{policy_name}` for global network
    firewall policies,
    `network:{vpc_name}/region:{region}/firewallPolicy:{policy_name}` for
    regional network firewall policies, or
    `{folder_tier_index}/firewallPolicy:{numeric_id}` for hierarchical policies.
  - `rule_details.action`: `"ALLOW"`, `"DENY"`, or
    `"APPLY_SECURITY_PROFILE_GROUP"` (may be omitted when metadata is excluded).
  - `rule_details.direction`: `"INGRESS"` or `"EGRESS"` (may be omitted when
    metadata is excluded).
  - `rule_details.priority`: Rule priority integer (may be omitted when metadata
    is excluded).
  - `connection`: `src_ip`, `src_port`, `dest_ip`, `dest_port`, `protocol` (base
    field).
  - `instance`: `vm_name`, `project_id`, `region`, `zone` (optional metadata).

Prefer BigQuery (`execute_sql_readonly` or `bq query` after `--dry_run`) for
hit counts, top active rules, and firewall deny attribution:

```bash
bq query --use_legacy_sql=false --maximum_bytes_billed=10737418240 --format=json --project_id={project_id} '
SELECT
  JSON_VALUE(json_payload.rule_details.reference) AS rule_reference,
  JSON_VALUE(json_payload.disposition) AS disposition,
  JSON_VALUE(json_payload.rule_details.direction) AS direction,
  JSON_VALUE(json_payload.rule_details.action) AS action,
  JSON_VALUE(json_payload.rule_details.priority) AS priority,
  COUNT(*) AS hit_count,
  COUNTIF(
    JSON_VALUE(json_payload.disposition) = "DENIED"
  ) AS deny_count,
  ARRAY_AGG(
    DISTINCT IF(
      JSON_VALUE(json_payload.disposition) = "DENIED",
      JSON_VALUE(json_payload.connection.src_ip),
      NULL
    ) IGNORE NULLS LIMIT 10
  ) AS blocked_src_ips
FROM `{project_id}.{dataset_id}._AllLogs`
WHERE
  log_name LIKE "%/logs/compute.googleapis.com%2Ffirewall"
  AND timestamp >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)
GROUP BY 1, 2, 3, 4, 5
ORDER BY hit_count DESC
LIMIT 20
'
```

*(Add `AND JSON_VALUE(json_payload.disposition) = "DENIED"` to `WHERE` when
querying exclusively for blocking rules, so rules with `EXCLUDE_ALL_METADATA`
are still matched.)*

---

## 3. Exploratory Log Lookup in Cloud Logging (Step 3)

Use Cloud Logging for recent connection samples or when BigQuery log sinks are
not linked. Query `DENIED`, `ALLOWED`, and (when policies apply) `INTERCEPTED`
dispositions on the target IP and port; filter on
`jsonPayload.disposition="DENIED"` rather than `rule_details.action` so rules
with `EXCLUDE_ALL_METADATA` are still matched reliably. Each record covers **one
rule direction on the VM that reported it** (`jsonPayload.instance.vm_name`):
**only an `ALLOWED` record with `rule_details.direction="INGRESS"` reported by
the destination VM** proves the VPC firewall permitted destination ingress and
hands off investigation to the **VPC Routing, VPC Network Peering, Shared VPC,
and Guest OS** row in `SKILL.md` Section 2. An `ALLOWED` record with
`direction="EGRESS"` reported by the client VM proves only client egress;
destination ingress can still be dropped by a deny rule or by the unlogged
implied ingress deny:

```bash
# Denied packets (ingress or egress) on the target port (pin dest_port so 5s repeat denies on other ports do not crowd out the flow):
gcloud logging read \
  'logName="projects/{project_id}/logs/compute.googleapis.com%2Ffirewall" AND jsonPayload.disposition="DENIED" AND (jsonPayload.connection.dest_ip="{target_ip}" OR jsonPayload.connection.src_ip="{source_ip}") AND jsonPayload.connection.dest_port={dest_port} AND timestamp>="{start_time}"' \
  --project={project_id} --limit=20 --quiet \
  --format="table(timestamp,jsonPayload.disposition,jsonPayload.rule_details.direction,jsonPayload.rule_details.priority,jsonPayload.rule_details.reference,jsonPayload.instance.vm_name,jsonPayload.connection.src_ip,jsonPayload.connection.dest_ip,jsonPayload.connection.dest_port,jsonPayload.connection.protocol)"

# Allowed or intercepted packets (verify rule_details.direction="INGRESS" on the destination VM!):
gcloud logging read \
  'logName="projects/{project_id}/logs/compute.googleapis.com%2Ffirewall" AND (jsonPayload.disposition="ALLOWED" OR jsonPayload.disposition="INTERCEPTED") AND jsonPayload.connection.dest_ip="{target_ip}" AND jsonPayload.connection.dest_port={dest_port} AND timestamp>="{start_time}"' \
  --project={project_id} --limit=10 --quiet \
  --format="table(timestamp,jsonPayload.disposition,jsonPayload.rule_details.direction,jsonPayload.rule_details.reference,jsonPayload.instance.vm_name,jsonPayload.connection.src_ip,jsonPayload.connection.dest_ip,jsonPayload.connection.dest_port)"
```

---

## 4. Instance Firewall Drop Metric (Cloud Monitoring REST)

When Firewall Rules Logging is disabled on explicit `INGRESS` rules or traffic
hits the unlogged implied ingress deny rule, query
`compute.googleapis.com/firewall/dropped_packets_count` (`GA`, `DELTA`, `INT64`
on `gce_instance`, sampled every 60 seconds with up to 240 seconds visibility
delay, in the VM's owning project) scoped to `metric.labels.instance_name`
(this metric counts **incoming/ingress** firewall drops only and does **not**
record drops from unlogged explicit `EGRESS` `DENY` rules—use Step 1 rule
inspection or Connectivity Tests for unlogged egress denies):

```bash
# Include the User-Agent suffix from references/attribution.md when executing directly.
(
  RESP=$(mktemp) || exit 1
  trap 'unset TOKEN; rm -f "$RESP"' EXIT
  fetch_ts() {
    : >"$RESP"
    printf 'header = "Authorization: Bearer %s"\n' "$1" | \
      curl -sS --max-time 30 -K - -o "$RESP" -w '%{http_code}' -G \
        --data-urlencode 'filter=metric.type="compute.googleapis.com/firewall/dropped_packets_count" AND resource.type="gce_instance" AND metric.labels.instance_name="{vm_name}"' \
        --data-urlencode "interval.startTime={start_time}" \
        --data-urlencode "interval.endTime={end_time}" \
        --data-urlencode "aggregation.alignmentPeriod=60s" \
        --data-urlencode "aggregation.perSeriesAligner=ALIGN_RATE" \
        --data-urlencode "aggregation.crossSeriesReducer=REDUCE_SUM" \
        --data-urlencode "aggregation.groupByFields=metric.labels.instance_name" \
        -- "https://monitoring.googleapis.com/v3/projects/{vm_project_id}/timeSeries"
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

---

## 5. Common Root Causes and Remediations

| Observed Signature | Root Cause | Recommended Fix (for the user to run after approval) |
| :--- | :--- | :--- |
| No `DENIED` log entry (for TCP/UDP); `ALLOW` rule exists for port, but `targetTags` differs from VM's `tags.items` | Implied ingress deny (`65535`) due to target tag mismatch | Add the matching network tag to the VM (`gcloud compute instances add-tags`, which is additive) or update `--target-tags` on the firewall rule (**warning**: `gcloud compute firewall-rules update` replaces the entire `targetTags` list—describe the rule first and pass all existing tags plus the new tag so existing VMs are not cut off) |
| Destination VM has valid `INGRESS` `ALLOW`, but `DENIED` log shows `direction="EGRESS"` on client VM | Explicit `EGRESS` deny rule on the source VPC blocking outbound port | Delete or narrow the blocking `EGRESS` deny rule, or add a higher-priority (lower integer) `EGRESS` `ALLOW` rule |
| `ALLOW` rule has `0` hits on the blocked port while `DENIED` log cites a higher-precedence VPC or policy rule | Higher-priority (lower integer) `DENY` rule or firewall policy rule shadows the `ALLOW` rule | Raise the `ALLOW` rule priority (`--priority={higher_priority}` below the blocking rule) or narrow `--source-ranges` / `--rules` on the `DENY` rule (**warning**: `gcloud compute firewall-rules update` replaces the full `sourceRanges` and `rules` lists—describe the rule first and restate every remaining CIDR and protocol/port to keep blocked) |
| Same-VPC client with tag `X` succeeds, peered-VPC client with tag `X` times out across `ACTIVE` peering | `sourceTags` do not propagate across VPC Network Peering | Create a dedicated ingress rule with narrow `--source-ranges` (the peered client VMs' `/32` internal IPs or a dedicated client subnet—a subnet-wide CIDR admits all workloads in that subnet, and combining `--source-tags` with `--source-ranges` on one VPC rule allows their union), or use IAM-governed secure tags in a network firewall policy |
| Firewall Rules Logging shows `disposition="ALLOWED"` with `rule_details.direction="INGRESS"` reported by the server VM on the failing port | Traffic passed the VPC firewall; drop or rejection is in routing, guest OS (`nftables`/`iptables`), conntrack/listen backlog, or app HTTP layer | Do not modify VPC firewall rules; load the **VPC Routing, VPC Network Peering, Shared VPC, and Guest OS** guide in `SKILL.md` Section 2 to bisect VPC Flow Logs and guest-level causes |
| Only an `EGRESS` `ALLOWED` record reported by the client VM exists; no `INGRESS` record from the server VM | Client egress is permitted; destination ingress is undetermined (unlogged allow, unlogged deny, or implied ingress deny) | Re-evaluate the destination VPC effective `INGRESS` rules and target tags (Step 1) before concluding the VPC firewall permitted the flow |

---

## Reference Documentation

- [VPC firewall rules overview](https://docs.cloud.google.com/firewall/docs/firewalls.md)
- [Using VPC firewall rules](https://docs.cloud.google.com/firewall/docs/using-firewalls.md)
- [Add network tags](https://docs.cloud.google.com/vpc/docs/add-remove-network-tags.md)
- [Secure tags for firewalls (comparison with network tags)](https://docs.cloud.google.com/firewall/docs/tags-firewalls-overview.md)
- [VPC Firewall Rules Logging overview](https://docs.cloud.google.com/firewall/docs/vpc-firewall-rules-logging-overview.md)
- [VPC Firewall Rules Logging format](https://docs.cloud.google.com/firewall/docs/vpc-log-format.md)
- [Firewall policy rules logging format](https://docs.cloud.google.com/firewall/docs/firewall-policy-log-format.md)
- [Use VPC Firewall Rules Logging](https://docs.cloud.google.com/firewall/docs/manage-vpc-firewall-rules-logging.md)
