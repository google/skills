---
name: cloud-run-basics
metadata:
  version: "1.2.0"
  publisher: google
  category: Serverless
description: >-
  Deploys and manages Cloud Run services, jobs, worker pools, and instances.
  Use when deploying HTTP apps or functions (services), running batch or
  scheduled tasks (jobs), running continuous pull-based workers (worker pools),
  or launching standalone containers (instances). Don't use for Cloud Run
  alerting policies (use cloud-run-alert-configuration), Google Kubernetes
  Engine (GKE) clusters (use gke-basics), or Compute Engine VMs.
---

# Cloud Run Basics

Cloud Run is a fully managed application platform for running your code,
function, or container on top of Google's highly scalable infrastructure. It
abstracts away infrastructure management, providing four resource types:

1.  **Services:** Responds to HTTP requests sent to a unique and stable
    endpoint, using stateless instances that autoscale based on traffic, events,
    or functions.
2.  **Jobs:** Executes parallelizable tasks that run manually or on a schedule
    to completion.
3.  **Worker pools:** Handles continuous, non-HTTP, pull-based background
    workloads (for example, Kafka, Pub/Sub pull, or RabbitMQ consumers).
4.  **Instances:** Runs individually addressable, long-lived singleton
    containers (`gcloud beta run instances`).

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Prerequisites

