# Load Balancing Analysis Reference

Use Cloud Load Balancing control-plane inspection, Load Balancing request logs,
Health Check logs (`compute.googleapis.com/healthchecks`), BigQuery
(`_AllLogs`), and Cloud Monitoring metrics to troubleshoot 4xx/5xx errors,
unhealthy backends, timeouts, latency, and routing issues.

## Table of Contents

- [1. Control-Plane Discovery](#1-control-plane-discovery): Lines 17-98
- [2. Load Balancing Logs and BigQuery](#2-load-balancing-logs-and-bigquery): Lines 102-158
- [3. Health Check Logs](#3-health-check-logs): Lines 162-178
- [4. Cloud Monitoring Metrics](#4-cloud-monitoring-metrics): Lines 182-202
- [5. Common Symptoms, Diagnostic Evidence, and Causes](#5-common-symptoms-diagnostic-evidence-and-causes): Lines 206-214
- [Reference Documentation](#reference-documentation): Lines 218-224

## 1. Control-Plane Discovery

Trace the target load balancer's resource chain (`Forwarding Rule -> Target
Proxy -> URL Map -> Backend Service -> Health Check -> NEG / Instance Group ->
Backends`). Batch independent read-only `gcloud` lookups in parallel; list
project-wide resources when starting from an unknown VIP or symptom, or
`describe` named resources directly:

```bash
# 1. Discover forwarding rules, URL maps, backend services, instances, and firewall rules
gcloud compute forwarding-rules list --project={project_id} \
  --format="table(name,region.basename(),IPAddress,IPProtocol,ports,portRange,allPorts,loadBalancingScheme,allowGlobalAccess,target.basename(),backendService.basename())"

gcloud compute url-maps list --project={project_id} \
  --format="yaml(name,region,defaultService,hostRules,pathMatchers)"

gcloud compute backend-services list --project={project_id} \
  --format="table(name,region.basename(),loadBalancingScheme,protocol,timeoutSec,sessionAffinity,healthChecks.map().basename().list(),backends[].group.basename().list())"

gcloud compute instances list --project={project_id} \
  --format="table(name,zone.basename(),networkInterfaces[0].networkIP,tags.items.list(),status)"

gcloud compute firewall-rules list --project={project_id} \
  --format="table(name,network.basename(),direction,priority,sourceRanges.list():label=SRC_RANGES,destinationRanges.list():label=DEST_RANGES,allowed[].map().firewall_rule().list():label=ALLOW,denied[].map().firewall_rule().list():label=DENY,targetTags.list():label=TARGET_TAGS,disabled)"

# 2. Verify backend service details, runtime health, health check config, endpoints, and LB logs
gcloud compute backend-services describe {backend_service} --global --project={project_id} \
  --format="yaml(name,protocol,loadBalancingScheme,timeoutSec,sessionAffinity,securityPolicy,healthChecks,backends,logConfig)"

gcloud compute backend-services get-health {backend_service} --global --project={project_id}

gcloud compute health-checks describe {health_check} --global --project={project_id} \
  --format="yaml(name,type,checkIntervalSec,timeoutSec,logConfig,httpHealthCheck,httpsHealthCheck,http2HealthCheck,tcpHealthCheck,sslHealthCheck,grpcHealthCheck,grpcTlsHealthCheck)"

# If backed by a zonal NEG or instance group:
gcloud compute network-endpoint-groups list-network-endpoints {neg_name} --zone={zone} --project={project_id}
# (or: gcloud compute instance-groups list-instances {ig_name} --zone={zone} --project={project_id})
# On HTTPS / TLS errors or 403s, also inspect target-https-proxies (sslCertificates, sslPolicy, certificateMap) or security-policies describe.

# LB request logs (omit AND httpRequest.status>=400 when inspecting 2xx/3xx routing, redirects, or session loss across serverIp):
gcloud logging read 'resource.type=("http_load_balancer" OR "http_external_regional_lb_rule" OR "internal_http_lb_rule") AND resource.labels.forwarding_rule_name="{forwarding_rule}" AND httpRequest.status>=400' \
  --project={project_id} --freshness=1h --limit=50 --format="table(timestamp,httpRequest.status,httpRequest.serverIp,httpRequest.requestUrl,httpRequest.latency,jsonPayload.statusDetails,jsonPayload.proxyStatus)" --quiet

# 3. Backend host inspection (use a known safe literal {path}; never interpolate raw httpRequest.requestUrl values containing shell metacharacters; isolate an ephemeral key so OS Login TTL does not overwrite ~/.ssh/google_compute_engine)
ssh_dir=$(mktemp -d)
gcloud compute ssh {vm_name} --zone={zone} --project={project_id} \
  --ssh-key-file="$ssh_dir/key" --ssh-key-expire-after=5m --quiet --command='
  ss -tulpn;
  curl -sS -i --max-time 5 -- "http://127.0.0.1:{port}{path}" | head -n 30 || true;
  systemctl list-units --type=service --state=running,failed --no-pager;
  journalctl -n 50 --no-pager
'
rm -rf -- "$ssh_dir"
```

*(For regional resources, replace `--global` with `--region={region}`.)*

### Investigation Principles

- **Corroborate Config with Live Telemetry (Read-Only)**: Keep diagnostics
  strictly read-only—never mutate cloud resources, instance metadata, or
  workload files or databases during triage. Corroborate static configuration
  against `get-health`, endpoint/group membership, and (for HTTP/HTTPS LBs) LB
  request logs (`status`, `statusDetails` / `proxyStatus`, `serverIp`). When
  logs return empty,
  account for why—whether `logConfig.enable` is `false` on the backend service
  or health check (recommend `--enable-logging` when transition or request
  visibility is missing) or failures occur during TCP/TLS setup prior to HTTP
  logging. Report only listener states, settings, and timings verified by
  command output.
- **Isolate LB vs. Network vs. Workload**: Conclude from control-plane state and
  LB logs when they conclusively prove a routing, membership, protocol, or
  firewall fault. Inspect backend workloads (e.g., `journalctl` and systemd
  units over the incident window, application/worker configs and slow handlers,
  or Cloud Run request logs and scaling limits) only when `statusDetails` or
  failing probes implicate backend behavior or leave a past outage unexplained.
  When an upstream timeout aborts before the backend logs a request duration,
  time a single bounded request directly against the local backend listener
  (with `--max-time` above `timeoutSec`) rather than generating load bursts or
  guessing runtimes.
- **Client-Side Path Verification**: When client failures produce no HTTP LB
  log entries (such as connection timeouts to an internal VIP or pre-HTTP TLS
  handshake rejections), verify the client's VPC/region against the forwarding
  rule and inspect frontend TLS certificates/SSL policies or run a temporary
  Connectivity Test.

---

## 2. Load Balancing Logs and BigQuery

- **Monitored Resource Types**:
  - `http_load_balancer` (Global External ALB, Classic ALB)
  - `http_external_regional_lb_rule` (Regional External ALB)
  - `internal_http_lb_rule` (Regional & Cross-Region Internal ALB)
  - `tcp_ssl_proxy_rule` / `l4_proxy_rule` (Proxy Network Load Balancers)
  - `loadbalancing.googleapis.com/ExternalNetworkLoadBalancerRule` /
    `loadbalancing.googleapis.com/InternalNetworkLoadBalancerRule` (Passthrough
    NLBs, log `loadbalancing.googleapis.com%2Fflows`, when logging is enabled)
- **Key Fields**:
  - `httpRequest.status`, `httpRequest.serverIp`, `httpRequest.requestMethod`,
    `httpRequest.requestUrl`, `httpRequest.latency`
  - `jsonPayload.statusDetails` (Global/Classic ALBs, e.g.,
    `failed_to_pick_backend`, `failed_to_connect_to_backend`,
    `backend_timeout`,
    `backend_connection_closed_before_data_sent_to_client`,
    `response_sent_by_backend`)
  - `jsonPayload.proxyStatus` (Envoy-based regional
    ALBs—`http_external_regional_lb_rule` and `internal_http_lb_rule`—populate
    this on proxy errors and omit it on normal backend responses)
  - `jsonPayload.backendTargetProjectNumber`,
    `jsonPayload.enforcedSecurityPolicy`

**BigQuery (`execute_sql_readonly` MCP or `bq query`)** — aggregate 4xx/5xx
responses by `statusDetails` / `proxyStatus`:

```bash
bq query --use_legacy_sql=false --format=json --project_id={project_id} '
SELECT
  http_request.status AS status,
  COALESCE(JSON_VALUE(json_payload.statusDetails), JSON_VALUE(json_payload.proxyStatus)) AS status_details,
  COUNT(*) AS request_count
FROM `{project_id}.{dataset_id}._AllLogs`
WHERE
  resource.type IN ("http_load_balancer", "http_external_regional_lb_rule", "internal_http_lb_rule")
  AND http_request.status >= 400
  AND timestamp >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)
GROUP BY 1, 2
ORDER BY request_count DESC
LIMIT 20
'
```

**Cloud Logging (`list_log_entries` MCP or `gcloud logging read`)** — Cloud
Logging `entries.list` enforces a 60 RPM per-project read quota: fetch one broad
`--limit=50` summary query rather than issuing repeated narrow filter queries,
prefer BigQuery `_AllLogs` when linked, and wait briefly before retrying on
`429` (use `--freshness=1h` for active issues or `--freshness=1d` for historical
incidents, and `--format=json --limit=5` only when full payload fields are
needed):

```bash
gcloud logging read 'resource.type=("http_load_balancer" OR "http_external_regional_lb_rule" OR "internal_http_lb_rule") AND resource.labels.forwarding_rule_name="{forwarding_rule}" AND httpRequest.status>=400' \
  --project={project_id} --freshness=1h --limit=50 --format="table(timestamp,httpRequest.status,httpRequest.serverIp,httpRequest.requestUrl,httpRequest.latency,jsonPayload.statusDetails,jsonPayload.proxyStatus)" --quiet
```
*(Add `AND timestamp>="{start_time}"` when an incident start time is known.)*

---

## 3. Health Check Logs

- **Log Name**:
  `projects/{project_id}/logs/compute.googleapis.com%2Fhealthchecks`
- **Monitored Resource**: `gce_instance_group` or `gce_network_endpoint_group`
- **Key Payload Fields** (`jsonPayload.healthCheckProbeResult`): `healthState`
  (`"HEALTHY"` / `"UNHEALTHY"`), `previousHealthState`, `probeResultText`,
  `responseLatency`, `ipAddress`, `targetPort`
- **Transition Logging**: Health check logs record state transitions only and
  are disabled by default (`logConfig.enable: false`; enable via
  `--enable-logging` when historical transition visibility is needed).

```bash
gcloud logging read 'logName="projects/{project_id}/logs/compute.googleapis.com%2Fhealthchecks"' \
  --project={project_id} --freshness=1d --limit=20 --format=json --quiet
```
*(Add `AND timestamp>="{start_time}"` when an incident start time is known.)*

---

## 4. Cloud Monitoring Metrics

- **Global & Classic External ALBs (`https_lb_rule`)**:
  - `loadbalancing.googleapis.com/https/request_count` (`DELTA` INT64; metric
    labels: `response_code`, `response_code_class`; resource label:
    `backend_target_name`), `https/backend_latencies`, `https/total_latencies`
    (`DELTA` DISTRIBUTION)
- **Regional External & Internal Envoy ALBs**:
  - `loadbalancing.googleapis.com/https/external/regional/{request_count,backend_latencies,total_latencies}`
    (`http_external_regional_lb_rule`)
  - `loadbalancing.googleapis.com/https/internal/{request_count,backend_latencies,total_latencies}`
    (`internal_http_lb_rule`)
- **Network Load Balancers (`loadbalancing.googleapis.com`)**:
  - `loadbalancing.googleapis.com/l3/internal/rtt_latencies`
    (`internal_tcp_lb_rule`), `l3/external/rtt_latencies`
    (`loadbalancing.googleapis.com/ExternalNetworkLoadBalancerRule`,
    `tcp_lb_rule`)
  - `loadbalancing.googleapis.com/l4_proxy/tcp/new_connections_count` /
    `l4_proxy/tcp/closed_connections_count` (`l4_proxy_rule`),
    `tcp_ssl_proxy/new_connections` / `tcp_ssl_proxy/closed_connections`
    (`tcp_ssl_proxy_rule`)

---

## 5. Common Symptoms, Diagnostic Evidence, and Causes

| Symptom Class | Diagnostic Evidence to Check | Common Architectural Causes & Remediations |
| :--- | :--- | :--- |
| **Unhealthy Backends (`get-health` reports `UNHEALTHY`)** | 1. Compare `health-checks` protocol, port, and `requestPath` against NEG/instance-group ports and backend listener.<br>2. Check VPC ingress/egress firewall rules and instance `tags` for health-check ranges (`35.191.0.0/16`, `130.211.0.0/22`; plus `209.85.152.0/22`, `209.85.204.0/22` on Regional External Passthrough NLB).<br>3. If control plane and firewall match, inspect backend listener/service state (and on passthrough NLB, `google-guest-agent` and `ip route show table local`). | - **Firewall / Tag Mismatch**: Probe or return ranges blocked or `targetTags` missing on backend VM -> allow probe ranges or apply the required tag.<br>- **Probe Config Mismatch**: Health check port, protocol, or path does not match the backend listener (HTTP checks require `200 OK`; `301`/`302` redirects or `4xx`/`5xx` fail) -> align health-check settings or endpoint.<br>- **Backend Listener or Guest Environment Down**: Application process is not listening on the target port, or (on passthrough NLB) the VM guest agent (`google-guest-agent`) is inactive -> fix service config or start guest agent. |
| **LB Proxy `403` / `502` / `503` / `504` (`statusDetails != response_sent_by_backend` or `proxyStatus` populated)** | 1. Group LB logs by `httpRequest.status` and `jsonPayload.statusDetails` / `jsonPayload.proxyStatus` over the affected window.<br>2. Check NEG/instance-group membership, `backend-services.protocol`, `timeoutSec`, `securityPolicy`, and `healthChecks.logConfig.enable`.<br>3. For regional ALBs (`INTERNAL_MANAGED` / `EXTERNAL_MANAGED`), check `REGIONAL_MANAGED_PROXY` subnet CIDR firewall rules. | - **`failed_to_pick_backend` (`502` on Classic ALB / `503` on Envoy-based ALBs, `proxyStatus` `destination_unavailable`)**: No healthy backends available during the window (check current or historical backend service disruptions and health-check transition logs in Section 3).<br>- **`failed_to_connect_to_backend` (`502`/`503`)**: Empty NEG/backend group, firewall blocking the `REGIONAL_MANAGED_PROXY` subnet CIDR to the backend port, or `backend-services.protocol` TLS/`HTTP2` ALPN mismatch (e.g., `HTTP2` against an HTTP/1.1-only TLS backend).<br>- **`backend_connection_closed_before_data_sent_to_client` (`502`/`503`)**: Backend keepalive timeout is shorter than the LB's `600s` backend keepalive -> set backend keepalive timeout above `600s`.<br>- **`backend_timeout` (`502` on Classic ALB / `504` on Envoy-based ALBs, `proxyStatus` `http_response_timeout`)**: Backend response exceeds `backend-services.timeoutSec` (note that automatic GET retries on Classic ALB can multiply client-observed latency before returning `502`) -> measure actual backend execution time if unlogged, then increase `timeoutSec` above true runtime or optimize the slow endpoint.<br>- **Cloud Armor Deny (`403` / `503`, `enforcedSecurityPolicy`)**: Request blocked or rate-limited by Cloud Armor security policy -> inspect `gcloud compute security-policies describe` and adjust rule or rate limit. |
| **Backend-Returned `4xx` / `5xx` or High Latency (`response_sent_by_backend`)** | 1. Confirm `statusDetails="response_sent_by_backend"` (or `proxyStatus` absent with `serverIp` populated on regional ALBs) and compare `httpRequest.latency` vs. `backend_latencies`.<br>2. Inspect backend service/revision logs (`cloud_run_revision`, `gce_instance`) and scaling/concurrency settings. | - **Capacity or Concurrency Saturation (`429` / `503`)**: Traffic exceeds Cloud Run `maxScale` / `containerConcurrency` or VM worker capacity -> increase concurrency/instance limits or scale backends.<br>- **Backend Application Latency**: End-to-end latency is spent inside backend processing -> inspect backend application code/logs to optimize slow handlers or downstream queries. |
| **Routing Errors (`404`, Partial Failures, or Lost Session State)** | Inspect `url-maps describe` (`pathMatchers`, `defaultService`), `backend-services describe` (`sessionAffinity`, `backends`), LB request logs, and per-backend health/application logs. | - **URL Map Misroute**: Path or host rule targets a wrong or unhealthy backend service -> update the URL map route.<br>- **Partial Backend Failure**: One instance in a multi-backend group is failing health checks or dropping traffic -> inspect the unhealthy instance.<br>- **Missing Session Affinity**: Stateful backend replicas lack shared state while `sessionAffinity` is `NONE` -> enable session affinity (`GENERATED_COOKIE` / `CLIENT_IP`) or externalize state. |
| **Client Connection Timeout or TLS Handshake Failure to LB VIP (No LB Log Entry)** | Check `forwarding-rules describe` (`IPAddress`, `ports`, `portRange`, `allPorts`, `loadBalancingScheme`, `allowGlobalAccess`, `network`, `region`) and caller VPC/region. For HTTPS frontends, also inspect `target-https-proxies describe`, `ssl-certificates describe` (or Certificate Manager), and `ssl-policies describe`. | - **Cross-Region Client without Global Access**: Caller is in a different region from an `INTERNAL_MANAGED` / `INTERNAL` forwarding rule with `allowGlobalAccess` disabled -> enable `--allow-global-access` or call from the same region.<br>- **Frontend TLS Certificate or SSL Policy Mismatch**: Expired/unattached SSL certificate or `sslPolicy` `minTlsVersion`/cipher profile rejecting client TLS handshakes -> renew/attach valid cert or align `sslPolicy`.<br>- **Passthrough NLB with All Backends Down**: Passthrough NLB forwards packets directly to backends; if all backends are unhealthy or blocked by firewall, connections time out. |

---

## Reference Documentation

- [Global External ALB Logging & Monitoring](https://docs.cloud.google.com/load-balancing/docs/https/https-logging-monitoring.md.txt)
- [Regional External ALB Logging & Monitoring](https://docs.cloud.google.com/load-balancing/docs/https/https-reg-logging-monitoring.md.txt)
- [Internal ALB Logging & Monitoring](https://docs.cloud.google.com/load-balancing/docs/l7-internal/monitoring.md.txt)
- [External Passthrough NLB Logging & Monitoring](https://docs.cloud.google.com/load-balancing/docs/network/reg-ext-netlb-logging-monitoring.md.txt) & [Internal Passthrough NLB Logging & Monitoring](https://docs.cloud.google.com/load-balancing/docs/internal/internal-logging-monitoring.md.txt)
- [Health Checks Overview](https://docs.cloud.google.com/load-balancing/docs/health-check-concepts.md.txt) & [Health Check Logging](https://docs.cloud.google.com/load-balancing/docs/health-check-logging.md.txt)
