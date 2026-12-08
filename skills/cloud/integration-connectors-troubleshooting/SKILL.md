---
name: integration-connectors-troubleshooting
metadata:
  publisher: google
  version: "1.0.0"
  category: ApplicationDevelopment
description: >-
  Diagnoses Google Cloud Integration Connectors connections that fail to provision, enter
  ERROR or AUTHORIZATION_REQUIRED state, fail schema refresh, return HTTP 403 or 429, drop
  events, or incur unexpected node charges. Use when troubleshooting Connectors REST v1 or v2
  APIs, Secret Manager or OAuth credentials, cross-project service accounts, runtime
  entityTypes or actions, Cloud Logging trace IDs, or VPC Service Controls. Do not use for
  Private Service Connect, DNS, load balancer, or CData socket errors 10001-10005 (use
  integration-connectors-network-troubleshooting) or workflow execution failures (use
  application-integration-troubleshooting).
---

# Integration Connectors Troubleshooting

Diagnose and recover Google Cloud Integration Connectors connections that fail
provisioning, enter `ERROR` or `AUTHORIZATION_REQUIRED`, fail schema discovery,
return HTTP 403 or HTTP 429, stall on eventing subscriptions, or generate
unexpected node charges.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you MUST
read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Progressive Disclosure (Context Efficiency)

-   After reading `references/attribution.md`, execute **Step 1**
    (`connections.get?view=FULL`) **before** reading any other files in
    `references/`.
-   Only read the single domain reference file (`auth-and-iam.md`,
    `schema-and-eventing.md`, or `scaling-logging-and-billing.md`) that matches
    the confirmed failure layer from Step 1. Do not pre-read unrelated reference
    files or sibling skills unless handing off.

## Tooling and Scope Boundaries

-   **REST is the interface for Integration Connectors.** There is no
    `gcloud connectors` command group. Query control-plane resources via
    `https://connectors.googleapis.com/v1/...` and data-plane runtime actions
    and entities via `https://connectors.googleapis.com/v2/...` using `curl`
    with `gcloud auth print-access-token`.
-   **Standard `gcloud` commands apply** for authentication (`gcloud auth`), API
    enablement (`gcloud services`), IAM (`gcloud projects`, `gcloud iam`),
    Secret Manager (`gcloud secrets`), Cloud Logging (`gcloud logging read`),
    and VPC Service Controls (`gcloud access-context-manager`).
