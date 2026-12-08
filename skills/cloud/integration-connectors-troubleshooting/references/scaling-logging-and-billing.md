# Node Scaling, HTTP 429 Throttling, Idle Node Billing, Logging, and Escalation

Use this reference to diagnose HTTP `429 Too Many Requests` node exhaustion,
explain and stop unexpected baseline node charges on idle connections, enable
and query `connectors.googleapis.com/Connection` logs and metrics, and prepare a
Cloud Customer Care escalation bundle.

-   [Node Scaling Architecture and HTTP 429 Throttling](#node-scaling-architecture-and-http-429-throttling)
-   [Idle Connection Node Billing and Suspending Connections](#idle-connection-node-billing-and-suspending-connections)
-   [Enabling and Querying Connection Logs (`logConfig`)](#enabling-and-querying-connection-logs-logconfig)
-   [Cloud Monitoring Metrics (`connectors.googleapis.com/Connection`)](#cloud-monitoring-metrics-connectorsgoogleapiscomconnection)
-   [Escalate to Cloud Customer Care](#escalate-to-cloud-customer-care)

## Node Scaling Architecture and HTTP 429 Throttling

Integration Connectors processes traffic on dedicated runtime nodes configured
via `nodeConfig` on each connection:

-   **Minimum nodes (`nodeConfig.minNodeCount`):** Configured on the connection
    (commonly `2` for high availability).
-   **Maximum nodes (`nodeConfig.maxNodeCount`):** Configurable up to `100`
    nodes per connection for Pay-As-You-Go projects (Subscription projects must
    contact Support).
-   **Node capacity:** Per the
    [Autoscaling documentation](https://docs.cloud.google.com/integration-connectors/docs/autoscaling.md.txt),
    the maximum transactions a node can handle depends on various factors;
    verify your backend systems can handle increased traffic before raising
    `minNodeCount`.

### Diagnosing HTTP 429 (`Too Many Requests` / `RESOURCE_EXHAUSTED`)

When a Connectors task fails with HTTP `429`, determine whether the throttling
originated from **Integration Connectors node saturation** or from the
**downstream SaaS/database rate limit**:

1.  Check `connectors.googleapis.com/connection/nodes` and
    `connectors.googleapis.com/connection/response_count` (grouped by `code` and
    `connector_fault`) in Cloud Monitoring.
2.  Check `connections.get?view=FULL` for `nodeConfig.minNodeCount` and
    `nodeConfig.maxNodeCount`.
3.  **If active nodes hit `maxNodeCount` (or burst traffic spiked faster than
    autoscaling):**

    -   Raise `minNodeCount` (to pre-warm capacity for sudden bursts) or
        `maxNodeCount` on the connection after user confirmation:

        ```bash
        # State-changing: requires user confirmation before running
        curl -X PATCH \
          -H "Authorization: Bearer $(gcloud auth print-access-token)" \
          -H "Content-Type: application/json" \
          -d '{"nodeConfig": {"minNodeCount": 4, "maxNodeCount": 50}}' \
          "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME?updateMask=nodeConfig"
        ```
    -   Configure a task retry policy (`EXPONENTIAL_BACKOFF`) on the calling
        Connectors task in Application Integration.

## Idle Connection Node Billing and Suspending Connections

### How Active Connections Incur Node Charges

Active Integration Connectors connections retain resident runtime nodes
(governed by `nodeConfig.minNodeCount`, commonly `2`) and are billed per
node-hour beyond any applicable free tier (see
[Integration Connectors pricing](https://cloud.google.com/application-integration/pricing)),
regardless of whether `connection/request_count` is `0`. Lowering
`maxNodeCount` does **not** reduce baseline charges for resident minimum nodes.

### How to Stop Node Billing Without Deleting the Connection

Per
[Suspend and resume a connection](https://docs.cloud.google.com/integration-connectors/docs/suspend-resume-connection.md.txt),
if a connection is idle (for example in dev/staging environments or temporarily
unused), you can **suspend** it instead of deleting it. Suspending sets
`status.state` to `INACTIVE`, frees up the nodes used by the connection, and
stops billing for the connection while preserving its configuration, endpoint
attachment references, and Tenant Project ID (`serviceDirectory`). Resuming a
suspended connection returns it to `ACTIVE` and makes it billable again (see
[Integration Connectors pricing](https://cloud.google.com/application-integration/pricing)):

```bash
# Suspend a connection to scale resident nodes to 0 (state-changing; requires user confirmation)
curl -X PATCH \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"suspended": true}' \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME?updateMask=suspended"

# Resume a suspended connection (state-changing; requires user confirmation)
curl -X PATCH \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"suspended": false}' \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME?updateMask=suspended"
```

## Enabling and Querying Connection Logs (`logConfig`)

Cloud Logging for Integration Connectors is **disabled by default**
(`logConfig.enabled: false`). When disabled, runtime task failures do not appear
under `resource.type="connectors.googleapis.com/Connection"`.

### 1. Check or Enable `logConfig`

Inspect `logConfig` in `connections.get?view=FULL`. Supported log levels
(`logConfig.level`) are `ERROR`, `INFO`, and `DEBUG` (use `DEBUG` temporarily
when diagnosing complex backend payload or protocol errors).

```bash
# Enable Connection Cloud Logging at ERROR or INFO level (state-changing; requires user confirmation)
curl -X PATCH \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"logConfig": {"enabled": true, "level": "INFO"}}' \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME?updateMask=logConfig"
```

### 2. Querying Connection Logs and Trace IDs

```bash
# 1. All error logs for a specific connection in LOCATION
gcloud logging read \
  'resource.type="connectors.googleapis.com/Connection" AND resource.labels.location="LOCATION" AND resource.labels.connection="CONNECTION_NAME" AND severity>=ERROR' \
  --project="PROJECT_ID" \
  --limit=25 \
  --format=json

# 2. Trace one specific Application Integration Connectors task attempt
# Format: EXECUTIONID_TASKID_ATTEMPTNUMBER (for example 11111111-2222-3333-4444-555555555555_1_2)
# Match both snake_case and camelCase trace ID fields emitted across connector runtime versions
gcloud logging read \
  'resource.type="connectors.googleapis.com/Connection" AND (jsonPayload.integration_connectors_trace_id="EXECUTIONID_TASKID_ATTEMPTNUMBER" OR jsonPayload.integrationConnectorsTraceId="EXECUTIONID_TASKID_ATTEMPTNUMBER")' \
  --project="PROJECT_ID" \
  --limit=20 \
  --format=json

# 3. Audit logs for control-plane connection create/update/delete operations
gcloud logging read \
  'resource.type="audited_resource" AND protoPayload.serviceName="connectors.googleapis.com" AND protoPayload.resourceName:"connections/CONNECTION_NAME"' \
  --project="PROJECT_ID" \
  --limit=20 \
  --format=json
```

## Cloud Monitoring Metrics (`connectors.googleapis.com/Connection`)

Query these diagnostic metrics on monitored resource
`connectors.googleapis.com/Connection` (resource labels: `resource_container`,
`location`, `connection`) to separate node saturation from downstream rate
limits; see
[Integration Connectors Cloud Monitoring metrics](https://docs.cloud.google.com/integration-connectors/docs/cloud-monitoring.md.txt)
for the full metric catalog:

Metric (`connectors.googleapis.com/...`) | Type          | Key Labels                                     | Purpose
---------------------------------------- | ------------- | ---------------------------------------------- | -------
`connection/nodes`                       | GAUGE / INT64 | `provider`                                     | Number of connection nodes available for a connection (use this metric, not `connection/state`, for running node count).
`connection/response_count`              | DELTA / INT64 | `code`, `method`, `service`, `connector_fault` | Responses grouped by status code (for example `code="429"`, `code="500"`) and whether the connector service caused the fault (`connector_fault`).

Note: `connection/response_count` (along with `connection/request_count` and
`connection/latencies`) does **not** carry the `provider` label—join metrics
only on labels present on both metrics (such as `location` and `connection`, or
join `provider` across `connection/nodes`, `connection/request_sizes`,
`connection/response_sizes`, and `connection/state`).

## Escalate to Cloud Customer Care

Do not speculate about Google's internal systems. If all user-side
configuration, IAM, schema, and network checks pass, draft a support case with
the following evidence bundle, redact all credentials and secret values, and
have the user submit it at
[Cloud Customer Care](https://cloud.google.com/support):

```text
Product: Integration Connectors
Project ID and number: PROJECT_ID / CONNECTION_PROJECT_NUMBER
Connection name and location: projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME
Connector provider and version: CONNECTOR_VERSION
Connection status.state and status.status: STATE / STATUS_DESCRIPTION
Node configuration (minNodeCount / maxNodeCount) and current vs. peak QPS: MIN_NODES/MAX_NODES nodes, CURRENT_QPS / PEAK_QPS QPS
Tenant Project ID (from serviceDirectory): CONNECTOR_TENANT_PROJECT
Failed operation ID (if stuck in CREATING/UPDATING): OPERATION_ID
Time window (UTC): START_UTC to END_UTC
Sample integration_connectors_trace_id (if called from Application Integration): EXECUTIONID_TASKID_ATTEMPTNUMBER
Deployment model and imageLocation (from connections.get?view=FULL): DEPLOYMENT_MODEL / IMAGE_LOCATION
Schema metadata state and errorMessage: SCHEMA_STATE / SCHEMA_ERROR
Steps already verified: STEPS_TAKEN
```
