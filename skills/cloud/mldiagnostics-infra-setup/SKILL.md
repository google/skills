---
name: mldiagnostics-infra-setup
description: >-
  Sets up and audits Google Cloud ML Diagnostics infrastructure for TPU and GPU
  training workloads on GKE Standard, Slurm (Cluster Director), and Compute
  Engine VMs, covering Cluster Director APIs, least-privilege IAM, Cloud Logging
  Log Analytics, managed add-ons, node daemons, and optional OpenTelemetry
  routing. Use when enabling ML Diagnostics on a Google Cloud project or
  cluster, onboarding GKE/Slurm/VM fleets, or fixing missing ML Diagnostics
  charts, mldiagnostics-daemon or diagon-daemon 403 pull errors, or daemon
  heartbeat failures. Don't use for editing Python training code or SDK parameters, enriching Kubernetes
  workload manifests (JobSet, LeaderWorkerSet, RayJob), discovering runs (use
  mldiagnostics-mlrun-discovery), capturing live profiles (use
  mldiagnostics-profile-capture), importing .xplane.pb traces (use
  mldiagnostics-byo-profile), or diagnosing run failures and monitored events
  (use mldiagnostics-run-analysis).
metadata:
  version: "0.1.2"
  publisher: google
  category: AiAndMachineLearning
---

# Set Up Google Cloud ML Diagnostics Infrastructure

Audit and configure Google Cloud project prerequisites and node-level ML
Diagnostics daemons across **GKE Standard**, **Slurm (Cluster Director and
self-managed)**, and **Compute Engine / Custom** environments using the
**Cluster Director API** (`hypercomputecluster.googleapis.com`).

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Prerequisites