1.  **Authenticate and select a project & default region** (an active billing
    account must be linked to the project, even when using the Cloud Run free
    tier; see [Cloud Locations](https://cloud.google.com/about/locations)):

    ```bash
    gcloud auth login
    gcloud auth application-default login   # Required for Google Cloud client libraries
    gcloud config set project my-project
    gcloud config set run/region europe-west1
    ```

    *Note: As of December 2026, Cloud Run instances are not available in
    `europe-west1`, `us-central1`, or `us-east1`; pass a supported region
    such as `europe-west4` for `gcloud beta run instances` commands.*

2.  **Enable required APIs** (Cloud Run Admin API and Cloud Build API):

    ```bash
    gcloud services enable run.googleapis.com cloudbuild.googleapis.com --quiet
    ```

3.  **Public access under Domain Restricted Sharing:** Use
    `--no-invoker-iam-check` (recommended) to expose a public service without
    adding an `allUsers` IAM binding. For private services, keep
    `--invoker-iam-check` (default) and see
    [Testing private services](https://docs.cloud.google.com/run/docs/triggering/https-request.md).

### Required roles

To deploy and manage Cloud Run resources, grant the deploying principal:

*   **Image deployments:** Cloud Run Developer (`roles/run.developer`) for
    standard deployments, or Cloud Run Admin (`roles/run.admin`, which includes
    `run.services.setIamPolicy`) whenever setting or changing
    `--[no-]invoker-iam-check`, `invoker_iam_disabled`, or `--iap`. Also grant
    Service Account User (`roles/iam.serviceAccountUser`) on the runtime
    service identity (including the default Compute Engine service account),
    Service Usage Consumer (`roles/serviceusage.serviceUsageConsumer`),
    Artifact Registry Reader (`roles/artifactregistry.reader`), and Logs Viewer
    (`roles/logging.viewer`).
*   **Source deployments (`--source`):** Also grant Cloud Run Source Developer
    (`roles/run.sourceDeveloper`) to the deploying principal and Cloud Run
    Builder (`roles/run.builder`) to the Cloud Build service account (by
    default, the Compute Engine default service account):

```bash
gcloud projects add-iam-policy-binding my-project \
    --member=serviceAccount:SERVICE_ACCOUNT_EMAIL_ADDRESS \
    --role=roles/run.builder \
    --quiet
```

Replace `my-project` with your Google Cloud project ID and
`SERVICE_ACCOUNT_EMAIL_ADDRESS` with the Cloud Build service account email.

## Deploy a Cloud Run service

You can deploy your service to Cloud Run by using a container image or deploy
directly from source code using a single Google Cloud CLI command.

> **CRITICAL RULE:** Any deployed code MUST listen on 0.0.0.0 (not 127.0.0.1)
> and use the injected $PORT environment variable (defaults to 8080), or it will
> crash on boot.

### Deploy a container image to Cloud Run

Cloud Run imports your container image during deployment. Cloud Run keeps this
copy of the container image as long as it is used by a serving revision.
Container images are not pulled from their container repository when a new Cloud
Run instance is started.

### Supported container images

You can directly use container images stored in
[Artifact Registry](https://docs.cloud.google.com/artifact-registry/docs/overview.md),
[Docker Hub](https://hub.docker.com/), or public
[GitHub Container Registry (`ghcr.io`)](https://ghcr.io/) repositories. Google
recommends Artifact Registry because Docker Hub and public `ghcr.io` images are
[cached](https://docs.cloud.google.com/artifact-registry/docs/pull-cached-dockerhub-images.md)
for up to one hour.

For private `ghcr.io` repositories or other registries (such as JFrog
Artifactory or Nexus), set up an
[Artifact Registry remote repository](https://docs.cloud.google.com/artifact-registry/docs/repositories/remote-repo.md).

Only consider Docker Hub for popular container images such as
[Docker Official Images](https://docs.docker.com/docker-hub/official_images/)
or [Docker Sponsored OSS images](https://docs.docker.com/docker-hub/dsos-program/).
For higher availability, deploy Docker Hub images through an Artifact Registry
remote repository.

To deploy a container image, run:

```bash
gcloud run deploy SERVICE_NAME \
    --image IMAGE_URL \
    --region europe-west1 \
    --no-invoker-iam-check \
    --quiet
```

Replace the following:

*   `SERVICE_NAME`: Name of the service (49 characters or less, unique per
    region and project). Created automatically if it does not exist. Always
    supply `SERVICE_NAME` and `--region` (or set `gcloud config set run/region`)
    when using `--quiet`.
*   `IMAGE_URL`: Reference to the container image, for example,
    `us-docker.pkg.dev/cloudrun/container/hello:latest`. For Artifact Registry,
    the repository `REPO_NAME` must already exist
    (`LOCATION-docker.pkg.dev/PROJECT_ID/REPO_NAME/PATH:TAG`). If you omit
    `--image`, `gcloud run deploy` deploys from source code.

### Deploy from source code

There are two ways to deploy your service from source:

*   **Deploy from source with build (default):** Uses Google Cloud buildpacks
    and Cloud Build to build container images from source without requiring
    Docker locally.

    *   With automatic base image updates enabled (requires
        [Google Cloud buildpacks base images](https://docs.cloud.google.com/docs/buildpacks/base-images.md)):

        ```bash
        gcloud run deploy SERVICE_NAME \
            --source . \
            --base-image BASE_IMAGE \
            --automatic-updates \
            --region europe-west1 \
            --quiet
        ```

    *   Using a `Dockerfile` (Cloud Build builds the `Dockerfile` in the cloud
        and deploys the resulting image):

        ```bash
        gcloud run deploy SERVICE_NAME \
            --source . \
            --region europe-west1 \
            --quiet
        ```

*   **Deploy from source without build (Preview):** Deploys artifacts directly
    to Cloud Run, bypassing Cloud Build for faster iteration:

    ```bash
    gcloud beta run deploy SERVICE_NAME \
        --source APPLICATION_PATH \
        --no-build \
        --base-image=BASE_IMAGE \
        --command=COMMAND \
        --args=ARG1,ARG2 \
        --region europe-west1 \
        --quiet
    ```

    Replace the following:

    *   `SERVICE_NAME`: Name of your Cloud Run service.
    *   `APPLICATION_PATH`: Path to your application on the local filesystem.
    *   `BASE_IMAGE`: The [runtime base image](https://docs.cloud.google.com/run/docs/configuring/services/runtime-base-images.md)
        shorthand (for example, `nodejs24`, or `osonly24` for a pre-compiled
        binary).
    *   `COMMAND`: Entrypoint command the container starts with.
    *   `ARG1,ARG2`: Comma-separated arguments passed to `COMMAND`.

    For examples, see
    [Deploying from source code](https://docs.cloud.google.com/run/docs/deploying-source-code.md).

    > **Warning:** `--no-build` ignores `.gitignore` (files excluded by
    > `.gitignore` are still uploaded), but it **does** honor `.gcloudignore`.
    > Use `.gcloudignore` to exclude local files, secrets, or unwanted
    > artifacts.

## Create and execute a Cloud Run job

To create a new job, run:

```bash
gcloud run jobs create JOB_NAME \
    --image IMAGE_URL \
    --region europe-west1 \
    --quiet
```

Alternatively, use `gcloud run jobs deploy` to create or update a job:

```bash
gcloud run jobs deploy JOB_NAME \
    --image IMAGE_URL \
    --region europe-west1 \
    --quiet
```

Replace the following:

*   `JOB_NAME`: Name of the job to create (required with `--quiet`).
*   `IMAGE_URL`: Reference to the container image, for example,
    `us-docker.pkg.dev/cloudrun/container/job:latest`.

Common optional flags:

*   `--tasks`: Integer >= 1 (default `1`, max `10,000`). Injects
    `CLOUD_RUN_TASK_INDEX` (`0..N-1`) and `CLOUD_RUN_TASK_COUNT` into each task.
*   `--max-retries`: Retries per failed task (default `3`, range `0..10`).
*   `--task-timeout`: Duration such as `10m` or `2h` (default `10m`, max
    `168h` / 7 days). For GPU jobs, the maximum timeout is **12 hours
    (Preview)**; GPU tasks are not live-migrated on maintenance events (~10s
    `SIGTERM`), so implement periodic checkpointing.
*   `--gpu` / `--gpu-type` / `--no-gpu-zonal-redundancy`: GPU jobs **require**
    `--no-gpu-zonal-redundancy` and minimum CPU/RAM per GPU (NVIDIA L4
    `nvidia-l4`: 4 vCPU / 16 GiB; NVIDIA RTX PRO 6000 `nvidia-rtx-pro-6000`:
    20 vCPU / 80 GiB for a full GPU `--gpu=1`, or 10–16 vCPU / >= 40 GiB for a
    fractional `--gpu=0.5`).
*   `--parallelism`: Maximum tasks executing concurrently.
*   `--execute-now`: Starts a job execution immediately after creation.

For all flags, see the
[`gcloud run jobs create`](https://docs.cloud.google.com/sdk/gcloud/reference/run/jobs/create)
reference.

To execute an existing job (and optionally wait for completion):

```bash
gcloud run jobs execute JOB_NAME --region europe-west1 --wait --quiet
```

## Deploy a worker pool

You can deploy a Cloud Run worker pool from a container image (see
[Supported container images](#supported-container-images)) or directly from
source code.

### Deploy a container image

Specify a container image by tag (for example,
`us-docker.pkg.dev/my-project/container/my-image:latest`) or digest
(`us-docker.pkg.dev/my-project/container/my-image@sha256:41f34ab970ee...`):

```bash
gcloud run worker-pools deploy WORKER_POOL_NAME \
    --image IMAGE_URL \
    --region europe-west1 \
    --quiet
```

Replace `WORKER_POOL_NAME` with the worker pool name and `IMAGE_URL` with the
image reference (for example,
`us-docker.pkg.dev/cloudrun/container/worker-pool:latest`).

### Deploy a worker pool from source

Deploy a worker pool directly from source code using
[Google Cloud buildpacks](https://docs.cloud.google.com/docs/buildpacks/overview.md)
and Cloud Build:

```bash
gcloud run worker-pools deploy WORKER_POOL_NAME \
    --source . \
    --region europe-west1 \
    --quiet
```

## Troubleshooting

1.  **IAM/Permission Error:** Read
    [iam-security.md](references/iam-security.md).
2.  **Crash on Boot / Healthcheck failed:** Fetch logs using
    `gcloud logging read "resource.labels.service_name=SERVICE_NAME" --limit=20`
    for services, `resource.labels.job_name=JOB_NAME` for jobs, or
    `resource.labels.worker_pool_name=WORKER_POOL_NAME` for worker pools to
    find the exact runtime error (note that Cloud Logging may take a few
    seconds to ingest recent logs; retry if empty).
3.  **Native Dependency Error (Node/Python):** If using `--no-build`, switch to
    `--source .` (Buildpacks) to compile native extensions properly for Linux.

## Resource Cleanup / Teardown

Delete unused Cloud Run resources to avoid ongoing charges (especially
instance-billed services and worker pools with `--instances > 0`):

```bash
gcloud run services delete SERVICE_NAME --region europe-west1 --quiet
gcloud run jobs delete JOB_NAME --region europe-west1 --quiet
gcloud run worker-pools delete WORKER_POOL_NAME --region europe-west1 --quiet
gcloud beta run instances delete INSTANCE_NAME --region europe-west4 --quiet
```

## Reference Directory

-   [Core Concepts](references/core-concepts.md): Choosing between services,
    jobs, worker pools, and instances, autoscaling constraints, sidecars,
    Virtual Private Cloud (VPC) connectivity, GPUs, and deprecations.

-   [CLI Usage](references/cli-usage.md): Essential `gcloud run` commands for
    services, jobs, worker pools, instances (`gcloud beta run instances`),
    Cloud Run Compose, probes/volumes/sidecars, and `gcloud run services proxy`.

-   [Client Libraries](references/client-library-usage.md): Using Google
    Cloud client libraries to interact with Cloud Run.

-   [MCP Usage](references/mcp-usage.md): Using the Cloud Run remote MCP
    server.

-   [Infrastructure as Code](references/iac-usage.md): Terraform examples for
    services, jobs, worker pools, and IAM bindings.

-   [IAM & Security](references/iam-security.md): Read for
    service-to-service/OIDC auth, IAP, roles, service identities,
    ingress/egress, and fronting Cloud Run with API Gateway (API keys,
    per-project quotas, third-party JWTs, or MCP tools for a REST API).

-   [Networking Best Practices & Cost Optimization](references/networking.md): Cost
    optimization strategies, Direct VPC egress, IP address and port exhaustion
    strategies, performance throughput tuning, and MTU settings.

*If you need product information not found in these references, use the
    Developer Knowledge MCP server `search_documents` tool.*