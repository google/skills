# Cloud Run CLI

Use the `gcloud run` command to manage your Cloud Run applications.

## Basic Syntax

```bash
gcloud run [GROUP] [COMMAND] [FLAGS]
```

## Essential Commands

### Cloud Run service

-   **Deploy a service from an image:**

    ```bash
    gcloud run deploy my-service \
        --image us-docker.pkg.dev/cloudrun/container/hello:latest \
        --region europe-west1 \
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

-   **Update traffic split:**

    ```bash
    gcloud run services update-traffic my-service \
        --to-revisions=REV1=50,REV2=50 \
        --region europe-west1 \
        --quiet
    ```

### Cloud Run job

-   **Create a job:**

    ```bash
    gcloud run jobs create my-job \
        --image us-docker.pkg.dev/cloudrun/container/job:latest \
        --region europe-west1 \
        --quiet
    ```

-   **Execute a job:**

    ```bash
    gcloud run jobs execute my-job --region europe-west1 --quiet
    ```

-   **List jobs:** `gcloud run jobs list --quiet`

-   **List job executions:**

    ```bash
    gcloud run jobs executions list --job my-job --region europe-west1 --quiet
    ```

### Cloud Run worker pools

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

-   **Configure scaling (manual):**

    ```bash
    gcloud run worker-pools deploy my-workerpool \
        --instances=5 \
        --image us-docker.pkg.dev/cloudrun/container/worker-pool:latest \
        --region europe-west1 \
        --quiet
    ```

### Configuration and logs

-   **View more details about a service:**
    `gcloud run services describe my-service --region europe-west1`

-   **View logs:**

    ```bash
    gcloud logging read "resource.type=cloud_run_revision AND \
      resource.labels.service_name=my-service" \
      --quiet
    ```

## Common Flags

-   `--region`: The region where the service, job, or worker pool is located
    (e.g., `europe-west1`).
-   `--no-invoker-iam-check`: Disables the Cloud Run Invoker IAM check to make
    a service publicly accessible (recommended over `--allow-unauthenticated`).
-   `--invoker-iam-check`: Enforces the Cloud Run Invoker IAM check (default)
    so only authenticated principals with `roles/run.invoker` can invoke the
    service. When locking down an existing service that previously had a legacy
    `allUsers` IAM binding, also remove that binding (or pass
    `--no-allow-unauthenticated`), because `--invoker-iam-check` alone leaves
    existing `allUsers` bindings intact:

    ```bash
    gcloud run services remove-iam-policy-binding SERVICE_NAME \
        --member=allUsers --role=roles/run.invoker --region=europe-west1
    ```
