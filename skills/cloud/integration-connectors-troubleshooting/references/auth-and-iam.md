# Authentication, IAM, Secret Manager, and VPC Service Controls

Use this reference to separate **Hop 1 (Caller → Connection)** from **Hop 2
(Connection → Target Backend)** when a connection is stuck in `ERROR` or
`AUTHORIZATION_REQUIRED`, or when callers receive HTTP `401` /
`403 PERMISSION_DENIED`.

-   [Two-Hop Authentication Model](#two-hop-authentication-model)
-   [Hop 1: Caller-to-Connection IAM](#hop-1-caller-to-connection-iam)
-   [Hop 2: Secret Manager Credentials and Rotation](#hop-2-secret-manager-credentials-and-rotation)
-   [Hop 2: OAuth 2.0 Flows and `AUTHORIZATION_REQUIRED`](#hop-2-oauth-20-flows-and-authorization_required)
-   [Hop 2: Connection Service Account and Cross-Project Impersonation](#hop-2-connection-service-account-and-cross-project-impersonation)
-   [Dynamic Authentication Override (`authOverrideEnabled`)](#dynamic-authentication-override-authoverrideenabled)
-   [VPC Service Controls Perimeter Violations](#vpc-service-controls-perimeter-violations)

## Two-Hop Authentication Model

Integration Connectors evaluates two separate identity boundaries on every
request:

Hop                              | Principal                                                                                                                                                           | Target                                                  | Required Roles / Credentials                                                                                                                                                | Symptom When Broken
-------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------
**Hop 1: Caller → Connection**   | Application Integration `runAsServiceAccount` (or default `service-INTEGRATION_PROJECT_NUMBER@gcp-sa-integrations.iam.gserviceaccount.com`), ADK SA, or REST caller | `connectors.googleapis.com` in the connection's project | `roles/connectors.invoker` (data plane) or `roles/connectors.admin` (full access) in the connection's project                                                               | Connection `status.state` is `ACTIVE`, but caller gets HTTP `403 PERMISSION_DENIED`
**Hop 2: Connection → Backend**  | Connection's `authConfig` (Secret Manager secret, OAuth token) and connection's `serviceAccount`                                                                    | Target database, SaaS API, or Google Cloud service      | Both `roles/secretmanager.viewer` and `roles/secretmanager.secretAccessor` on Secret Manager secrets + valid backend credentials / Google Cloud IAM roles on target resource | `ConnectionStatus.state` is `ERROR` or `AUTHORIZATION_REQUIRED`, runtime v2 `entityTypes` / `actions` probes fail with backend auth errors, or `connectors.googleapis.com/Connection` Cloud Logging reports auth failures

## Hop 1: Caller-to-Connection IAM

When `connections.get?view=FULL` shows `"state": "ACTIVE"` and runtime v2
`entityTypes` / `actions` probes succeed for an admin (with no backend auth
errors in `connectors.googleapis.com/Connection` Cloud Logging), yet an
Application Integration Connectors task or external caller fails with
`403 PERMISSION_DENIED`:

1.  **Identify the caller identity:**
    -   For an Application Integration workflow: check `runAsServiceAccount` on
        the `IntegrationVersion`. If unset, the caller is the Application
        Integration service agent
        (`service-INTEGRATION_PROJECT_NUMBER@gcp-sa-integrations.iam.gserviceaccount.com`).
    -   For Gemini platform / ADK (`ApplicationIntegrationToolset`): check the
        agent's runtime service account.
2.  **Verify IAM bindings in the connection's project
    (`CONNECTION_PROJECT_ID`):**

    ```bash
    gcloud projects get-iam-policy "CONNECTION_PROJECT_ID" \
      --flatten="bindings[].members" \
      --filter="bindings.role:(roles/connectors.invoker OR roles/connectors.admin OR roles/connectors.viewer)" \
      --format="table(bindings.role,bindings.members)"
    ```
3.  **Remediate (requires user confirmation):** Grant `roles/connectors.invoker`
    to the caller service account on `CONNECTION_PROJECT_ID`:

    ```bash
    gcloud projects add-iam-policy-binding "CONNECTION_PROJECT_ID" \
      --member="serviceAccount:CALLER_SA_EMAIL" \
      --role="roles/connectors.invoker"
    ```

## Hop 2: Secret Manager Credentials and Rotation

When `authConfig` or `configVariables` references a Secret Manager secret
(`projects/SECRET_PROJECT_ID/secrets/SECRET_ID/versions/VERSION`):

1.  **Verify the connection's `serviceAccount` holds both
    `roles/secretmanager.viewer` and `roles/secretmanager.secretAccessor`:**
    Per the Integration Connectors connector prerequisites, grant both
    `roles/secretmanager.viewer` and `roles/secretmanager.secretAccessor` on the
    secret to the connection's `serviceAccount` (do **not** over-grant
    `secretAccessor` on your secrets to the Google-managed service agent
    `gcp-sa-connectors`):

    ```bash
    # Read-only: inspect secret IAM policy and version states
    gcloud secrets get-iam-policy "SECRET_ID" --project="SECRET_PROJECT_ID"
    gcloud secrets versions list "SECRET_ID" --project="SECRET_PROJECT_ID"
    ```
2.  **Check secret version state and trailing newline characters:**

    -   Ensure the referenced version (for example `1` or `latest`) is in
        `ENABLED` state (`DESTROYED` or `DISABLED` versions cause connection
        `ERROR`).
    -   Verify the secret payload was not created with a trailing newline
        (`echo "password"` appends `\n`; use `printf "%s" "password"` when
        adding secret versions).
3.  **Reloading after secret rotation:**

    -   If the connection points to a pinned version number (such as
        `versions/1`) and a new version (`versions/2`) was added, or if runtime
        nodes cached the previous secret value, patch the connection
        (`connections.patch` with `updateMask=authConfig` or
        `updateMask=configVariables` after user confirmation) to point to the
        new version so the connection reloads the credential.

## Hop 2: OAuth 2.0 Flows and `AUTHORIZATION_REQUIRED`

1.  **3-Legged OAuth (`OAUTH2_AUTH_CODE_FLOW`):**
    -   After creating or updating an OAuth connection via REST or Terraform,
        `status.state` starts in `AUTHORIZATION_REQUIRED` until a user completes
        the interactive consent redirect in the Google Cloud console
        (`https://console.cloud.google.com/connectors/connections`).
    -   Verify that the OAuth redirect URI configured in the third-party SaaS
        provider (such as Salesforce, HubSpot, ServiceNow, or Jira) exactly
        matches the callback URI shown in the connection's console settings.
2.  **Refresh Token Expiry or Revocation:**
    -   If a previously `ACTIVE` OAuth connection transitions to
        `AUTHORIZATION_REQUIRED` or `ERROR` (`invalid_grant`), the SaaS refresh
        token was revoked, expired due to inactivity or password reset, or the
        OAuth client secret changed. Re-authorize in the Cloud console after
        verifying the client secret in Secret Manager.
3.  **2-Legged OAuth (`OAUTH2_CLIENT_CREDENTIALS` / `OAUTH2_JWT_BEARER`):**
    -   Does not require interactive console login. Verify the token endpoint
        URL, client ID, client secret version, scopes, and (for JWT Bearer) the
        private key secret and subject claim.

## Hop 2: Connection Service Account and Cross-Project Impersonation

When a connection targets a Google Cloud service (BigQuery, Cloud Storage,
Pub/Sub, Spanner, Cloud SQL with IAM auth) or uses a custom `serviceAccount`:

1.  **Caller `iam.serviceAccounts.actAs` permission
    (`SERVICE_ACCOUNT_PERMISSION_DENIED`):** Regardless of authentication
    type, the principal calling create or update on a connection (via console,
    REST, or Terraform) must hold `iam.serviceAccounts.actAs`
    (`roles/iam.serviceAccountUser`) on the connection's `serviceAccount`.
    Without it, create/update fails with `FAILED_PRECONDITION`
    (`SERVICE_ACCOUNT_PERMISSION_DENIED`).
2.  **Target resource permissions:** Verify the connection's `serviceAccount`
    holds the required downstream role (for example `roles/bigquery.dataEditor`
    and `roles/bigquery.jobUser` for BigQuery, or `roles/cloudsql.client` and
    `roles/cloudsql.instanceUser` for Cloud SQL).
3.  **Cross-project service account on a connection:** If the `serviceAccount`
    configured on the connection lives in a different Google Cloud project
    (`SA_PROJECT_ID`) than the connection (`CONNECTION_PROJECT_ID`), the
    Integration Connectors service agent from `CONNECTION_PROJECT_ID` must also
    hold `roles/iam.serviceAccountTokenCreator` on that service account in
    `SA_PROJECT_ID` (in addition to the caller holding
    `roles/iam.serviceAccountUser` above):

    ```bash
    # Read-only: check IAM policy on the cross-project service account
    gcloud iam service-accounts get-iam-policy "CONN_SA@SA_PROJECT_ID.iam.gserviceaccount.com" \
      --project="SA_PROJECT_ID"

    # Remediation (requires user confirmation):
    gcloud iam service-accounts add-iam-policy-binding "CONN_SA@SA_PROJECT_ID.iam.gserviceaccount.com" \
      --project="SA_PROJECT_ID" \
      --member="serviceAccount:service-CONNECTION_PROJECT_NUMBER@gcp-sa-connectors.iam.gserviceaccount.com" \
      --role="roles/iam.serviceAccountTokenCreator"
    ```

## Dynamic Authentication Override (`authOverrideEnabled`)

If an Application Integration task or REST caller passes runtime credential
overrides per execution:

-   Check `"authOverrideEnabled"` on `connections.get?view=FULL`.
-   If `authOverrideEnabled` is `false` or omitted, runtime auth overrides are
    rejected. Enable it via
    `PATCH .../connections/CONNECTION_NAME?updateMask=authOverrideEnabled` with
    `{"authOverrideEnabled": true}` (after user confirmation).

## VPC Service Controls Perimeter Violations

If `connections.get` or Cloud Audit Logs report `VPC_SERVICE_CONTROLS`
(`status.code=7`):

1.  Query Cloud Audit Logs for the exact `VpcServiceControlAuditMetadata`
    violation:

    ```bash
    gcloud logging read \
      'protoPayload.status.code=7 AND protoPayload.metadata.@type="type.googleapis.com/google.cloud.audit.VpcServiceControlAuditMetadata"' \
      --project="PROJECT_ID" --limit=10 --format=json
    ```
2.  Inspect `protoPayload.metadata.ingressViolations` and
    `protoPayload.metadata.egressViolations` to identify the blocked service
    (`connectors.googleapis.com` or `secretmanager.googleapis.com`), the
    source/target project (including the connection's Google-managed tenant
    project from `serviceDirectory` or a cross-project Secret Manager project),
    and the principal, then add the corresponding ingress/egress rule in Access
    Context Manager after user confirmation.
