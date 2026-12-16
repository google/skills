# Cloud Run CLI

Use the `gcloud run` command to deploy and manage Cloud Run services, jobs,
worker pools, and instances.

## Table of Contents

-   [Basic Syntax](#basic-syntax) (L17)
-   [Cloud Run Services](#cloud-run-services) (L23)
-   [Environment Variables, Secrets, Resources and Scaling](#environment-variables-secrets-resources-and-scaling) (L92)
-   [Storage Volumes, Probes and Sidecars](#storage-volumes-probes-and-sidecars) (L123)
-   [Cloud Run Jobs](#cloud-run-jobs) (L158)
-   [Cloud Run Worker Pools](#cloud-run-worker-pools) (L183)
-   [Cloud Run Instances and Compose](#cloud-run-instances-and-compose) (L228)
-   [Configuration, Logs, Proxy and Teardown](#configuration-logs-proxy-and-teardown) (L278)

## Basic Syntax

```bash
gcloud run [GROUP] [COMMAND] [FLAGS]
```

## Cloud Run Services

-   **Deploy a service from an image (public):**

    ```bash
    gcloud run deploy my-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
        --no-invoker-iam-check \
        --quiet
    ```

-   **Deploy a private service (Invoker IAM check enforced, default):**

    ```bash
    gcloud run deploy my-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
        --invoker-iam-check \
        --quiet
    ```

-   **Deploy from source code:**

    ```bash
    gcloud run deploy my-service --source . --region europe-west1 --quiet
    ```

-   **Deploy a Cloud Run function:**

    ```bash
    gcloud run deploy my-service \
        --source . \
        --function example-hello \
        --base-image go126 \
        --region europe-west1 \
        --quiet
    ```

-   **List services:**

    ```bash
    gcloud run services list --quiet
    ```

-   **Traffic tags, splits, and rollbacks:**

    ```bash
    # Deploy a tagged revision for testing (accessible at https://canary---<service-url>)
    gcloud run deploy my-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
        --tag=canary \
        --no-traffic \
        --quiet

    # Split traffic across revisions
    gcloud run services update-traffic my-service \
        --to-revisions=REV1=50,REV2=50 \
        --region europe-west1 \
        --quiet

    # Route 100% of traffic back to the latest ready revision (or pin a prior revision to roll back)
    gcloud run services update-traffic my-service \
        --to-latest \
        --region europe-west1 \
        --quiet
    ```

## Environment Variables, Secrets, Resources and Scaling

Cloud Run automatically injects `PORT` (default `8080`), `K_SERVICE`,
`K_REVISION`, and `K_CONFIGURATION` into service containers.

| Flag | Purpose / Defaults |
| :--- | :--- |
| `--set-env-vars=KEY=VAL,...` | Set environment variables (`--update-env-vars` / `--remove-env-vars` for incremental edits). |
| `--set-secrets=ENV=SECRET:VERSION,...` | Mount Secret Manager secrets as env vars (or `/path=SECRET:VERSION` as files); runtime service account needs `roles/secretmanager.secretAccessor`. |
| `--cpu=CPU` / `--memory=MEMORY` | vCPU (`1` default, up to `8` without GPU) and memory (`512Mi` default, up to `32Gi` without GPU); GPU workloads support higher allocations. |
| `--concurrency=N` | Max concurrent requests per instance (default `80`, max `1,000`). |
| `--timeout=DURATION` | Request timeout (default `5m` / `300s`, max `60m`). |
| `--min-instances=N` / `--max-instances=N` | Scale bounds (`min-instances=0` enables scale-to-zero). |
| `--[no-]cpu-throttling` | `--cpu-throttling` (default, CPU not allocated when instance is not handling requests; request-based billing) vs. `--no-cpu-throttling` (CPU always allocated; instance-based billing). |
| `--[no-]cpu-boost` | Temporarily doubles CPU during container startup to reduce startup time. |
| `--[no-]invoker-iam-check` | `--invoker-iam-check` (default, requires `roles/run.invoker`; on legacy `allUsers` services, also remove the `allUsers` IAM binding) vs. `--no-invoker-iam-check` (public access; requires `roles/run.admin` / `run.services.setIamPolicy`). |

Example combining env vars, secrets, and resource settings:

```bash
gcloud run deploy my-service \
    --image us-docker.pkg.dev/cloudrun/container/hello:latest \
    --region europe-west1 \
    --set-env-vars=ENV=prod,LOG_LEVEL=info \
    --set-secrets=API_KEY=my-secret:latest \
    --cpu=1 --memory=512Mi --concurrency=80 --timeout=60s \
    --min-instances=0 --max-instances=10 \
    --no-cpu-throttling --cpu-boost \
    --quiet
```

## Storage Volumes, Probes and Sidecars

-   **Storage volumes (`--add-volume` / `--add-volume-mount`):** Supports
    `in-memory`, `cloud-storage` (Cloud Storage FUSE), and `nfs` volumes:

    ```bash
    gcloud run deploy my-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
        --add-volume=name=tmp-mem,type=in-memory,size-limit=64Mi \
        --add-volume-mount=volume=tmp-mem,mount-path=/mnt/mem \
        --quiet
    ```

-   **Probes (`--startup-probe`, `--liveness-probe`, `--readiness-probe`):**
    All three probe types support `httpGet.port`, `httpGet.path`, `grpc.port`,
    `grpc.service`, `periodSeconds`, `timeoutSeconds`, and `failureThreshold`
    (`--startup-probe` also supports `tcpSocket.port` and
    `initialDelaySeconds`; `--liveness-probe` supports `initialDelaySeconds`;
    `--readiness-probe` supports `successThreshold`):

    ```bash
    gcloud run deploy my-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
        --startup-probe=httpGet.port=8080,httpGet.path=/healthz,periodSeconds=10,failureThreshold=3 \
        --quiet
    ```

-   **Multi-container sidecars (up to 10 containers per instance):** Repeat
    `--container=NAME` (subsequent flags apply to that container) and use
    `--depends-on=CONTAINER` for startup ordering (configure a startup probe on
    the dependency container). See
    [Deploy multiple containers](https://docs.cloud.google.com/run/docs/configuring/services/containers.md).

## Cloud Run Jobs

-   **Create a job:**

    ```bash
    gcloud run jobs create my-job \
        --image us-docker.pkg.dev/cloudrun/container/job:latest \
        --region europe-west1 \
        --quiet
    ```

-   **Execute a job:**

    ```bash
    gcloud run jobs execute my-job --region europe-west1 --wait --quiet
    ```

-   **List jobs:** `gcloud run jobs list --quiet`

-   **List job executions:**

    ```bash
    gcloud run jobs executions list --job my-job --region europe-west1 --quiet
    ```

## Cloud Run Worker Pools

-   **Deploy a worker pool from an image:**

    ```bash
    gcloud run worker-pools deploy my-workerpool \
        --image us-docker.pkg.dev/cloudrun/container/worker-pool:latest \
        --region europe-west1 \
        --quiet
    ```

-   **Deploy from source code:**

    ```bash
    gcloud run worker-pools deploy my-workerpool \
        --source . \
        --region europe-west1 \
        --quiet
    ```

-   **List worker pools:**

    ```bash
    gcloud run worker-pools list --region europe-west1 --quiet
    ```

-   **Configure manual scaling (`--instances=0` pauses the pool):**

    ```bash
    gcloud run worker-pools deploy my-workerpool \
        --instances=5 \
        --image us-docker.pkg.dev/cloudrun/container/worker-pool:latest \
        --region europe-west1 \
        --quiet
    ```

-   **Split instances across worker pool revisions:**

    ```bash
    gcloud run worker-pools update-instance-split my-workerpool \
        --to-revisions=REV1=50,REV2=50 \
        --region europe-west1 \
        --quiet
    ```

## Cloud Run Instances and Compose

-   **Cloud Run instances:** Create and manage standalone, long-lived singleton
    containers with `gcloud beta run instances` (`create`, `ssh`, `stop`,
    `start`, `restart`, `list`, `delete`). As of December 2026, Cloud Run
    instances are available in supported Cloud Run regions except
    `europe-west1`, `us-central1`, and `us-east1` (examples below use
    `europe-west4`). The local filesystem is writable but ephemeral and does
    not survive stops or restarts, so mount a Cloud Storage bucket
    (`--add-volume=name=data,type=cloud-storage,bucket=MY_BUCKET` paired with
    `--add-volume-mount=volume=data,mount-path=/mnt/data`) or NFS volume for
    files that must persist. See
    [Create a Cloud Run instance](https://docs.cloud.google.com/run/docs/quickstarts/instances/create-instance.md).

    ```bash
    # On-demand Linux box with SSH access (disable default HTTPS URL)
    gcloud beta run instances create my-box \
        --image=ubuntu:24.04 \
        --command=sleep --args=infinity \
        --no-default-url \
        --region=europe-west4 \
        --quiet
    gcloud beta run instances ssh my-box --region=europe-west4

    # Singleton web server with an HTTPS endpoint
    gcloud beta run instances create my-singleton \
        --image=us-docker.pkg.dev/cloudrun/container/hello:latest \
        --port=8080 \
        --region=europe-west4 \
        --no-invoker-iam-check \
        --quiet
    ```

-   **Cloud Run Compose:** Deploy a local `compose.yaml` as a multi-container
    Cloud Run service (recommended for dev; defaults to `max-instances=1`).
    Designate the ingress service in `compose.yaml` using:

    ```yaml
    x-google-cloudrun:
      ingress-container: true
    ```

    Then deploy:

    ```bash
    gcloud run compose up compose.yaml --region europe-west1 --quiet
    ```

    See [Deploy with Cloud Run Compose](https://docs.cloud.google.com/run/docs/deploy-run-compose.md).

## Configuration, Logs, Proxy and Teardown

-   **Describe a service:**
    `gcloud run services describe my-service --region europe-west1`
-   **Proxy an IAM-invoker-protected service locally** (attaches your identity
    token automatically so you can reach services protected by the Invoker IAM
    check):

    ```bash
    gcloud run services proxy my-service --region europe-west1 --port=8080
    ```

-   **View logs:**

    ```bash
    gcloud logging read "resource.type=cloud_run_revision AND \
      resource.labels.service_name=my-service" \
      --limit=20 \
      --quiet
    ```

-   **Delete resources (teardown):**

    ```bash
    gcloud run services delete my-service --region europe-west1 --quiet
    gcloud run jobs delete my-job --region europe-west1 --quiet
    gcloud run worker-pools delete my-workerpool --region europe-west1 --quiet
    gcloud beta run instances delete my-box --region europe-west4 --quiet
    ```
