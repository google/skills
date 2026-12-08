# Schema Discovery, Runtime v2 Readiness, Eventing, and Task Limits

Use this reference when a connection is `ACTIVE` in the control plane
(`connections.get`), but schema discovery fails
(`REFRESH_SCHEMA_METADATA_FAILED`), entities or actions are missing, runtime
requests fail, or Connector Event triggers stop delivering events.

-   [Schema Metadata States and Discovery Probes](#schema-metadata-states-and-discovery-probes)
-   [Why v1 `:listEntityTypes` and `:listActions` Fail Without `filter`](#why-v1-listentitytypes-and-listactions-fail-without-filter)
-   [Runtime Health Verification Notes (`v1` vs `v2`)](#runtime-health-verification-notes-v1-vs-v2)
-   [Refreshing Schema Metadata (`:refresh`)](#refreshing-schema-metadata-refresh)
-   [Troubleshooting Eventing Subscriptions](#troubleshooting-eventing-subscriptions)
-   [Integration Connectors Quotas and Payload Limits](#integration-connectors-quotas-and-payload-limits)

## Schema Metadata States and Discovery Probes

Every connection maintains a `connectionSchemaMetadata` resource describing
discovered backend tables/objects (`entityTypes`) and operations (`actions`).

```bash
# Inspect schema discovery state and any errorMessage (read-only, no filter)
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/connectionSchemaMetadata"
```

`ConnectionSchemaMetadata.state`                                       | Meaning and Action
---------------------------------------------------------------------- | ------------------
`UPDATED` / `UPDATED_SCHEMA_METADATA` / `UPDATED_FULL_SCHEMA`          | Schema metadata is up to date. Proceed to list entities/actions via runtime v2.
`REFRESHING` / `REFRESHING_SCHEMA_METADATA` / `REFRESHING_FULL_SCHEMA` | Schema discovery is currently running. Wait for completion before configuring tasks.
`REFRESH_SCHEMA_METADATA_FAILED`                                       | Schema discovery failed. Inspect `errorMessage` on the response.
`STATE_UNSPECIFIED`                                                    | Schema metadata has not been initialized or failed before recording state.

### Common Causes of `REFRESH_SCHEMA_METADATA_FAILED`

1.  **Missing catalog read permissions on the backend:** Database connectors
    query `INFORMATION_SCHEMA` / system catalogs (`ALL_OBJECTS`, `sys.tables`,
    `pg_catalog`) to list tables and columns. Ensure the database user
    configured in `authConfig` has `SELECT` / metadata read privileges on the
    target database and schema.
2.  **Oversized database catalog timeout:** If a database or ERP instance has
    tens of thousands of tables/objects across all schemas, schema discovery can
    time out. Restrict the connection's `Schema` or `Database` config variable
    to the specific schema needed, or enable asynchronous/on-demand schema
    loading if supported by the connector type.
3.  **Backend connectivity or auth failure after provisioning:** Inspect
    `connections.get?view=FULL` (`status.state`, `status.status`,
    `status.description`) and `connectors.googleapis.com/Connection` Cloud Logs
    to confirm whether the backend is reachable and credentials remain valid.

## Why v1 `:listEntityTypes` and `:listActions` Fail Without `filter`

A common pitfall when calling the control-plane v1 API is invoking:

-   GET
    `.../v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/connectionSchemaMetadata:listEntityTypes`
-   GET
    `.../v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/connectionSchemaMetadata:listActions`

In the v1 API, both `:listEntityTypes` and `:listActions` **require** a `filter`
query parameter (unfiltered requests are rejected with HTTP
`400 INVALID_ARGUMENT`, and wildcard filters are not supported).

**Best Practice:** Always list discovered entity types and actions using the
**runtime v2 API**, which requires no filter:

```bash
# List all discovered entityTypes via runtime v2 (read-only)
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v2/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/entityTypes"

# Inspect a specific entityType's fields and schema via runtime v2 (read-only)
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v2/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/entityTypes/ENTITY_TYPE_ID"

# List all discovered actions via runtime v2 (read-only)
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v2/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/actions"
```

## Runtime Health Verification Notes (`v1` vs `v2`)

Even when `v1` `connections.get?view=FULL` reports `"state": "ACTIVE"`, the
target backend may have become unreachable or credentials may have expired
after provisioning. Verify live health in this order:

1.  **Control-plane and deployment status (`v1`):** Check
    `connections.get?view=FULL` (`status.state`, `status.status`,
    `status.description`, `connectorVersionInfraConfig.deploymentModel`, and
    `imageLocation`) plus recent `operations`.
2.  **Live data-plane entity/action discovery (`v2`):** Call
    `GET .../v2/.../entityTypes` and `GET .../v2/.../actions` above to confirm
    the runtime container serves live metadata.
3.  **Connection Cloud Logging:** Query
    `resource.type="connectors.googleapis.com/Connection"` for live runtime
    authentication, HTTP, or CData socket errors (`[10001]`–`[10005]`).
4.  **Do not rely on `v2` `:checkStatus` / `:checkReadiness` as default health
    probes:** `v2/.../connections/CONNECTION_NAME:checkStatus` and
    `:checkReadiness` may not be supported for every connector; fall back to
    `v1/.../connections/CONNECTION_NAME?view=FULL`, `operations`, runtime `v2`
    `entityTypes`/`actions`, and `connectors.googleapis.com/Connection` Cloud
    Logging instead.

## Refreshing Schema Metadata (`:refresh`)

When backend tables, columns, or custom objects are added or modified in the
target system, Integration Connectors caches the existing schema until a refresh
is triggered.

After obtaining explicit user confirmation, trigger a schema refresh:

```bash
# State-changing: requires user confirmation before running
curl -X POST \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{}' \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/connectionSchemaMetadata:refresh"
```

## Troubleshooting Eventing Subscriptions

When a connection is used for Connector Event triggers in Application
Integration, inspect both `eventingRuntimeData.status` on the connection
(`connections.get?view=FULL`) and its `eventSubscriptions`:

```bash
# List all event subscriptions on CONNECTION_NAME (read-only)
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/eventSubscriptions"

# Get details of a specific event subscription (read-only)
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME/eventSubscriptions/SUBSCRIPTION_ID"
```

`eventingRuntimeData.status.state` | Cause and Remediation
---------------------------------- | ---------------------
`ACTIVE`                           | Eventing infrastructure is running. Inspect individual `eventSubscriptions` (`status.state`: `ACTIVE`, `CREATING`, `UPDATING`, `SUSPENDED`, `ERROR`) and verify the target Application Integration version is published (`ACTIVE`) and its `runAsServiceAccount` IAM binding is valid.
`ERROR`                            | Eventing setup or subscription sync failed. Check `eventingRuntimeData.status.description`. If a dead-letter Pub/Sub topic is configured, verify `service-CONNECTION_PROJECT_NUMBER@gcp-sa-connectors.iam.gserviceaccount.com` holds `roles/pubsub.publisher` on the dead-letter topic. Then run `:repairEventing` after user confirmation.
`INGRESS_ENDPOINT_REQUIRED`        | Webhook-based eventing requires an ingress endpoint URL (`eventingRuntimeData.eventsListenerEndpoint`) so the backend SaaS can push events to Integration Connectors. Configure the ingress endpoint on the connection.
`STATE_UNSPECIFIED`                | Eventing status has not been initialized yet or eventing is not enabled on the connection.

```bash
# Repair broken eventing subscriptions (state-changing; requires user confirmation)
curl -X POST \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{}' \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME:repairEventing"
```

## Integration Connectors Quotas and Payload Limits

For general provisioning quotas (such as connections per region, unique regions
per project, and maximum nodes per connection), see
[Integration Connectors limits](https://docs.cloud.google.com/integration-connectors/docs/quotas.md.txt).
The runtime payload, timeout, and pagination limits below govern task execution
troubleshooting:

Limit                                                            | Value                                                               | Source & Notes
---------------------------------------------------------------- | ------------------------------------------------------------------- | --------------
**Connectors task payload (Integration Connectors limit)**       | 10 MB                                                               | [Integration Connectors limits](https://docs.cloud.google.com/integration-connectors/docs/quotas.md.txt); max payload size supported by the Connectors task in Application Integration.
**Connectors task data size (Application Integration)**          | 8 MB                                                                | [Application Integration quotas and limits](https://docs.cloud.google.com/application-integration/docs/quotas.md.txt); max cumulative input/output variable data sent and received from connections.
**Connectors task execution timeout (Application Integration)**  | 3 minutes                                                           | [Application Integration quotas and limits](https://docs.cloud.google.com/application-integration/docs/quotas.md.txt); Connectors task timeout.
**Connectors task max response (Application Integration)**       | 20 MB                                                               | [Application Integration quotas and limits](https://docs.cloud.google.com/application-integration/docs/quotas.md.txt); add `pageSize` or `WHERE` filters to reduce response size.
**Execute Custom Query (`executeSqlQuery`) via Connectors task** | 180 seconds max timeout / 50,000 rows max                           | [Application Integration quotas and limits](https://docs.cloud.google.com/application-integration/docs/quotas.md.txt); paginate large result sets with `LIMIT` / `OFFSET` or keyset pagination.
**List entities pagination (`v2` `entities.list`)**              | Default `pageSize` 25, max `200` (connector-specific docs may differ) | Pass `pageSize` and `pageToken`.
