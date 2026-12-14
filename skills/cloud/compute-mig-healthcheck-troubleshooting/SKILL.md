---
name: compute-mig-healthcheck-troubleshooting
description: >-
  Diagnoses and resolves Google Compute Engine Managed Instance Group (MIG)
  health check failures, autohealing recreate loops, probe timeouts, slow-boot
  initial delay terminations, and unhealthy instance states (UNHEALTHY,
  TIMEOUT, UNKNOWN). Use ONLY when Compute Engine MIG VMs are repeatedly
  recreated by autohealing, report failing detailedHealthState values, fail
  HTTP/HTTPS/HTTP2/TCP/SSL/gRPC health checks shared with or separate from Load
  Balancer Backend Services, or drop Google health check probe CIDR ranges at
  VPC firewall rules. DO NOT read or use for Google Kubernetes Engine (GKE) Pod
  liveness/readiness/startup probes, MIG autoscaler replica, quota, or zonal
  capacity limits without health check failures (use
  compute-mig-autoscaling-troubleshooting or
  compute-resource-availability-troubleshooting), or standalone single-VM host
  maintenance reboots (use compute-host-events-troubleshooting).
metadata:
  version: "1.0.1"
  publisher: google
  category: Compute
---

# Compute Engine Managed Instance Group (MIG) Health Check Troubleshooting

This skill diagnoses and resolves health check failures (`UNHEALTHY`, `TIMEOUT`,
`UNKNOWN`) and destructive autohealing recreate loops in Google Compute Engine
**Managed Instance Groups (MIGs)**. It enforces a safety-first workflow that
pauses autohealing without breaking autoscaled MIGs, separates MIG health-state
event logs from per-probe transition logs, verifies Load-Balancer-specific
Google probe source CIDRs and firewall target bindings, protects shared Load
Balancer health checks from blast-radius threshold changes, and tunes startup
initialization delays.

> **MCP Tools:** `get_instance_group_manager_basic_info`,
> `list_instance_group_managers`, `list_managed_instances`,
> `list_instance_templates`, `get_instance_template_basic_info`,
> `get_instance_template_properties`, `get_instance_basic_info`,
> `list_instances`

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

---

## Prerequisites & Environment Setup

Any host, project, IAM, logging, firewall, health check, or MIG modifications
(installing `gcloud`, configuring MCP, enabling APIs or Log Analytics, creating
or updating firewall rules or health checks, pausing or restoring autohealing,
or deleting resources) must be explicitly approved by the user before execution.

