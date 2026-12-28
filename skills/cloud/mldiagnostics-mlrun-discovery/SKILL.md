---
name: mldiagnostics-mlrun-discovery
description: >-
  Finds, lists, filters, and inspects TPU and GPU training runs, workload
  mappings, profiler targets, and XProf sessions in Google Cloud ML Diagnostics
  across GKE, Slurm (Cluster Director), and Compute Engine VMs using gcloud
  alpha mldiagnostics. Use when locating a training run or mlrun ID from a GKE
  Job/JobSet, Slurm job ID, or VM workload name, listing active, failed, or
  recent runs, comparing run configs, or retrieving GCS profile paths, host
  topology, and Cloud Console or XProf dashboard URIs. Don't use for triggering
  live profile captures (use mldiagnostics-profile-capture), root-cause or
  monitored-event analysis (use mldiagnostics-run-analysis), importing
  standalone GCS or local traces (use mldiagnostics-byo-profile), or cluster
  and daemon setup (use mldiagnostics-infra-setup).
metadata:
  version: "0.1.3"
  publisher: google
  category: AiAndMachineLearning
---

# Discover Google Cloud ML Diagnostics Runs

Discover and inspect Google Cloud ML Diagnostics `MachineLearningRun`
inventories, orchestrator workload mappings, profiler targets, and captured
profiler sessions using the **Cluster Director API**
(`hypercomputecluster.googleapis.com`).

**Scope boundary:** This skill handles only read-only run discovery and
inspection. When a discovered run has `runPhase == FAILED` or non-empty
`errorDetails`, finish the discovery report first (surfacing `run_id`,
`runPhase`, verbatim `errorDetails`, `artifacts.gcsPath`, and
`workloadDetails`), explicitly state that root-cause diagnosis is out of scope
for `mldiagnostics-mlrun-discovery`, and hand off to
`mldiagnostics-run-analysis`—**NEVER** execute or prescribe
`monitored-events list`/`describe`, `/analysis` requests, or delete commands
inside this discovery skill.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Prerequisites

Verify these prerequisites before running discovery commands:

