# Cloud Run IAM & Security

Cloud Run uses Identity and Access Management (IAM) to secure your resources
and control who can deploy or invoke them.

## Table of Contents

-   [Predefined IAM Roles](#predefined-iam-roles) (L17)
-   [Service Identities and Best Practices](#service-identities-and-best-practices) (L35)
-   [Authenticated (OIDC) Invocation](#authenticated-oidc-invocation) (L71)
-   [Public Access](#public-access) (L111)
-   [Direct Identity-Aware Proxy (IAP)](#direct-identity-aware-proxy-iap) (L134)
-   [Put an API gateway in front of a service](#put-an-api-gateway-in-front-of-a-service) (L197)
-   [Security Controls](#security-controls) (L226)
-   [Container Security Best Practices](#container-security-best-practices) (L239)

## Predefined IAM Roles

| Predefined Role | Usage |
| :--- | :--- |
| `roles/run.admin` | Full control over all Cloud Run resources, including setting IAM policies (required to set or change `--[no-]invoker-iam-check`, `invoker_iam_disabled`, or `--iap`). |
| `roles/run.developer` | Read and write access to Cloud Run resources; cannot set IAM policies (cannot set or change `--[no-]invoker-iam-check`, `invoker_iam_disabled`, or `--iap`). |
| `roles/run.viewer` | Read-only access to Cloud Run resources, including IAM policies. |
| `roles/run.invoker` | Invoke Cloud Run services and instances, and execute Cloud Run jobs. |
| `roles/run.sourceDeveloper` | Deploy and manage Cloud Run resources from source code (`--source`). |
| `roles/run.builder` | Build Cloud Run functions and source-deployed services (granted to the Cloud Build service account). |
| `roles/run.jobsExecutor` | Execute and cancel Cloud Run jobs. |
| `roles/run.jobsExecutorWithOverrides` | Execute and cancel Cloud Run jobs with runtime overrides. |
| `roles/run.serviceAgent` | Grants the Cloud Run service agent access to managed resources. |
| `roles/iam.serviceAccountUser` | Required (`iam.serviceAccounts.actAs`) on the runtime service identity for every deployment, including the default Compute Engine service account. |
| `roles/serviceusage.serviceUsageConsumer` | Inspect service states/operations and consume quota/billing on the project. |
| `roles/artifactregistry.reader` | Pull container images from Artifact Registry. |
| `roles/iap.httpsResourceAccessor` | Access HTTPS Cloud Run services protected by Identity-Aware Proxy (IAP). |

## Service Identities and Best Practices

Cloud Run resources run as a specific service account (the **service
identity**). For **every** deployment—whether using a custom user-managed
service account or the default Compute Engine service account—Cloud Run checks
`iam.serviceAccounts.actAs`, so the deploying principal must have
`roles/iam.serviceAccountUser` on the runtime service identity.

-   **User-managed service account (recommended):** Create a dedicated service
    account per workload with only the minimal IAM roles it needs
    (`SERVICE_ACCOUNT_NAME@PROJECT_ID.iam.gserviceaccount.com`).
-   **Compute Engine default service account:** Used automatically if you do
    not specify `--service-account`
    (`PROJECT_NUMBER-compute@developer.gserviceaccount.com`).

### Best Practices

-   Enforce the `iam.automaticIamGrantsForDefaultServiceAccounts` organization
    policy constraint so the default service account is not automatically
    granted `roles/editor` (enforced by default for organizations created after
    May 3, 2024).
-   Grant the service identity only the roles it needs on target Google Cloud
    resources (for example, `roles/cloudsql.client` or
    `roles/secretmanager.secretAccessor`).
-   **Never use `GOOGLE_APPLICATION_CREDENTIALS` or JSON service account keys
    on Cloud Run:** If your Cloud Run service, job, or worker pool uses service
    identity to authenticate to Google Cloud APIs, never set
    `GOOGLE_APPLICATION_CREDENTIALS` as an environment variable or mount a JSON
    key file. Configure a user-managed service account instead—Google Cloud
    client libraries use Application Default Credentials (ADC) automatically via
    the instance metadata server
    (`http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token`
    for OAuth 2.0 tokens and `.../identity?audience=AUDIENCE` for OIDC ID
    tokens, with header `Metadata-Flavor: Google`). See
    [Service identity](https://docs.cloud.google.com/run/docs/securing/service-identity.md.txt).

## Authenticated (OIDC) Invocation

By default, Cloud Run enforces the Invoker IAM check (`--invoker-iam-check`)
and rejects unauthenticated requests with `HTTP 403`.

1.  Deploy a private service (or explicitly enforce the check):

    ```bash
    gcloud run deploy my-private-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
        --invoker-iam-check \
        --quiet
    ```

2.  Grant `roles/run.invoker` to calling users or service accounts, then invoke
    using an OIDC identity token:

    ```bash
    SERVICE_URL=$(gcloud run services describe my-private-service \
        --region europe-west1 --format="value(status.url)" --quiet)
    curl -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$SERVICE_URL"
    ```

    For service-to-service calls from another Cloud Run service, fetch an OIDC
    token from the metadata server (`.../identity?audience=TARGET_SERVICE_URL`).

> **Locking down a legacy `allUsers` service:** Redeploying an existing service
> with `--invoker-iam-check` alone leaves any existing `allUsers` IAM policy
> binding intact (keeping it publicly accessible). Remove the legacy binding
> explicitly (or pass `--no-allow-unauthenticated`):
>
> ```bash
> gcloud run services remove-iam-policy-binding SERVICE_NAME \
>     --member=allUsers \
>     --role=roles/run.invoker \
>     --region=europe-west1 \
>     --quiet
> ```

## Public Access

To make a Cloud Run service publicly accessible, **disable the Cloud Run
Invoker IAM check (recommended)**:

-   **CLI:**

    ```bash
    gcloud run deploy my-public-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
        --no-invoker-iam-check \
        --quiet
    ```

-   **Terraform:** Set `invoker_iam_disabled = true` on
    `google_cloud_run_v2_service` (see [IaC Usage](iac-usage.md)).

Disabling the Invoker IAM check avoids Domain Restricted Sharing organization
policy conflicts with `allUsers` IAM bindings. Alternatively, you can bind
`roles/run.invoker` to `allUsers` (legacy IAM-binding approach). See
[Managing access](https://docs.cloud.google.com/run/docs/securing/managing-access.md.txt).

## Direct Identity-Aware Proxy (IAP)

Enabling IAP directly on Cloud Run secures all ingress paths—including the
default `.run.app` URL and load balancers—with identity-aware access control
(inside-org, outside-org, or no-org projects).

1.  Enable the IAP and Cloud Resource Manager APIs (both are required for
    `gcloud iap web` policy commands):

    ```bash
    gcloud services enable iap.googleapis.com cloudresourcemanager.googleapis.com --quiet
    ```

2.  Deploy the service with `--invoker-iam-check` and `--iap`:

    ```bash
    gcloud run deploy SERVICE_NAME \
        --region europe-west1 \
        --image IMAGE_URL \
        --invoker-iam-check \
        --iap \
        --quiet
    ```

    Modern `gcloud` automatically grants `roles/run.invoker` to the IAP service
    agent (`service-PROJECT_NUMBER@gcp-sa-iap.iam.gserviceaccount.com`). For
    older SDKs or Terraform, bind it explicitly:

    ```bash
    gcloud run services add-iam-policy-binding SERVICE_NAME \
        --region europe-west1 \
        --member=serviceAccount:service-PROJECT_NUMBER@gcp-sa-iap.iam.gserviceaccount.com \
        --role=roles/run.invoker \
        --quiet
    ```

3.  Grant authorized users or groups `roles/iap.httpsResourceAccessor`
    (requires `roles/iap.admin`):

    ```bash
    gcloud iap web add-iam-policy-binding \
        --member=user:user@example.com \
        --role=roles/iap.httpsResourceAccessor \
        --region=europe-west1 \
        --resource-type=cloud-run \
        --service=SERVICE_NAME \
        --quiet
    ```

### Important Direct IAP Caveats

-   **Projects outside an organization:** OAuth clients cannot be created
    programmatically in no-org projects; enable IAP the first time in the Cloud
    Console (or configure a custom OAuth client via `gcloud iap settings set`),
    then manage access via CLI/Terraform.
-   **Load balancer + IAP:** Do not enable IAP on both a Cloud Load Balancer
    and the Cloud Run service simultaneously.
-   **Pub/Sub and IAM-authenticated callers:** Cloud Run evaluates IAP before
    IAM checks on the IAP service account and replaces the caller identity, so
    callers like Pub/Sub push subscriptions that rely on their own IAM
    authentication might fail. See
    [Configure IAP for Cloud Run](https://docs.cloud.google.com/run/docs/securing/identity-aware-proxy-cloud-run.md.txt).

## Put an API gateway in front of a service

For API keys, per-project quotas, JWTs from a third-party issuer (such as
Firebase or Auth0), or MCP tools for a REST API (Preview), use
[API Gateway](https://docs.cloud.google.com/api-gateway/docs/get-started-cloud-run.md.txt).
For Google accounts and service accounts, use the invoker IAM check
([Authenticated (OIDC) Invocation](#authenticated-oidc-invocation)) or
[Direct IAP](#direct-identity-aware-proxy-iap) instead.

For the setup steps, use these skills from
[google/skills](https://github.com/google/skills):

-   `api-gateway-openapi-spec-authoring`: write the OpenAPI spec.
-   `api-gateway-backend-security-and-rate-limiting`: add auth and quotas,
    and lock down the service.
-   `api-gateway-mcp-server`: expose the API as MCP tools.
-   `api-gateway-troubleshooting`: fix gateway errors.

Name these skills in your answer. If they are not installed, give the user
this command to install them, and do not install them yourself:

```bash
npx skills add google/skills \
    --skill api-gateway-openapi-spec-authoring \
    --skill api-gateway-backend-security-and-rate-limiting \
    --skill api-gateway-mcp-server \
    --skill api-gateway-troubleshooting
```

## Security Controls

-   **Ingress Settings:** Control whether your service is reachable from the
    internet (`all`), only from within the VPC (`internal`), or via a load
    balancer (`internal-and-cloud-load-balancing`).
-   **VPC Egress:** Use Direct VPC egress (recommended) or a Serverless VPC
    Access connector to reach private VPC resources.
-   **Binary Authorization:** Enforce that only trusted, attested container
    images can be deployed.
-   **Secrets Management:** Use Secret Manager (`--set-secrets`) to pass
    sensitive values as environment variables or mounted files rather than
    hardcoding them.

## Container Security Best Practices

-   **Build minimal container images:** Start from lean base images (such as
    distroless, Alpine, or scratch) and use multi-stage builds to keep runtime
    containers minimal.
-   **Run as a non-root user:** Configure your `Dockerfile` to run as a
    non-root user to limit privilege escalation if the container is compromised.
-   **Keep base images updated:** Use actively maintained base images (Google
    base images or Docker Official Images) and rebuild/redeploy regularly—or
    enable `--automatic-updates` for buildpack base images.
-   **Enable vulnerability scanning:** Turn on Artifact Registry vulnerability
    scanning to continuously detect CVEs in container images.
-   **Implement deterministic builds:** Pin base image digests and dependency
    versions for reproducible builds.
-   **Control Preview features:** Restrict Preview feature usage with custom
    organization policies if required by compliance.