1. **Google Cloud SDK**: Verify `gcloud` is installed (`gcloud --version`). If
   missing or outdated, seek user approval before installing via
   [Install the gcloud CLI](https://docs.cloud.google.com/sdk/docs/install-sdk.md).
2. **Compute Engine MCP Server & Capability Boundary**:
   - The Compute Engine MCP server
     ([Use the Compute Engine MCP server](https://docs.cloud.google.com/compute/docs/use-compute-engine-mcp.md))
     exposes read-only **zonal** MIG, instance, and template discovery tools
     (`get_instance_group_manager_basic_info`, `list_instance_group_managers`,
     `list_managed_instances`, `list_instance_templates`,
     `get_instance_template_basic_info`, `get_instance_template_properties`,
     `get_instance_basic_info`, `list_instances`) and requires
     `roles/mcp.toolUser`.
   - **When to Use MCP**: Use `list_managed_instances` on a **zonal** MIG to
     inspect `.compute.v1.ManagedInstance` fields (`instanceStatus`,
     `currentAction`, and `instanceHealth[].detailedHealthState`), and use
     `get_instance_template_properties` to inspect the template's network `tags`
     and `service_accounts` before verifying VPC firewall rules.
   - **Critical Routing Rule**: `get_instance_group_manager_basic_info` requires
     a single `zone` (no regional MIG RPCs exist in Compute Engine MCP) and
     returns `InstanceGroupManagerBasicInfo` (`name`, `id`, `instance_template`,
     `target_size`, `status`), which **omits `autoHealingPolicies`,
     `instanceLifecyclePolicy` (`defaultActionOnFailure`,
     `onFailedHealthCheck`), and `updatePolicy`**. Compute Engine MCP also has
     **no health check tools**, **no VPC firewall tools**, **no serial port
     output tools**, **no Cloud Logging tools**, and **no MIG mutation tools**.
     Always route regional MIG inspection, `autoHealingPolicies` /
     `instanceLifecyclePolicy` checks, health check read/create/update, firewall
     inspection/creation, serial port console reads, Cloud Logging / Log
     Analytics queries, and MIG updates to `gcloud` (or Compute Engine /
     Logging REST APIs).
3. **Authentication**: Local CLI (`gcloud auth login`), Application Default
   Credentials (`gcloud auth application-default login`), or Service Accounts
   (`GOOGLE_APPLICATION_CREDENTIALS`).
4. **Project, Region, Billing & API Enablement**:
   ```sh
   gcloud config set project {project_id}
   gcloud config set compute/region {region}
   gcloud config set compute/zone {zone}
   gcloud services enable compute.googleapis.com logging.googleapis.com monitoring.googleapis.com
   ```
   *Note: An active billing account attachment is required. Default to
   `us-central1` if unspecified, and consult
   [Google Cloud locations](https://cloud.google.com/about/locations) to verify
   regional and zonal availability.*
5. **Required IAM Roles**:
   - **Read-Only**: `roles/compute.viewer`, `roles/logging.viewer` (plus
     `roles/logging.viewAccessor` for Log Analytics, and
     `roles/bigquery.jobUser` + `roles/bigquery.dataViewer` for linked BigQuery
     datasets), and `roles/monitoring.viewer`.
   - **Remediation (Least Privilege by Resource)**:
     - `roles/compute.instanceAdmin.v1`: Pause/restore MIG autohealing and
       repairs, tune `--initial-delay`, and update MIG autohealing policies
       (`compute.instanceGroupManagers.update`). Attaching a health check to a
       MIG also requires `compute.healthChecks.use` (or
       `compute.regionHealthChecks.use` for regional health checks), which is
       **not** in `roles/compute.instanceAdmin.v1`—grant
       `roles/compute.networkAdmin` or `roles/compute.loadBalancerAdmin`
       alongside it.
     - `roles/compute.networkAdmin` (or `roles/compute.loadBalancerAdmin`):
       Create or update Compute Engine health checks and `--enable-logging`
       (`compute.healthChecks.create`/`update`,
       `compute.regionHealthChecks.create`/`update`).
     - `roles/compute.securityAdmin`: Create or update VPC firewall rules for
       probe CIDRs (`compute.firewalls.create`/`update`,
       `compute.networks.updatePolicy`). **Important**:
       `roles/compute.networkAdmin` grants only read access to firewall rules
       and **cannot** create or modify VPC firewall rules.
     - `roles/mcp.toolUser`: Invoke Compute Engine MCP tools.

---

## Step 0: Safety First — Pause Destructive Autohealing Loops

When an autohealing health check fails continuously, Compute Engine repeatedly
deletes and recreates member VMs (`compute.instances.repair.recreateInstance`),
destroying guest OS logs and triggering cascading capacity loss. Inspect and
record the MIG's pre-incident repair (`instanceLifecyclePolicy`), autohealing,
update (`updatePolicy.type`), and autoscaling policies first, then **ask user
approval** to pause autohealing safely (see
[Turn off VM repairs in a MIG](https://docs.cloud.google.com/compute/docs/instance-groups/turn-off-vm-repairs-in-mig.md)):

```sh
# Zonal MIG (replace --zone={zone} with --region={region} for Regional MIGs):
gcloud compute instance-groups managed describe {mig_name} --project={project_id} --zone={zone} \
    --format="yaml(name, targetSize, status.isStable, autoHealingPolicies, instanceLifecyclePolicy, updatePolicy.type, autoscaler.name)"
gcloud compute instance-groups managed describe {mig_name} --project={project_id} --region={region} \
    --format="yaml(name, targetSize, status.isStable, autoHealingPolicies, instanceLifecyclePolicy, updatePolicy.type, autoscaler.name)"
```

### Choose the Right Pause Flag (Autoscaler & Rolling-Update Gotchas)

1. **Recommended Safe Autohealing Pause
   (`--action-on-vm-failed-health-check=do-nothing`)**:
   Sets `instanceLifecyclePolicy.onFailedHealthCheck: DO_NOTHING`. **Works on
   ALL MIGs—including MIGs with an active Autoscaler or suspended/stopped
   VMs**—while keeping the health check attached so live `detailedHealthState`
   reporting and probe logs continue updating:
   ```sh
   # Zonal MIG (use --region={region} instead of --zone={zone} for Regional MIGs):
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --action-on-vm-failed-health-check=do-nothing
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --region={region} \
       --action-on-vm-failed-health-check=do-nothing
   ```
2. **Optional Full VM-Failure Repair Pause
   (`--default-action-on-vm-failure=do-nothing`)**:
   Disables repairs for **both** stopping/crashed VMs (`TERMINATED` / host
   errors) and unhealthy VMs (when `onFailedHealthCheck` is `DEFAULT_ACTION`).
   **API Restriction**: Compute Engine **rejects**
   `--default-action-on-vm-failure=do-nothing` (`defaultActionOnFailure:
   DO_NOTHING`) if the MIG has **autoscaling configured** or contains
   **suspended or stopped VMs**. Use only on non-autoscaled MIGs:
   ```sh
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --default-action-on-vm-failure=do-nothing
   ```
3. **Active Proactive Rolling Update Trap (`updatePolicy.type: PROACTIVE`)**:
   If a broken canary or rolling template update is in progress with
   `updatePolicy.type: PROACTIVE`, pausing repairs alone will **not** stop
   rolling replacements. Switch temporarily to opportunistic (with approval):
   ```sh
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --update-policy-type=opportunistic
   ```
4. **Never Detach or Delete a Shared Health Check to Stop Repairs**: Do not run
   `--clear-autohealing` if you still need live `detailedHealthState` telemetry,
   and **never delete** a health check shared with a Load Balancer Backend
   Service.

---

## Step 1: Inspect Live Health States & Query Both Cloud Logging Streams

### A. Inspect Live Per-Instance `detailedHealthState` & Repair History

`ManagedInstance` objects expose `instanceStatus`, `currentAction`, and
`instanceHealth[0].detailedHealthState` (`HEALTHY`, `UNHEALTHY`, `TIMEOUT`,
`UNKNOWN`, `DRAINING`). Always pass an explicit `--format` to guarantee
consistent machine-parsable fields (`instanceStatus`,
`instanceHealth[0].detailedHealthState`, `currentAction`—**not** `status` or
`healthStatus[0].healthState`) and avoid `gcloud beta` and `gcloud alpha`
dynamically hiding `ACTION` or `HEALTH_STATE` when unset (only GA displays
these columns unconditionally):

```sh
gcloud compute instance-groups managed list-instances {mig_name} --project={project_id} --zone={zone} \
    --format="table(name, instanceStatus:label=STATUS, instanceHealth[0].detailedHealthState:label=HEALTH_STATE, currentAction:label=ACTION, lastAttempt.errors.errors[0].code:label=LAST_ERROR)"

gcloud compute operations list --project={project_id} --filter="operationType~compute.instances.repair.*" --limit=25 \
    --format="table(insertTime, name, operationType, targetLink.basename():label=INSTANCE, status, statusMessage)"
```

### B. Understand & Query the Two Distinct Health Check Log Streams

Compute Engine writes MIG health state transitions and prober results to **two
separate Cloud Logging streams** with different `log_id`s, monitored
`resource.type` values, and enablement rules:

1. **Stream 1 — MIG Health State Change Platform Logs
   (`compute.googleapis.com/instance_group_manager_events`)**:
   - **Enabled by default** whenever an autohealing health check is attached to
     a MIG (routed to `_Default`; **not** controlled by `--enable-logging`). See
     [Monitoring managed instance health state changes](https://docs.cloud.google.com/compute/docs/instance-groups/monitoring-managed-instance-health-state-changes.md).
   - Indexed on `resource.type="gce_instance_group_manager"` with VM name in
     `labels."compute.googleapis.com/instance_name"` and state transitions in
     `jsonPayload.instanceHealthStateChange`.
   ```sh
   gcloud logging read 'resource.type="gce_instance_group_manager" AND log_id("compute.googleapis.com/instance_group_manager_events") AND jsonPayload.instanceHealthStateChange:* AND resource.labels.instance_group_manager_name="{mig_name}"' \
       --project={project_id} --freshness=7d --limit=25 \
       --format="table(timestamp, labels.\"compute.googleapis.com/instance_name\":label=INSTANCE, jsonPayload.instanceHealthStateChange.previousDetailedHealthState:label=PREV_STATE, jsonPayload.instanceHealthStateChange.detailedHealthState:label=NEW_STATE, jsonPayload.instanceHealthStateChange.healthCheck.basename():label=HEALTH_CHECK)"
   ```
2. **Stream 2 — Health Check Probe Transition Logs
   (`compute.googleapis.com/healthchecks`)**:
   - **Disabled by default**; emitted **only** when `--enable-logging` is set on
     the health check, and written **only on state transitions** (never for
     `UNKNOWN`). See
     [Health check logging](https://docs.cloud.google.com/load-balancing/docs/health-check-logging.md).
   - **Critical Monitored Resource Rule**: Probe logs for MIGs are indexed on
     **`resource.type="gce_instance_group"`**
     (`resource.labels.instance_group_name="{mig_name}"`), and for NEGs on
     **`resource.type="gce_network_endpoint_group"`**
     (`resource.labels.network_endpoint_group_id`)—**NEVER
     `resource.type="gce_instance"`** (which returns 0 rows). Exposes
     `probeResultText`, `responseLatency`, VM primary internal `ipAddress`,
     and probed `targetIp` (destination IP probed, e.g., Passthrough NLB VIP).
   ```sh
   # Enable probe logging (replace 'http' with 'https', 'http2', 'tcp', 'ssl', 'grpc', or 'grpc-with-tls'; use --region={region} if regional):
   gcloud compute health-checks update http {health_check_name} --project={project_id} --global --enable-logging

   gcloud logging read 'log_id("compute.googleapis.com/healthchecks") AND resource.type="gce_instance_group" AND resource.labels.instance_group_name="{mig_name}"' \
       --project={project_id} --freshness=7d --limit=25 \
       --format="table(timestamp, jsonPayload.healthCheckProbeResult.ipAddress:label=INSTANCE_IP, jsonPayload.healthCheckProbeResult.targetIp:label=TARGET_IP, jsonPayload.healthCheckProbeResult.previousDetailedHealthState:label=PREV_STATE, jsonPayload.healthCheckProbeResult.detailedHealthState:label=NEW_STATE, jsonPayload.healthCheckProbeResult.probeResultText:label=PROBE_RESULT, jsonPayload.healthCheckProbeResult.responseLatency:label=LATENCY)"
   ```
3. **Autohealing Recreate Audit Logs
   (`cloudaudit.googleapis.com/system_event`)**:
   Query `compute.instances.repair.recreateInstance` on `gce_instance` (routed
   to `_Required`) to confirm which VMs were recreated by autohealing:
   ```sh
   gcloud logging read 'resource.type="gce_instance" AND log_id("cloudaudit.googleapis.com/system_event") AND protoPayload.methodName="compute.instances.repair.recreateInstance"' \
       --project={project_id} --freshness=7d --limit=25 \
       --format="table(timestamp, protoPayload.resourceName.basename():label=INSTANCE, resource.labels.zone, protoPayload.status.message)"
   ```

### C. Log Analytics SQL Query: Rank MIGs by Health State Flap Volume

Platform logs (`instance_group_manager_events` and `healthchecks`) route to the
**`_Default`** bucket—**not** `_Required` (`_Required` stores only audit logs).
Upgrade `_Default` if needed (with user approval):

```sh
gcloud logging buckets update _Default --project={project_id} --location=global --enable-analytics
```

In `_AllLogs`, `resource.labels`, `labels`, and `json_payload` have BigQuery
type **`JSON`** (extract scalars via `JSON_VALUE(...)` before `GROUP BY`):

```sql
SELECT
  JSON_VALUE(resource.labels.instance_group_manager_name) AS mig_name,
  JSON_VALUE(resource.labels.location) AS location,
  JSON_VALUE(labels['compute.googleapis.com/instance_name']) AS instance_name,
  JSON_VALUE(json_payload.instanceHealthStateChange.detailedHealthState) AS detailed_health_state,
  COUNT(*) AS state_change_count,
  MAX(timestamp) AS latest_transition_time
FROM `{project_id}.global._Default._AllLogs`
WHERE
  timestamp >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
  AND resource.type = 'gce_instance_group_manager'
  AND log_id = 'compute.googleapis.com/instance_group_manager_events'
  AND json_payload.instanceHealthStateChange IS NOT NULL
GROUP BY mig_name, location, instance_name, detailed_health_state
ORDER BY state_change_count DESC, latest_transition_time DESC
LIMIT 50;
```

---

## Step 2: Diagnose & Remediate by `detailedHealthState` Branch

### Branch A: `detailedHealthState = UNHEALTHY` (TCP Reachable, Probe Rejected)

`UNHEALTHY` means the prober reached the VM's IP, **or** received an immediate
TCP `RST` (`Connection refused`), **or** received a response failing validation.

1. **Inspect Global vs. Regional Health Check Criteria & Recent Edits**:
   ```sh
   # Replace --global with --region={region} if the health check is regional:
   gcloud compute health-checks describe {health_check_name} --project={project_id} --global

   # Global health checks log under resource.type="gce_health_check"; regional health checks log under resource.type="api":
   gcloud logging read '(resource.type="gce_health_check" OR resource.type="api") AND log_id("cloudaudit.googleapis.com/activity") AND protoPayload.serviceName="compute.googleapis.com" AND protoPayload.methodName=~"compute\.(healthChecks|regionHealthChecks)\.(update|patch|insert|delete)"' \
       --project={project_id} --freshness=7d --limit=15 \
       --format="table(timestamp, protoPayload.authenticationInfo.principalEmail, protoPayload.methodName, protoPayload.resourceName)"
   ```
2. **Check Protocol-Specific Success Criteria & Loopback Binding** (see
   [Health checks overview](https://docs.cloud.google.com/load-balancing/docs/health-check-concepts.md)):
   - **HTTP / HTTPS / HTTP2**: Requires an exact **HTTP `200` (`OK`)** status
     code—**`301`/`302` HTTP->HTTPS redirects, `401`/`403` auth challenges, and
     `404` on `/`** mark the VM `UNHEALTHY`. Verify `--request-path`, `--port` /
     `--port-name` (matching the MIG's named port), `--host`, and `--response`
     (matched strictly against the **first 1,024 ASCII bytes** of the body).
     Custom request headers configured on a Load Balancer Backend Service are
     **not** sent by Google health check probers.
   - **gRPC**: Must implement `grpc.health.v1.Health/Check` returning `SERVING`
     (`grpc` uses plaintext; use `grpc-with-tls` for TLS-enabled gRPC servers;
     mTLS client certs are unsupported).
   - **Loopback Binding (`127.0.0.1` vs. `0.0.0.0`)**: If `curl
     localhost:{port}` works inside the VM while `probeResultText` reports
     `Connection refused`, verify via `ss -tulpn` that the server listens on
     `0.0.0.0:{port}` (or `:::{port}`), **not** only on `127.0.0.1:{port}`
     (which sends a TCP `RST` -> `UNHEALTHY` rather than `TIMEOUT`).
3. **Apply Conservative Autohealing Thresholds Without Breaking Load
   Balancers**:
   - **Blast-Radius Rule**: **Do NOT relax `--check-interval` or
     `--unhealthy-threshold` in-place on a health check shared with a Load
     Balancer Backend Service**—doing so slows traffic failover to dead VMs.
     Keep fast Load Balancer health checks on the Backend Service and attach a
     **dedicated, conservative autohealing health check** to the MIG (see
     [Set up an application-based health check and autohealing](https://docs.cloud.google.com/compute/docs/instance-groups/autohealing-instances-in-migs.md)):
     `--unhealthy-threshold` **`>= 3`** (never `1`), `--healthy-threshold`
     **`2`**, `--timeout` **`>= 5x` expected response time** (e.g., `5s`–`10s`,
     `timeoutSec <= checkIntervalSec`), and `--check-interval` **1x–3x
     `--timeout`** (e.g., `15s`–`30s`):
   ```sh
   # Replace 'http' with 'https', 'http2', 'tcp', 'ssl', 'grpc', or 'grpc-with-tls' as needed:
   gcloud compute health-checks create http {autohealing_hc_name} --project={project_id} --global \
       --port={health_check_port} --request-path={request_path} \
       --check-interval=15s --timeout=5s --unhealthy-threshold=3 --healthy-threshold=2

   # For a regional health check, pass projects/{project_id}/regions/{region}/healthChecks/{autohealing_hc_name}:
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --health-check=projects/{project_id}/global/healthChecks/{autohealing_hc_name} --initial-delay=300
   ```

### Branch B: `detailedHealthState = TIMEOUT` (Firewall or Unresponsive Guest)

`TIMEOUT` means the prober received **no reply within `--timeout`**—typically an
ingress VPC firewall drop, passthrough VIP mismatch, or an unresponsive guest
OS.

1. **Verify Probe Source CIDRs vs. Proxy Traffic Ranges by Load Balancer Type**:
   Distinguish centralized **health check probe ranges** from **GFE/Envoy proxy
   client-traffic ranges** (see
   [Probe IP ranges](https://docs.cloud.google.com/load-balancing/docs/health-check-concepts.md)):
   - **MIG Autohealing, Application Load Balancers, Proxy Network Load
     Balancers, and Internal Passthrough Network Load Balancers**:
     - **Centralized Probe Ranges**: IPv4 `35.191.0.0/16`; IPv6
       `2600:2d00:1:b029::/64`.
     - **Proxy Client-Traffic Ranges (not MIG probe sources)**: GFE-based LBs
       send client traffic from IPv4 `130.211.0.0/22` and IPv6
       `2600:2d00:1:1::/64` (still safe to allow alongside `35.191.0.0/16`).
       **Regional Envoy-Based LBs** send client traffic to MIGs from the VPC's
       regional **proxy-only subnet** CIDR (distributed Envoy probes from the
       proxy-only subnet apply only to hybrid or regional internet NEGs).
   - **Regional External Passthrough Network Load Balancers**: IPv4
     `35.191.0.0/16,209.85.152.0/22,209.85.204.0/22` (`209.85.152.0/22` for
     target pools); IPv6 `2600:1901:8001::/48`.
   - **Global External Passthrough Network Load Balancers**: IPv4
     `136.124.104.0/22,136.124.108.0/22`; IPv6
     `2600:1904:7::/48,2600:1904:8::/48`.
   - **Passthrough NLB Destination IP Nuance**: Probes arrive with the
     **forwarding rule VIP** as the destination IP—ensure the guest app binds
     to `0.0.0.0` (or the VIP) and guest `iptables`/`nftables`/`ufw` rules allow
     it.
2. **Inspect Effective Firewalls, Template Targets & VPC Firewall Logs**:
   Check effective firewalls on a member VM and inspect the MIG's Instance
   Template `tags` vs. `serviceAccounts` (via MCP
   `get_instance_template_properties` or `gcloud` below). **Important**: VPC
   Firewall Rules Logging is **off by default** and never logs drops from the
   **implied deny ingress** rule; 0 log rows does **not** prove probes are
   allowed, so always confirm an explicit allow rule in
   `get-effective-firewalls` (see
   [VPC firewall rules logging](https://docs.cloud.google.com/firewall/docs/vpc-firewall-rules-logging-overview.md)):
   ```sh
   gcloud compute instances network-interfaces get-effective-firewalls {vm_name} --project={project_id} --zone={zone}

   gcloud compute instance-templates describe {template_name} --project={project_id} \
       --format="yaml(properties.networkInterfaces[0].network, properties.tags.items, properties.serviceAccounts[0].email)"

   gcloud logging read 'resource.type="gce_subnetwork" AND log_id("compute.googleapis.com/firewall") AND (ip_in_net(jsonPayload.connection.src_ip, "35.191.0.0/16") OR ip_in_net(jsonPayload.connection.src_ip, "130.211.0.0/22") OR ip_in_net(jsonPayload.connection.src_ip, "209.85.152.0/22") OR ip_in_net(jsonPayload.connection.src_ip, "209.85.204.0/22") OR ip_in_net(jsonPayload.connection.src_ip, "136.124.104.0/22") OR ip_in_net(jsonPayload.connection.src_ip, "136.124.108.0/22"))' \
       --project={project_id} --freshness=1d --limit=20 \
       --format="table(timestamp, jsonPayload.disposition, jsonPayload.rule_details.reference, jsonPayload.connection.src_ip, jsonPayload.connection.dest_ip, jsonPayload.connection.dest_port)"
   ```
3. **Create the Ingress Firewall Rule
   (`roles/compute.securityAdmin` Required)**:
   Match the Instance Template's `--target-tags` **or**
   `--target-service-accounts` (mutually exclusive; omit both only if targeting
   all instances in `{network_name}`):
   ```sh
   gcloud compute firewall-rules create allow-health-check-probes \
       --project={project_id} --network={network_name} \
       --direction=INGRESS --action=ALLOW --rules=tcp:{health_check_port} \
       --source-ranges=35.191.0.0/16,130.211.0.0/22 --target-tags={target_tag}
   ```
4. **If Firewalls Are Verified Open -> Check Serial Console & System Events**:
   Inspect Serial Port 1 for kernel panics, out-of-memory events, or stalled
   startup scripts, and check `_Required` `system_event` logs for host errors:
   ```sh
   gcloud compute instances get-serial-port-output {vm_name} --project={project_id} --zone={zone} --port=1

   gcloud logging read 'resource.type="gce_instance" AND log_id("cloudaudit.googleapis.com/system_event") AND protoPayload.methodName=~"compute\.instances\.(hostError|terminateOnHostMaintenance|preempted|guestTerminate)"' \
       --project={project_id} --freshness=7d --limit=15 \
       --format="table(timestamp, protoPayload.resourceName.basename():label=INSTANCE, protoPayload.methodName, protoPayload.status.message)"
   ```

### Branch C: Slow-Boot Loops (`initialDelaySec`) & `UNKNOWN` Health States

1. **Understand `UNKNOWN` vs. Slow-Boot Recreate Loops**:
   - **`UNKNOWN` State**: New or modified autohealing setups take up to **10
     minutes** to begin probing VMs. **MIGs do NOT repair or recreate VMs while
     their health state is `UNKNOWN`**—repairs trigger only on `UNHEALTHY` or
     `TIMEOUT` after `initialDelaySec` expires.
   - **Critical CLI Default Gotcha (`initialDelaySec: 0`)**: While Cloud Console
     defaults autohealing initial delay to `300` seconds, **`gcloud` and the
     REST API default `initialDelaySec` to `0` seconds** (range `0`–`3600`s,
     starting when `currentAction` enters `VERIFYING`), causing slow-booting
     workloads (JVM/Spring Boot, package installs, model weights) to be
     terminated before startup completes.
2. **Measure Actual Boot Duration & Tune `--initial-delay`**:
   Inspect `autoHealingPolicies` via `describe` (**never** `get-named-ports`,
   which only lists port mappings, and **never** deprecated `beta ...
   set-autohealing`), measure boot-to-ready time via Serial Port 1 or between
   `v1.compute.instances.insert` and first `HEALTHY`, and update
   `--initial-delay` (up to `3600`s):
   ```sh
   gcloud compute instance-groups managed describe {mig_name} --project={project_id} --zone={zone} \
       --format="yaml(autoHealingPolicies)"
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --initial-delay=300
   ```

---

## Step 3: Validate Recovery, Restore Autohealing & Clean Up

1. **Confirm All Instances Report `RUNNING`, `HEALTHY`, and `isStable: true`**:
   ```sh
   gcloud compute instance-groups managed list-instances {mig_name} --project={project_id} --zone={zone} \
       --format="table(name, instanceStatus:label=STATUS, instanceHealth[0].detailedHealthState:label=HEALTH_STATE, currentAction:label=ACTION)"
   gcloud compute instance-groups managed describe {mig_name} --project={project_id} --zone={zone} \
       --format="yaml(status.isStable, currentActions)"
   ```
2. **CRITICAL CLEANUP — Re-Enable Production Autohealing & Rolling Updates**:
   Once member VMs remain stably `HEALTHY`, seek user approval and restore the
   exact pre-incident `instanceLifecyclePolicy` and `updatePolicy.type` values
   captured in Step 0's `describe` output. Never run the second or third
   commands unconditionally—setting `--update-policy-type=proactive` on an
   originally `OPPORTUNISTIC` MIG triggers immediate rolling VM replacements:
   ```sh
   # Restore onFailedHealthCheck (use =repair instead if Step 0 showed defaultActionOnFailure: DO_NOTHING with onFailedHealthCheck: REPAIR):
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --action-on-vm-failed-health-check=default-action
   # Only if modified in Step 0:
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --default-action-on-vm-failure=repair
   # Only if modified in Step 0 (was PROACTIVE and switched to opportunistic):
   gcloud compute instance-groups managed update {mig_name} --project={project_id} --zone={zone} \
       --update-policy-type=proactive
   ```
3. **Optional — Disable Temporary Probe Logging & Delete Test Resources**:
   Disable temporary probe logging if needed to control Cloud Logging ingestion,
   and omit `--quiet` on manual `delete` commands so interactive confirmation
   prevents accidental deletion:
   ```sh
   gcloud compute health-checks update http {health_check_name} --project={project_id} --global --no-enable-logging
   gcloud compute instance-groups managed delete {mig_name} --project={project_id} --zone={zone}
   gcloud compute health-checks delete {autohealing_hc_name} --project={project_id} --global
   ```
4. **Pricing Reference**: Health checks and MIG autohealing policies incur no
   standalone hourly charge beyond member Compute Engine VM instances, Load
   Balancer forwarding rules, and Cloud Logging ingestion above the free monthly
   allotment. Consult [Google Cloud pricing](https://cloud.google.com/pricing)
   and [Compute Engine pricing](https://cloud.google.com/compute/all-pricing)
   for current regional rates rather than quoting hardcoded dollar figures.