1.  **Google Cloud CLI (`gcloud`) with `alpha` component (Cloud SDK
    `594.0.0+`):** Verify availability non-interactively without triggering an
    auto-install:

    ```bash
    CLOUDSDK_CORE_DISABLE_PROMPTS=0 gcloud alpha mldiagnostics --help </dev/null
    ```

    This flag combination prevents silent `alpha` auto-install when
    `CLOUDSDK_CORE_DISABLE_PROMPTS=1` and avoids TTY prompt hangs.
    -   **Explicit confirmation before installing:** **NEVER** install `gcloud`
        or run `gcloud components install alpha` autonomously. If `gcloud` or
        the `alpha` component is missing, then inform the user, ask for explicit
        confirmation, and stop to wait for consent before running
        `gcloud components install alpha --quiet` (if `gcloud` was installed by
        using a system package manager such as APT or DNF, then use the system
        package manager instead; for full installation flows, defer to the
        `gcloud` skill or the
        [Google Cloud CLI installation guide](https://docs.cloud.google.com/sdk/docs/install-sdk.md)).
    -   **Missing-CLI behavior:** If `gcloud` or the `alpha` component remains
        unavailable (for example, the user declines installation or host
        mutation is disallowed), then **do not use this skill to execute live
        discovery**; report the missing prerequisite and stop. When the user
        asks for commands, show the exact commands they can run manually in
        another environment (such as Cloud Shell).
2.  **Authentication, project, billing, and APIs:** For login, Application
    Default Credentials (ADC), or service account impersonation flows, defer to
    the `gcloud` and `google-cloud-recipe-auth` skills (prefer `gcloud auth
    login`, `gcloud auth application-default login`, or service account
    impersonation over downloaded JSON keys). Pass an alphanumeric
    `--project={project_id}` (not a numeric project number) on every command
    rather than mutating global workstation config, and check regional
    availability at [Google Cloud locations](https://cloud.google.com/about/locations).
    Confirm an active billing account and enable the **Cluster Director API**
    only if a discovery command fails with `SERVICE_DISABLED` (after explicit
    user confirmation):
    ```bash
    gcloud services enable hypercomputecluster.googleapis.com --project={project_id}
    ```
    Append `</dev/null` to read-only `gcloud alpha mldiagnostics` commands so
    `gcloud` fails fast instead of blocking on an interactive API-enablement
    prompt (`Would you like to enable and retry ... (y/N)?`) on unconfigured
    projects where `hypercomputecluster.googleapis.com` is disabled, ensuring a
    clean handoff to `mldiagnostics-infra-setup`.
3.  **IAM permissions (check access first):** Run the read-only discovery
    command first. Do **not** proactively assign IAM roles if the caller already
    has access. Only if the API returns `PERMISSION_DENIED`, then recommend
    granting **`roles/hypercomputecluster.editor`** on `{project_id}`.

## Workflow

Execute the steps below in order using concrete runtime values:

-   **Required context:** `{project_id}` and `{region}` (resolved in Step 1 from
    user input or the target orchestrator resource, such as a GKE cluster,
    Cluster Director Slurm cluster, or Compute Engine VM zone, and passed with
    `--location={region}`).
-   **Optional `{run_id}`:** If the user already supplies an ML run ID, then
    skip Step 2 and proceed directly to Step 3.
-   **Optional workload identifier:** If the user supplies a workload name or
    job ID (GKE Job/JobSet name, Slurm job ID or job name, Compute Engine /
    Custom workload name, or `displayName`), then use Step 2 filtered discovery.
-   **Default (neither supplied):** List the 50 most recently updated runs
    (`updateTime DESC`) with Step 2's fast 1-RPC listing.

### Step 1: Resolve and Normalize the Region

1.  **Derive `{region}` and strip compute zone suffixes:** Take `{region}` from
    the user's input or from the relevant orchestrator resource (GKE cluster
    location, Cluster Director Slurm cluster location, or Compute Engine VM
    zone). The Cluster Director API accepts regions only and rejects compute
    zones (for example, normalize `europe-west4-a` to `europe-west4`).
2.  **Follow the strict explicit-region rule:**
    -   If the user supplied an **explicit region/zone** or identified a
        cluster/VM in a specific location, then query **only** that normalized
        region. **NEVER** silently fall back to `us-central1` on zero results,
        because masking an empty region can return unrelated runs from another
        location.
    -   Only when neither a location nor a cluster/VM resource was supplied,
        check `gcloud config get compute/region` (defaulting to `us-central1`
        and retrying `us-central1` on zero results only for unlocated standalone
        SDK runs).

### Step 2: Discover and Map the `MachineLearningRun`

*(Skip Step 2 if the user already provided `{run_id}`.)*

1.  **Default fast listing (1 RPC):**
    The API already sorts runs by `updateTime DESC`. Omit `--sort-by` on
    default listings because passing `--sort-by` or `--filter` causes `gcloud`
    to paginate through all runs client-side instead of returning a single page:

    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
    gcloud alpha mldiagnostics machine-learning-run list \
      --location={region} \
      --project={project_id} \
      --page-size=50 \
      --limit=50 \
      --format=json </dev/null
    ```

2.  **Filtered discovery (`--page-size=50` with `--limit=25`):**
    `gcloud alpha mldiagnostics machine-learning-run list` evaluates `--filter`
    **client-side** over a backend default page size of `10`. Pair `--filter`
    with `--page-size=50` and `--limit=25` to keep page sizes bounded while
    reducing round-trips relative to the default of `10`. For very large
    projects (`>= 2,000` runs), use the server-side REST escape hatch
    documented in [Filter Syntax and Pagination](references/filter-syntax.md).

    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
    gcloud alpha mldiagnostics machine-learning-run list \
      --location={region} \
      --project={project_id} \
      --page-size=50 \
      --filter='{camel_case_filter}' \
      --limit=25 \
      --format=json </dev/null
    ```

3.  **Enforce canonical schema rules:**
    -   **Filter on `runPhase`, NEVER `state`:** Use `runPhase=ACTIVE`,
        `runPhase=COMPLETED`, or `runPhase=FAILED`. The deprecated `state`
        field is never populated by the API and always returns zero matches.
    -   **Match orchestrator names accurately:** Valid live values are `GKE`,
        `SLURM`, and `CUSTOM`. Standalone Compute Engine GPU/TPU VMs emit
        `orchestrator=CUSTOM` with `workloadDetails.custom.*` (never `GCE`).
    -   Consult [Filter Syntax and Pagination](references/filter-syntax.md) for
        exact camelCase filter expressions and cross-run config comparisons,
        and [Workload and Target Mapping](references/workload-mapping.md) to
        match GKE, Slurm, or Compute Engine / Custom workloads and canonical
        `run_id` values.

### Step 3: Expand Run Inventory, Targets, and Profiler Sessions

Run all three read-only commands for the resolved `{run_id}`:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
gcloud alpha mldiagnostics machine-learning-run describe {run_id} \
  --location={region} \
  --project={project_id} \
  --format=json </dev/null

CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
gcloud alpha mldiagnostics profiler-target list \
  --machine-learning-run={run_id} \
  --location={region} \
  --project={project_id} \
  --format=json </dev/null

CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
gcloud alpha mldiagnostics profiler-session list \
  --machine-learning-run={run_id} \
  --location={region} \
  --project={project_id} \
  --format=json </dev/null
```

Extract and present a normalized inventory summary:

-   **Run metadata:** Canonical `run_id` (suffix of `name`), `displayName`,
    `orchestrator`, `runPhase`, `errorDetails`, `runSet`, `runGroup`,
    `artifacts.gcsPath`, `configs.hardwareConfigs`, `configs.softwareConfigs`,
    `tools[]`, and `continuousProfilingSweep`.
-   **Targets (live vs. persisted):**
    -   For `ACTIVE` runs, report live capture targets from
        `profiler-target list` (`name` suffix = target ID / GKE pod name;
        `hostname` = node/VM hostname; `nodeIndex`).
    -   For `COMPLETED` or `FAILED` runs, `profiler-target list` returns `[]`.
        Fall back to persisted `workloadDetails.targets[]` from
        `machine-learning-run describe` (`displayName`, `hostname`,
        `instanceId`, `state`, `zone`).
-   **Profiler sessions:** List `name`, `kind`, `state`, `createTime`,
    `autoCaptured` (distinguish auto-captured degradation traces from manual
    captures), `storageFolderUri`, `dashboardUri`, `analysisExecution`, and
    `analysisReport`. For disaggregated RL runs, separate `actor_invocation_*`
    and `rollout_invocation_*` sessions (see
    [Workload and Target Mapping](references/workload-mapping.md)).
-   **Cloud Console deep links (run details page):**
    -   Cluster Director (Slurm, Compute Engine / Custom VMs, and general runs):
        `https://console.cloud.google.com/cluster-director/diagnostics/details/{region}/{run_id}?project={project_id}`
    -   GKE AI/ML (GKE runs):
        `https://console.cloud.google.com/kubernetes/aiml/run/{region}/{run_id}?project={project_id}`

### Step 4: Verify Completeness and Respect Discovery Boundaries

Verify before replying:
-   [ ] Zone normalized to parent region without unauthorized `us-central1` fallback.
-   [ ] Canonical `run_id`, `runPhase`, `orchestrator`, and `artifacts.gcsPath` reported.
-   [ ] Persisted `workloadDetails.targets[]` checked whenever `profiler-target list` is `[]`.
-   [ ] Every session lists `storageFolderUri`, `dashboardUri`, and `autoCaptured` status.

Transition cleanly to the matching sibling skill rather than exceeding discovery
scope:

| User Need or Discovery Finding | Next Step / Target Skill | Identifiers to Pass |
| :--- | :--- | :--- |
| `runPhase == FAILED`, non-empty `errorDetails`, hang/slowdown investigation, or root-cause analysis | Report verbatim `errorDetails`, state that root-cause diagnosis is out of scope for `mldiagnostics-mlrun-discovery`, and hand off to `mldiagnostics-run-analysis` (for GKE TPU hangs or slowdowns see also `gke-ai-troubleshooting-tpu-mxla-hang` / `gke-ai-troubleshooting-tpu-performance-degradation` or [GKE Workload Monitoring](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/workload-monitoring.md), and for Slurm or Compute Engine see [View ML Diagnostics runs](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/view-runs.md)) | `{run_id}`, `{region}`, `{project_id}`, `workloadDetails` |
| Trigger a new on-demand, continuous, or snapshot profile capture | Transition directly to `mldiagnostics-profile-capture` (or see [Managed profiling with XProf](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/xprof.md)) | `{run_id}`, `{region}`, `{project_id}`, live target IDs |
| Import or scan existing `.xplane.pb` traces already stored in Cloud Storage or local disk | Transition directly to `mldiagnostics-byo-profile` (or see [ML Diagnostics CLI reference](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md)) | `{project_id}`, `{region}`, GCS or local trace path |
| API disabled, IAM denied, missing charts, or daemon not registering targets | Transition directly to `mldiagnostics-infra-setup` (or see [ML Diagnostics overview](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/overview.md)) | `{project_id}`, target orchestrator |

**NEVER** execute or prescribe `monitored-events list`/`describe` or agentic AI
profile analysis commands inside this discovery skill—and do not load sibling
skill workflows to run root-cause analysis on a failed run during discovery;
finish the discovery report (surfacing `runPhase`, verbatim `errorDetails`, and
`artifacts.gcsPath`) and hand off `{run_id}`, `{region}`, `{project_id}`, and
`workloadDetails` to `mldiagnostics-run-analysis` instead.

## Read-Only Scope

Discovery commands are strictly read-only, create no billable resources, and do
not modify or delete `MachineLearningRun` records.

## Official Documentation

-   [ML Diagnostics overview](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/overview.md)
-   [ML Diagnostics CLI reference](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md)
-   [View ML Diagnostics runs](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/view-runs.md)
-   [GKE Workload Monitoring](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/workload-monitoring.md)
-   [Managed profiling with XProf](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/xprof.md)