-   **Regional vs. global scope.** Connections, endpoint attachments, and
    regional settings live in a specific Google Cloud `LOCATION` (for example
    `us-central1`), whereas `providers` / `connectorVersions`, DNS managed
    zones, and custom connectors live under `locations/global`. If the
    connection's region is unknown, list connections in the user's primary
    region or check
    [Integration Connectors locations](https://docs.cloud.google.com/integration-connectors/docs/locations.md.txt).
-   **Sibling skills:**
    -   Use `integration-connectors-network-troubleshooting` when a connection
        fails with CData transport codes (`[10001]` `ECONNREFUSED`, `[10002]`
        `EHOSTUNREACH`, `[10003]` proxy auth, `[10004]` `ETIMEDOUT`, `[10005]`
        `ECONNRESET`), URL scheme validation errors, Private Service Connect
        `PENDING` attachments, Cloud SQL Direct Private Service Connect SSL
        constraints, load balancer/NEG routing drops, or Cloud DNS
        `UnknownHostException` / `UnresolvedAddressException`.
    -   Use `application-integration-troubleshooting` when the connection itself
        is healthy (`ACTIVE`) and you need to debug workflow execution states,
        task retries, suspensions, or triggers.

## Safety and Confirmation Rules

-   **Read-only checks run freely:** `connections.list`, `connections.get`
    (`?view=FULL`), `connectorVersions.get`, `operations.list`,
    `operations.get`, `connectionSchemaMetadata` get calls, runtime v2
    `actions.list` / `entityTypes.list`, `gcloud secrets get-iam-policy`,
    `gcloud projects get-iam-policy`, and `gcloud logging read`.
-   **State-changing actions require explicit user confirmation.** Before
    modifying host CLI state (`gcloud auth login`, `gcloud config set project` —
    prefer passing `--project="PROJECT_ID"` explicitly on commands), enabling
    APIs (`gcloud services enable`), patching a connection (`connections.patch`,
    including `suspended`, `nodeConfig`, `logConfig`, `authConfig`, or
    `authOverrideEnabled`), refreshing schema metadata (`:refresh`), repairing
    eventing (`:repairEventing`), executing runtime v2 write actions or custom
    SQL (`:executeSqlQuery`), or modifying IAM/Secret Manager policies, show the
    exact command and wait for user approval.
-   **Never delete connections or secrets** to "reset" a broken state unless the
    user explicitly asks; deleting a connection breaks referencing Application
    Integration tasks and drops its provisioned runtime endpoint, OAuth
    authorizations, and event subscriptions.

## Prerequisites and Setup Check

-   **CLI and evidence-mode fallback:** Requires `curl` and the Google Cloud CLI
    ([install gcloud](https://docs.cloud.google.com/sdk/docs/install-sdk.md.txt)).
    If `gcloud` or live project access is unavailable, proceed in evidence mode
    by asking the user for the `connections.get?view=FULL` JSON output, error
    messages, and relevant Cloud Logging entries.
-   **Billing and pricing:** Ensure the Google Cloud project has an active
    billing account attached; active Integration Connectors connections incur
    per-node-hour charges beyond any applicable free tier (see
    [Google Cloud Pricing](https://cloud.google.com/pricing)).
-   **Operator IAM roles (read-only diagnostics):** Ensure the troubleshooting
    identity holds `roles/connectors.viewer`, `roles/logging.viewer`,
    `roles/monitoring.viewer`, `roles/secretmanager.viewer`,
    `roles/serviceusage.serviceUsageViewer`, and `roles/iam.securityReviewer`
    (for read-only `get-iam-policy` checks on projects and cross-project service
    accounts).

```bash
# Confirm active project context and project number (prefer --project over mutating gcloud config;
# ask user before running `gcloud auth login` or `gcloud config set project "PROJECT_ID"`)
gcloud config get-value project
gcloud projects describe "PROJECT_ID" --format="value(projectNumber)"

# Verify required APIs are enabled (enable missing APIs after user confirmation via:
# gcloud services enable connectors.googleapis.com secretmanager.googleapis.com --project="PROJECT_ID")
gcloud services list --enabled --project="PROJECT_ID" \
  --filter="config.name:(connectors.googleapis.com OR secretmanager.googleapis.com)"
```

## Symptom-to-Diagnosis Triage Matrix

Symptom / Error                                                                                                         | Primary Layer                                                      | Go To
----------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ | -----
`ConnectionStatus.state` is `ERROR` with `401`, `403`, `invalid_grant`, `AccessDenied`, or Secret Manager IAM error     | Connection → Backend Auth or Secret Manager IAM                    | [Step 2](#step-2-diagnose-connection-auth-secret-manager-and-cross-project-iam) and [Auth and IAM](references/auth-and-iam.md)
`ConnectionStatus.state` is `AUTHORIZATION_REQUIRED`                                                                    | OAuth 2.0 consent flow incomplete or refresh token expired/revoked | [Step 2](#step-2-diagnose-connection-auth-secret-manager-and-cross-project-iam) and [OAuth 2.0 Flows](references/auth-and-iam.md#hop-2-oauth-20-flows-and-authorization_required)
`ConnectionStatus.state` is `ACTIVE`, but caller / Connectors task gets `403 PERMISSION_DENIED`                         | Caller → Connection IAM (`roles/connectors.invoker`) or VPC Service Controls | [Step 2](#step-2-diagnose-connection-auth-secret-manager-and-cross-project-iam) and [Auth and IAM](references/auth-and-iam.md#hop-1-caller-to-connection-iam)
`ConnectionStatus.state` is `INACTIVE`                                                                                  | Connection is suspended (`suspended: true`)                        | [Step 1](#step-1-inspect-connection-state-and-metadata-viewfull) and [Suspending Connections](references/scaling-logging-and-billing.md#idle-connection-node-billing-and-suspending-connections)
Task fails with missing entity/action, or `connectionSchemaMetadata.state` is `REFRESH_SCHEMA_METADATA_FAILED`          | Schema Discovery or v1 vs. v2 API filter misuse                    | [Step 3](#step-3-diagnose-schema-discovery-and-runtime-v2-entities-and-actions) and [Schema and Eventing](references/schema-and-eventing.md)
Connector Event trigger stops firing; `eventingRuntimeData.status.state` is `ERROR` or `INGRESS_ENDPOINT_REQUIRED`      | Eventing Subscription / Dead-Letter / Ingress                      | [Step 4](#step-4-diagnose-eventing-subscriptions) and [Schema and Eventing](references/schema-and-eventing.md#troubleshooting-eventing-subscriptions)
Intermittent `429 Too Many Requests` / `RESOURCE_EXHAUSTED` or unexpected billing on idle connections                   | Node Scaling (`nodeConfig.minNodeCount` / `maxNodeCount`)          | [Step 5](#step-5-diagnose-http-429-throttling-node-scaling-and-idle-billing) and [Scaling, Logging, and Billing](references/scaling-logging-and-billing.md)
Socket error `[10001]`–`[10005]`, `UnknownHostException`, `UnresolvedAddressException`, or Private Service Connect `PENDING` | Network Transport, Private Service Connect, Load Balancer, or Cloud DNS      | Hand off to `integration-connectors-network-troubleshooting`

## Diagnostic Decision Flow

### Step 1: Inspect Connection State and Metadata (`view=FULL`)

Always pass `view=FULL` on `connections.get` so the response includes full
runtime and entitlement metadata (`serviceDirectory` across all deployment
models, `subscriptionType`, `billingConfig`, `connectorVersionLaunchStage`,
`connectorVersionInfraConfig`, and `imageLocation`) alongside `status`,
`authConfig`, `configVariables`, `nodeConfig`, `logConfig`, and
`eventingRuntimeData.status`.

When inspecting connector version schemas (`connectorVersions.get`), always use
`locations/global` and either omit `view` or pass
`?view=CONNECTOR_VERSION_VIEW_FULL` (do **not** pass `?view=FULL` on
`connectorVersions.get`, which returns HTTP `400 INVALID_ARGUMENT`):

```bash
# 1. Inspect connection state, authConfig, nodeConfig, logConfig, and deployment metadata
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME?view=FULL"

# 2. Inspect connector version supported auth types and config variables (locations/global)
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/global/providers/PROVIDER/connectors/CONNECTOR/versions/VERSION?view=CONNECTOR_VERSION_VIEW_FULL"
```

Inspect these fields in the JSON response:

1.  **`status.state` and `status.status` / `status.description`:**
    -   `ACTIVE`: Control plane and initial health checks succeeded. Proceed to
        runtime v2 probes (Step 3) or caller IAM checks (Step 2).
    -   `ERROR`: Read `status.status` and `status.description` for the backend
        or provisioning failure reason. If it contains socket codes
        `[10001]`–`[10005]`, `UnknownHostException`,
        `UnresolvedAddressException`, or Private Service Connect errors, switch
        to `integration-connectors-network-troubleshooting`.
    -   `AUTHORIZATION_REQUIRED`: OAuth 2.0 3-legged consent has not been
        completed or the refresh token was revoked. Complete **Authorize** in
        the Cloud console
        (`https://console.cloud.google.com/connectors/connections`).
    -   `INACTIVE` (or `"suspended": true`): The connection is paused. Resume by
        patching `{"suspended": false}` with `updateMask=suspended` after user
        confirmation.
    -   `CREATING` / `UPDATING`: Inspect recent operations by filtering
        `metadata.target` with the full resource path (matching whichever
        project identifier—ID or number—is in the URL), filtering active
        operations (`filter=done%3Dfalse`), or polling a specific operation:

        ```bash
        curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
          "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/operations?filter=metadata.target%3D%22projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME%22"

        curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
          "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/operations/OPERATION_ID"
        ```
2.  **`serviceAccount`:** The IAM service account identity the connection uses
    when accessing Google Cloud backends (BigQuery, Cloud Storage, Pub/Sub,
    Spanner, Cloud SQL IAM auth).
3.  **`serviceDirectory`:** Contains the Google-managed Tenant Project ID
    (`projects/CONNECTOR_TENANT_PROJECT/locations/...`), needed when
    allowlisting Private Service Connect consumer projects.
4.  **`logConfig.enabled` and `logConfig.level`:** Connector Cloud Logging is
    **disabled by default**. If `false`, no
    `connectors.googleapis.com/Connection` logs are emitted.

### Step 2: Diagnose Connection Auth, Secret Manager, and Cross-Project IAM

Separate **Hop 1 (Caller → Connection)** from **Hop 2 (Connection → Backend)**.
Read [Auth and IAM](references/auth-and-iam.md) for the full IAM queries, OAuth
flows, and remediation commands.

1.  **Hop 1 — Caller IAM (`status.state` is `ACTIVE`, caller gets HTTP 403):**
    Verify the caller principal (Application Integration `runAsServiceAccount`
    or default
    `service-INTEGRATION_PROJECT_NUMBER@gcp-sa-integrations.iam.gserviceaccount.com`,
    or ADK/REST SA) holds `roles/connectors.invoker` (or
    `roles/connectors.admin`) in the connection's project.
2.  **Hop 2 — Secret Manager Access:** The connection's `serviceAccount` must
    hold **both** `roles/secretmanager.viewer` and
    `roles/secretmanager.secretAccessor` on every referenced secret, and the
    secret version must be `ENABLED` with no trailing `\n`. After rotating a
    pinned secret version, patch the connection (`connections.patch` after user
    confirmation) to reload.
3.  **Hop 2 — Connection Service Account Permissions (`actAs` &
    Cross-Project):** The caller creating or updating a connection must hold
    `iam.serviceAccounts.actAs` (`roles/iam.serviceAccountUser`) on the
    connection's `serviceAccount` (`SERVICE_ACCOUNT_PERMISSION_DENIED` if
    missing). If that `serviceAccount` belongs to another project
    (`SA_PROJECT_ID`),
    `service-CONNECTION_PROJECT_NUMBER@gcp-sa-connectors.iam.gserviceaccount.com`
    must also hold `roles/iam.serviceAccountTokenCreator` on that service
    account.
4.  **Dynamic Auth Override (`authOverrideEnabled`):** Must be `true` on the
    connection for runtime per-request credential overrides.
5.  **VPC Service Controls (`VPC_SERVICE_CONTROLS` / `status.code=7`):** Query
    `VpcServiceControlAuditMetadata` audit logs (exact query in
    [VPC Service Controls](references/auth-and-iam.md#vpc-service-controls-perimeter-violations))
    for blocked `connectors.googleapis.com` or `secretmanager.googleapis.com`
    ingress/egress violations.

### Step 3: Diagnose Schema Discovery and Runtime v2 Entities and Actions

When `status.state` is `ACTIVE` but tasks fail with missing entities/actions,
schema load timeouts, or runtime payload errors, read
[Schema and Eventing](references/schema-and-eventing.md) for exact REST probes,
schema refresh commands, and quota/payload limit tables.

-   **Do NOT rely on `v2` `:checkStatus` or `:checkReadiness` as default
    probes:** `v2/...:checkStatus` and `:checkReadiness` may not be supported
    for every connector or deployment model; fall back to
    `v1/.../connections/CONNECTION_NAME?view=FULL`, `operations`, runtime `v2`
    `entityTypes`/`actions`, and `connectors.googleapis.com/Connection` Cloud
    Logging for primary health diagnostics.
-   **Why v1 `:listEntityTypes` and `:listActions` fail:** Both v1 endpoints
    require a `filter` parameter and reject wildcards (`400 INVALID_ARGUMENT`).
    Always list discovered entities and actions using runtime **v2**
    `GET .../v2/.../entityTypes` and `GET .../v2/.../actions` (and inspect
    `GET .../v1/.../connectionSchemaMetadata` for `state` and `errorMessage`).
-   **`REFRESH_SCHEMA_METADATA_FAILED`:** Check `errorMessage` for missing
    backend catalog permissions (`INFORMATION_SCHEMA` / system tables) or
    oversized catalog timeouts; after fixing permissions, run
    `POST .../connectionSchemaMetadata:refresh` (requires user confirmation).

### Step 4: Diagnose Eventing Subscriptions

For Connector Event triggers, inspect `eventingRuntimeData.status.state` (and
`eventingRuntimeData.status.description`) from `connections.get?view=FULL` and
list `GET .../connections/CONNECTION_NAME/eventSubscriptions`. See
[Troubleshooting Eventing Subscriptions](references/schema-and-eventing.md#troubleshooting-eventing-subscriptions)
for exact commands and state remediation (`ERROR` → verify dead-letter Pub/Sub
`roles/pubsub.publisher` and run `:repairEventing` after confirmation;
`INGRESS_ENDPOINT_REQUIRED` → configure the webhook ingress endpoint).

### Step 5: Diagnose HTTP 429 Throttling, Node Scaling, and Idle Billing

Read [Scaling, Logging, and Billing](references/scaling-logging-and-billing.md)
for node sizing calculations, `connections.patch` snippets, and cost controls.

1.  **HTTP 429 / Node Exhaustion:** Connections scale between
    `nodeConfig.minNodeCount` (commonly `2`) and `nodeConfig.maxNodeCount` (up
    to `50` default / `100` max Pay-As-You-Go). Disambiguate connector node
    saturation from downstream rate limits via `connection/nodes` and
    `connection/response_count` (`connector_fault`), then raise `nodeConfig`
    (after confirmation) and add `EXPONENTIAL_BACKOFF` task retries.
2.  **Unexpected Node Billing on Idle Connections:** Active connections retain
    their configured resident nodes (`nodeConfig.minNodeCount`) and are billed
    per node-hour beyond any applicable free tier (see
    [Integration Connectors pricing](https://cloud.google.com/application-integration/pricing))
    even at zero QPS. To stop node charges without deleting the connection,
    suspend it (`"suspended": true` via `PATCH ...?updateMask=suspended` after
    user confirmation); suspended connections show `INACTIVE` and are not
    billed.

### Step 6: Inspect Cloud Logging and Cloud Monitoring

Connector logs emit under `resource.type="connectors.googleapis.com/Connection"`
only when `logConfig.enabled` is `true`. See
[Enabling and Querying Connection Logs](references/scaling-logging-and-billing.md#enabling-and-querying-connection-logs-logconfig)
and
[Cloud Monitoring Metrics](references/scaling-logging-and-billing.md#cloud-monitoring-metrics-connectorsgoogleapiscomconnection)
for `logConfig` enablement, error log queries, dual snake_case/camelCase trace
ID filtering (`jsonPayload.integration_connectors_trace_id` OR
`jsonPayload.integrationConnectorsTraceId` with format
`EXECUTIONID_TASKID_ATTEMPTNUMBER`), and Monitoring metrics.

## Post-Fix Verification (Validate → Fix → Verify)

After any confirmed remediation (`connections.patch`, `:refresh`,
`:repairEventing`, or IAM binding update):

1.  Poll the returned long-running operation until `"done": true` and verify
    `"error"` is absent:

    ```bash
    curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
      "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/operations/OPERATION_ID"
    ```
2.  Re-run `connections.get?view=FULL` to confirm `status.state` is `ACTIVE`
    (or `INACTIVE` if intentionally suspended) and check runtime v2
    `entityTypes` / `actions` or `connectors.googleapis.com/Connection` logs to
    confirm the error is resolved.

## Escalate to Cloud Customer Care

If all configuration, IAM, schema, node, and post-fix verification checks pass
and the connection remains stuck in `CREATING`, `UPDATING`, or `ERROR` with an
internal failure, collect the evidence bundle in
[Escalate to Cloud Customer Care](references/scaling-logging-and-billing.md#escalate-to-cloud-customer-care),
redact all secrets, and have the user file a case at
[Cloud Customer Care](https://cloud.google.com/support).

## Reference Files

-   [Usage Attribution](references/attribution.md): Mandatory
    `CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` and `User-Agent` rules for terminal
    commands.
-   [Auth and IAM](references/auth-and-iam.md): Caller IAM vs. connection
    backend auth, Secret Manager IAM (`viewer` + `secretAccessor`), OAuth 2.0
    flows, cross-project service accounts, `authOverrideEnabled`, and VPC
    Service Controls.
-   [Schema and Eventing](references/schema-and-eventing.md):
    `connectionSchemaMetadata` states, v1 vs. v2 entity/action listing,
    `:refresh`, `eventingRuntimeData.status`, `:repairEventing`, and
    payload/timeout limits.
-   [Scaling, Logging, and Billing](references/scaling-logging-and-billing.md):
    `nodeConfig` sizing, HTTP 429 mitigation, suspending connections to stop
    idle node billing, enabling `logConfig`, Cloud Monitoring metrics, and Cloud
    Customer Care escalation template.