1.  **CLI tools (`gcloud` `594.0.0+` with `alpha`, plus `kubectl` for GKE):**
    -   Verify `gcloud alpha mldiagnostics` (with prompts enabled and
        `</dev/null` to prevent silent `alpha` auto-install when
        `CLOUDSDK_CORE_DISABLE_PROMPTS=1` and avoid TTY prompt hangs), and
        `kubectl version --client` when targeting GKE:

        ```bash
        CLOUDSDK_CORE_DISABLE_PROMPTS=0 gcloud alpha mldiagnostics --help </dev/null
        ```
    -   **Explicit confirmation before installing:** **NEVER** install `gcloud`,
        `gcloud components install alpha`, or `kubectl` autonomously. If a
        required CLI or component is missing, then inform the user, ask for
        explicit confirmation, and stop to wait for consent before running
        `gcloud components install alpha --quiet` (if `gcloud` was installed by
        using a system package manager such as APT or DNF, then use the system
        package manager instead; for full installation flows, defer to the
        `gcloud` skill or the
        [Google Cloud CLI installation guide](https://docs.cloud.google.com/sdk/docs/install-sdk.md)).
    -   **Missing-CLI behavior:** If required CLIs remain unavailable (for
        example, the user declines installation or host mutation is disallowed),
        then **do not execute live audit or setup commands**; report the missing
        prerequisite and stop. When the user asks for commands, show the exact
        commands they can run manually in another environment (such as Cloud
        Shell).
2.  **Launch stage and API/CLI track:**
    -   Google Cloud ML Diagnostics is **GA** for JAX workloads on GKE TPUs
        (support for Slurm, self-managed Kubernetes, Compute Engine / Custom
        VMs, and frameworks such as TorchTPU, vLLM, and Tunix is in
        **Preview**). The `MachineLearningRun` API
        (`hypercomputecluster.googleapis.com/v1alpha`) and CLI
        (`gcloud alpha mldiagnostics`) have not yet graduated to `v1` / GA
        track, so `gcloud` currently requires the `alpha` component.
    -   The standalone ML Diagnostics daemon (`mldiagnostics-daemon`) is in
        **Preview** and enables on-demand profiling, continuous profiling, and
        automatic profile capture across GKE, Slurm, and Compute Engine / Custom
        nodes (project allowlisting may be required during Preview).
    -   On GKE `1.36.4-gke.1247000+`, automatic Workload Monitoring and system
        metrics (`Job`/`JobSet`) work out of the box with no cluster setup
        beyond project APIs and IAM. On GKE Standard clusters later than
        `1.35.0-gke.3065000`, `gcloud beta container clusters create` or
        `update` with `--enable-managed-mldiagnostics` provides the managed Beta
        operator and webhook add-on (which coexists with the DaemonSet); earlier
        GKE versions and self-managed Kubernetes use manual Helm charts.
3.  **Authentication, project, and location context:**
    -   For login, Application Default Credentials (ADC), or service account
        impersonation flows, defer to the `gcloud` and
        `google-cloud-recipe-auth` skills (prefer `gcloud auth login`,
        `gcloud auth application-default login`, or service account
        impersonation over downloaded JSON keys).
    -   Pass an alphanumeric `--project={project_id}` (never a numeric project
        number) and derive `{region}` / `{cluster_location}` from user input or
        the target orchestrator resource (GKE cluster, Cluster Director Slurm
        cluster, or Compute Engine VM zone) on each command rather than mutating
        global `gcloud config` defaults. Check regional availability at
        [Google Cloud locations](https://cloud.google.com/about/locations); if
        provisioning a new cluster or VM before one exists, then suggest
        `us-central1` as a default region.
    -   Confirm an active Google Cloud billing account is attached to
        `{project_id}` (audited automatically in Step 1).

## Workflow

Execute the steps below in strict order. Replace `{project_id}`, `{region}`,
`{cluster_location}`, `{gsa_email}`, and `{cluster}` with concrete values.

### Step 1: Run the Read-Only Prerequisite Audit First

**ALWAYS** audit current project state before proposing any mutation so you
apply only the missing prerequisites:

```bash
bash scripts/verify_mldiagnostics_prereqs.sh \
  --project {project_id} \
  --orchestrator {gke|slurm|custom} \
  --gsa {gsa_email}
```

Pass `--no-attribution` if the user opted out of usage attribution. Interpret
the structured JSON output on stdout (diagnostics appear on stderr):

-   **Exit `0` (`READY`):** All audited prerequisites are satisfied. Proceed to
    Step 4 if the node daemon still needs deployment.
-   **Exit `1`:** Invalid flag, numeric/missing project ID, or missing
    `gcloud`/`alpha` CLI. Fix the environment prerequisite before continuing.
-   **Exit `2` (`ACTION_REQUIRED` or `INCOMPLETE_PERMISSIONS`):**
    -   Inspect `missing[]` for definitively absent APIs, billing, `_Default`
        **Observability Analytics** (*Log Analytics*), `kubectl`, or GSA IAM
        roles.
    -   Inspect `unverified[]` when any check returns `"unknown"` (for example,
        when a prerequisite API such as `logging.googleapis.com` is disabled, on
        caller `PERMISSION_DENIED`, or on credential/network errors); read the
        stderr diagnostics to distinguish disabled APIs from missing caller
        permissions rather than assuming a feature is disabled.
    -   Note that project-level IAM inspection matches only direct unconditional
        project bindings (not basic roles like `roles/owner`/`roles/editor`,
        custom roles, or bindings inherited from an organization, folder, or
        bucket policy); confirm those grants with the user before adding
        duplicate project bindings.

### Step 2: Obtain Explicit Human Approval Before Any Mutation

**NEVER** enable APIs, add IAM bindings, upgrade `_Default` Observability
Analytics (*Log Analytics*), apply Kubernetes manifests or namespace labels,
modify Slurm prologs, or deploy VM startup scripts / OS policies without first
presenting the exact commands and obtaining explicit user confirmation, because
these changes alter project security posture, billing surface, or cluster
scheduling (and the `_Default` analytics upgrade is irreversible). Even when
answering a "how do I onboard" question, explicitly request confirmation before
executing any mutating command (`gcloud`, `kubectl apply`, `helm install`) and
include the relevant teardown commands from `## Cost Awareness and Teardown`.

### Step 3: Apply Missing Project Prerequisites (APIs, IAM, Observability Analytics)

Load [APIs, IAM, and Observability Analytics](references/iam-log-analytics.md)
for exact remediation commands, full role/API tables, and VPC-SC egress rules,
enforcing these guardrails on every missing item:

-   **APIs & VPC-SC:** Enable only missing required APIs (`hypercomputecluster`,
    `logging`, `storage`), **never** enable `agentcommunication.googleapis.com`
    on customer projects, and do **not** add `agentcommunication.googleapis.com`
    to VPC-SC restricted services (route it over Private Google Access
    `private.googleapis.com` instead).
-   **IAM & Artifact Registry:** Grant missing least-privilege roles
    (`roles/hypercomputecluster.editor`, `roles/logging.logWriter`,
    `roles/storage.objectUser`, `roles/storage.bucketViewer`, plus GKE WIF
    binding) to the workload GSA, and to the node SA only on Slurm, Compute
    Engine VMs, or GKE nodes running `hostNetwork: true` workload pods (never
    solely for `diagon-daemon`, which does not require these write roles); do
    **not** add custom Artifact Registry reader roles (use
    `--scopes=cloud-platform`).
-   **Cloud Logging `_Default` Observability Analytics (*Log Analytics*):**
    Warn the user before upgrading that `--enable-analytics` is
    **irreversible**, incurs no extra fee, and does **not** backfill historical
    runs.

### Step 4: Deploy the Orchestrator Runtime Daemon

Select the single branch matching the user's orchestrator:

| Orchestrator | Setup Reference | Key Infrastructure Path |
| :--- | :--- | :--- |
| **GKE Standard / Self-Managed K8s** | [GKE and Kubernetes Daemon Setup](references/gke-acs-daemon.md) | Automatic Workload Monitoring needs no cluster setup on GKE `1.36.4-gke.1247000+`. Deploy the Preview `Diagon DaemonSet` (`privileged: true`, `hostNetwork: true`), and enable `--enable-managed-mldiagnostics` (`create`/`update`, GKE `> 1.35.0-gke.3065000`) or manual Helm charts (`< 1.35.0-gke.3065000` / self-managed K8s). GKE Autopilot is unsupported. |
| **Slurm (Cluster Director / Self-Managed)** | [Slurm and Compute Engine Daemon Setup](references/slurm-and-custom-vms.md) | Configure cluster `Prolog=` with `PrologFlags=Alloc` (never `TaskProlog=`) installing `mldiagnostics-daemon` with `https://`, a metadata OAuth token, and a `signed-by` keyring. |
| **Compute Engine / Custom VMs** | [Slurm and Compute Engine Daemon Setup](references/slurm-and-custom-vms.md) | Default to a VM startup script with `--scopes=cloud-platform` (includes Container-Optimized OS fallback where `gcloud` is absent); OS Policy Assignment or 1-pod/node sidecar as escape hatches. |

**Strict scope boundary:** Do **not** edit Python training code,
`machinelearning_run(...)` SDK calls, or Kubernetes workload manifests
(`JobSet`, `LeaderWorkerSet`, `RayJob`) in this skill. When declining those
out-of-scope requests, explicitly state that `mldiagnostics-infra-setup` covers
only project APIs, IAM roles, Observability Analytics, cluster/VM daemon
deployment, and optional OpenTelemetry collector infrastructure, direct users to
the
[ML Diagnostics SDK documentation](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md)
for application-side SDK parameters and framework instrumentation, and **never**
recommend the unused `DIAGON_ENABLE_OTEL` environment variable (the SDK runtime
ignores it; OTel routing is configured through `metrics_exporter_config`). For
post-onboarding workflows, transition directly to the matching sibling skill:
`mldiagnostics-mlrun-discovery` (locate or inspect runs),
`mldiagnostics-profile-capture` (live on-demand, continuous, or snapshot
captures), `mldiagnostics-byo-profile` (import existing `.xplane.pb` traces), or
`mldiagnostics-run-analysis` (diagnose failures, hangs, slowdowns, or monitored
events).

### Step 5: Configure Optional OpenTelemetry Collector Routing

Only if the user requests dual-routing telemetry to Prometheus, Loki, Grafana,
or a custom OpenTelemetry Collector, then load
[OpenTelemetry Collector Setup](references/otel-collector-setup.md) for collector
prerequisites, optional `[otel]` extra installation, OTLP runtime environment
variables, and the Google Cloud exporter `default_log_name` requirement.

### Step 6: Validate, Fix, and Repeat

After user-approved changes complete, run this verification loop until every
item passes:

-   [ ] Re-run `bash scripts/verify_mldiagnostics_prereqs.sh --project {project_id} --orchestrator {orchestrator} [--gsa {gsa_email}]` and confirm exit `0` (`READY`).
-   [ ] Confirm daemon rollout,
    `-channel=hypercomputecluster.googleapis.com/diagnostics`,
    all three registration signatures (`Stream established.`,
    `Received successful DaemonRegistrationResponse from backend`, and
    `Sending DaemonHeartbeatRequest`), and recurring timestamped heartbeat
    entries using the verification commands in
    [GKE and Kubernetes Daemon Setup](references/gke-acs-daemon.md) (Section 3)
    or [Slurm and Compute Engine Daemon Setup](references/slurm-and-custom-vms.md)
    (Sections 1 and 2).
-   [ ] If registration fails or heartbeats stop, then confirm
    `metadata.google.internal` reachability, `--scopes=cloud-platform`, HTTPS
    egress to `{region}-agentcommunication.googleapis.com:443`, and VPC-SC
    audit logs using the diagnostic probes in
    [APIs, IAM, and Observability Analytics](references/iam-log-analytics.md)
    (Section 2).

## Cost Awareness and Teardown

Point users to official pricing pages rather than hardcoding rates:
-   [Cloud Storage pricing](https://cloud.google.com/storage/pricing)
-   [Cloud Observability pricing](https://cloud.google.com/stackdriver/pricing)
-   [VM Manager pricing](https://cloud.google.com/compute/vm-manager/pricing) (applies only if using Compute Engine OS Policy Assignment instead of a startup script)

Request explicit user confirmation before executing teardown commands:
-   **GKE DaemonSet:** `kubectl delete -f diagon-daemonset.yaml` (and optionally
    `kubectl delete namespace diagon` if dedicated).
-   **GKE Managed ML Diagnostics:** `gcloud beta container clusters update {cluster} --no-enable-managed-mldiagnostics --location={cluster_location} --project={project_id}` (accepts region or zone).
-   **Slurm / Compute Engine daemon:** Follow the teardown section in
    [Slurm and Compute Engine Daemon Setup](references/slurm-and-custom-vms.md)
    (remove `Prolog=` / `scontrol reconfigure` or startup script / OS Policy
    Assignment, stop the service or container, and purge
    `mldiagnostics-daemon`).
-   **Cloud Logging `_Default` Observability Analytics:** Cannot be reverted
    once enabled.

## Official Documentation

-   [Google Cloud CLI installation](https://docs.cloud.google.com/sdk/docs/install-sdk.md)
-   [ML Diagnostics overview](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/overview.md)
-   [Configure GKE or self-managed Kubernetes](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/gke.md)
-   [Configure Slurm clusters](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/slurm)
-   [Configure Compute Engine VMs](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/gce)
-   [ML Diagnostics CLI reference](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md)
-   [ML Diagnostics SDK reference](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md)
-   [GKE Workload Monitoring](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/workload-monitoring.md)
-   [Managed profiling with XProf](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/xprof.md)
-   [Monitor workload framework metrics](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/metrics)
