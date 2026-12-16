# Cloud Run Core Concepts

Decision guidance, non-obvious constraints, and platform gotchas for Cloud Run.
For full product overviews, see
[What is Cloud Run](https://docs.cloud.google.com/run/docs/overview/what-is-cloud-run.md).

## Choosing a Resource Type

| Resource Type | Best For | Scaling & Lifecycle | Direct Virtual Private Cloud (VPC) Support |
| :--- | :--- | :--- | :--- |
| **Services** | Web apps, HTTP/gRPC APIs, Cloud Run functions, GPU inference | Autoscaled per immutable revision (scales to zero by default) | Egress only |
| **Jobs** | Batch or scheduled tasks run to completion (DB migrations, GPU batch jobs) | Parallel task arrays (`--tasks`, `--parallelism`) | Egress only |
| **Worker pools** | Continuous, non-HTTP pull workloads (Kafka, Pub/Sub pull, RabbitMQ) | Manual (`--instances`, `0` pauses pool), revision `update-instance-split`, or [CREMA](https://docs.cloud.google.com/run/docs/configuring/workerpools/crema-autoscaling.md) autoscaling | Egress and ingress |
| **Instances** | Standalone, long-lived singleton containers (on-demand Linux dev boxes, singleton web servers) | Manual lifecycle (`create`, `stop`, `start`, `restart`, `ssh`, `delete`); no autoscaler | Egress and ingress |

*   **Cloud Run functions:** Deploy directly as Cloud Run services; Cloud
    Functions v2 (2nd-gen) functions can be detached into standalone Cloud Run
    services with `gcloud functions detach` and triggered via Eventarc.
*   **Cloud Run instances storage caveat:** The local filesystem is writable
    but ephemeral and does not survive stops or restarts; mount external
    storage such as Cloud Storage (`cloud-storage`) or NFS for files that must
    persist.

## Autoscaling and Billing Constraints

*   **Per-revision scaling:** Every Cloud Run service revision scales
    automatically based on request concurrency (default `80`), CPU utilization
    (1-minute average), and incoming events, bounded by `--min-instances` and
    `--max-instances`.
*   **Idle warm window:** Cloud Run scales down when traffic drops, but may keep
    idle instances warm up to **15 minutes** (**10 minutes** with GPUs) to
    reduce cold starts.
*   **Billing models:** **Request-based** (`--cpu-throttling`, default for
    services — billed only during request processing) vs. **Instance-based**
    (`--no-cpu-throttling`, or always for worker pools — billed for the full
    instance lifetime, including idle time). An active billing account is
    required even within the free tier; see
    [Cloud Run pricing](https://cloud.google.com/run/pricing).

## Container, Sidecar, and GPU Constraints

*   **Runtime contract:** Binaries must target `linux/amd64` (multi-arch
    manifests must include `linux/amd64`), and for services, the single ingress
    container must listen on `0.0.0.0:$PORT` (default `8080`, never
    `127.0.0.1`). Accepts
    Docker Image Manifest V2, OCI, and Zstd-compressed images. See
    [Container runtime contract](https://docs.cloud.google.com/run/docs/container-contract.md)
    and [Runtime support schedule](https://docs.cloud.google.com/run/docs/runtime-support.md).
*   **Multi-container sidecars:** Up to **10 containers** per instance (1
    ingress container + up to 9 sidecars sharing `localhost` and mounted
    volumes). Use `--depends-on` with a startup probe on the dependency
    container to enforce startup order; see
    [Multi-container deployments](https://docs.cloud.google.com/run/docs/configuring/services/containers.md).
*   **GPUs (1 per instance):** NVIDIA L4 (`nvidia-l4`, min 4 vCPU / 16 GiB RAM)
    and NVIDIA RTX PRO 6000 Blackwell (`nvidia-rtx-pro-6000`, min 20 vCPU /
    80 GiB RAM for `--gpu=1`, or 10–16 vCPU / >= 40 GiB for fractional
    `--gpu=0.5`). See GPU guides for
    [services](https://docs.cloud.google.com/run/docs/configuring/services/gpu.md),
    [jobs](https://docs.cloud.google.com/run/docs/configuring/jobs/gpu.md), and
    [worker pools](https://docs.cloud.google.com/run/docs/configuring/workerpools/gpu.md).

## Virtual Private Cloud (VPC) Connectivity

*   **Services and jobs:** Support Direct Virtual Private Cloud (VPC) egress
    only (no Direct VPC ingress).
*   **Worker pools and instances:** Support both Direct VPC egress and Direct
    VPC ingress. Assigned private IP addresses are ephemeral and reassign on
    stop/restart/update (Cloud Run instances consume 4 IPs per instance).
    Retrieve private IPs via the metadata server; see
    [Direct VPC](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc.md).
    For worker pools with Direct VPC ingress (custom TCP protocols), listen on
    the port exposed in your `Dockerfile` or `PORT`.

## Deprecations and Migrations

*   **Container Registry (`gcr.io`):** Shut down on **March 18, 2025** (pushes
    disabled). Use **Artifact Registry (`*.pkg.dev`)** for all new images; see
    [Artifact Registry overview](https://docs.cloud.google.com/artifact-registry/docs/overview.md).
*   **Cloud Run Integrations:** Discontinued on **February 7, 2025** (existing
    deployments continue running). Configure native Google Cloud product
    integrations directly (Terraform, `gcloud`, or the Google Cloud console).
