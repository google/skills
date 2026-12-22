---
name: mldiagnostics-byo-profile
description: >-
  Opens and imports existing standalone XProf .xplane.pb trace files from Cloud
  Storage (GCS) or local disk into managed Cloud XProf as Bring-Your-Own-Profile
  (BYO) runs using gcloud alpha mldiagnostics. Use when viewing offline TPU or
  GPU .xplane.pb traces in managed XProf without a live workload, staging local
  or bucket-root traces into a scanned GCS prefix, fixing empty scanned session
  lists, 30-second timeouts, or P4SA GCS permission errors, or cleaning up
  imported BYO runs. Don't use for live profiling on active training runs (use
  mldiagnostics-profile-capture), failure, hang, or automated profile analysis
  (use mldiagnostics-run-analysis), deep HLO/roofline analysis, discovering
  existing training runs (use mldiagnostics-mlrun-discovery), or cluster and
  daemon setup (use mldiagnostics-infra-setup).
metadata:
  version: "0.1.1"
  category: AiAndMachineLearning
  publisher: google
---

# Import Bring-Your-Own (BYO) Profiles into Google Cloud ML Diagnostics

Register existing standalone `.xplane.pb` XProf trace files from **Cloud
Storage** (zero-copy preferred) or **local disk** into managed Cloud XProf as
read-only `MachineLearningRun` records (`list_existing_sessions_only=true`,
`KIND_SCANNED`) using the **Cluster Director API**
(`hypercomputecluster.googleapis.com`).

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Scope Boundaries

This skill (`mldiagnostics-byo-profile`) covers **only** importing existing
standalone `.xplane.pb` traces into managed Cloud XProf as read-only BYO runs
(`list_existing_sessions_only=true`), staging local or bucket-root traces when
required, diagnosing GCS scanning / P4SA / provisioning edge cases, and tearing
down imported BYO runs. Decline out-of-scope requests directly:

-   **Live on-demand, continuous, or snapshot profile capture:** Out of scope —
    BYO runs are created in `COMPLETED` phase and reject live capture with
    `FAILED_PRECONDITION`. Transition directly to
    `mldiagnostics-profile-capture` for live profiling on active workloads.
-   **Run-failure, hang, slowdown, `MonitoredEvent`, or automated `/analysis`
    diagnosis:** Out of scope — if `{run_id}` is not yet known, transition to
    `mldiagnostics-mlrun-discovery` first; otherwise transition directly to
    `mldiagnostics-run-analysis` with `{project_id}`, `{region}`, and `{run_id}`
    (plus optional post-import `storageFolderUri` and `dashboardUri` if already
    known).
-   **Deep HLO, roofline, memory, or trace bottleneck analysis:** Out of scope —
    direct the user to open `dashboardUri` in Cloud XProf or use an XProf trace
    analysis workflow.
-   **Discovering or inspecting existing training runs:** Transition directly to
    `mldiagnostics-mlrun-discovery`.
-   **Project, IAM, Log Analytics, or cluster/VM daemon onboarding:** Transition
    directly to `mldiagnostics-infra-setup`.

## Prerequisites

Verify these prerequisites before importing traces:

1.  **Google Cloud CLI (`gcloud`) with `alpha` component (Cloud SDK
    `594.0.0+`):** Probe availability non-interactively without triggering an
    auto-install:

    ```bash
    CLOUDSDK_CORE_DISABLE_PROMPTS=0 gcloud alpha mldiagnostics --help </dev/null
    ```

    This flag combination prevents silent `alpha` auto-install when
    `CLOUDSDK_CORE_DISABLE_PROMPTS=1` and avoids TTY prompt hangs.
    -   **Explicit confirmation and immediate stop when missing:** **NEVER**
        install `gcloud` or run `gcloud components install alpha` autonomously.
        If `gcloud` or the `alpha` component is missing, **STOP immediately**
        before running `gcloud storage ls`, reading further references, or
        executing any workflow steps:
        1.  Report that `gcloud` or the `alpha` component is missing.
        2.  Ask the user for **explicit confirmation** before running
            `gcloud components install alpha --quiet`, explicitly noting that
            if `gcloud` was installed via a system package manager (such as APT
            or DNF), the `alpha` component must be installed through that
            package manager instead (for full installation flows, defer to the
            `gcloud` skill or the
            [Google Cloud CLI installation guide](https://docs.cloud.google.com/sdk/docs/install-sdk.md)).
        3.  **Do NOT** proactively recommend IAM role bindings (such as
            `roles/hypercomputecluster.editor`, `roles/storage.bucketViewer`, or
            `roles/storage.objectUser`) or fabricate run/session results when
            the CLI check failed before reaching the API.
        4.  If the user asks for copy-pasteable commands to run in another
            environment (such as Cloud Shell), show those commands without
            executing live import steps.
2.  **Launch stage and API/CLI track:** The `MachineLearningRun` and
    `ProfilerSession` API (`hypercomputecluster.googleapis.com/v1alpha`) and CLI
    (`gcloud alpha mldiagnostics`) currently require the `alpha` track.
3.  **Authentication, project, region, billing, API, and IAM:**
    -   For authentication (`gcloud auth login`,
        `gcloud auth application-default login`, or service account
        impersonation over downloaded JSON keys), defer to the `gcloud` and
        `google-cloud-recipe-auth` skills.
    -   Pass an alphanumeric `--project={project_id}` (never a numeric project
        number) and a regional `--location={region}` (never a compute zone;
        normalize zones such as `europe-west4-a` to `europe-west4`, and never
        silently fall back to `us-central1` when an explicit location was
        supplied). When no region is supplied, recommend `us-central1` and link
        [Google Cloud locations](https://cloud.google.com/about/locations).
    -   Confirm an active billing account is attached to `{project_id}`.
    -   Only if a command fails with `SERVICE_DISABLED`, ask explicit user
        confirmation before running:

        ```bash
        gcloud services enable hypercomputecluster.googleapis.com --project={project_id}
        ```

    -   Run read-only validation commands before recommending IAM changes. Only
        if run or session operations return `PERMISSION_DENIED`:
        -   Caller identity needs **`roles/hypercomputecluster.editor`** on
            `{project_id}`.
        -   For `storage.buckets.get` or cross-project / restricted bucket
            access errors, the target project's Hypercompute Cluster service
            agent
            (`service-{project_number}@gcp-sa-hypercomputecluster.iam.gserviceaccount.com`)
            needs **`roles/storage.bucketViewer`** and
            **`roles/storage.objectUser`** on the trace bucket (see
            [GCS Scanned Layout and Edge Cases](references/gcs-scanned-layout.md)).

## Workflow

Execute these steps in strict order. Load
[GCS Scanned Layout and Edge Cases](references/gcs-scanned-layout.md) whenever
diagnosing empty session lists, bucket-root files, multi-host layout collisions,
cross-project P4SA permissions, or `STATE_PROVISIONING` delays.

### Step 1: Inspect Source and Choose Zero-Copy Direct GCS vs. Staging

Always prefer **zero-copy direct GCS scanning** when `.xplane.pb` files already
live under a subdirectory prefix in an accessible Cloud Storage bucket:

1.  **Zero-copy direct GCS (DEFAULT — NEVER copy or run
    `stage_byo_profile.sh`):** If the traces are already at
    `gs://{bucket}/{narrow_prefix}` (at least one subdirectory below the bucket
    root) and accessible to the project's Hypercompute service agent, validate
    `.xplane.pb` presence read-only:

    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-byo-profile)" \
    gcloud storage ls -r "gs://{bucket}/{narrow_prefix}/**.xplane.pb" \
      --project={project_id}
    ```

    -   Pass the **narrowest** GCS prefix that holds the desired session
        folders. Scanning a huge bucket root or broad parent prefix can hit the
        backend's 30-second GCS listing timeout (`DeadlineExceeded`), which
        silently returns an empty session list (`[]`).
    -   The backend scanner strictly indexes files ending in **`.xplane.pb`**
        and ignores `.pftrace.gz`, `.pt.trace.json`, `.hlo_proto.pb`, and
        `.op_stats_v2.pb`.
2.  **Deterministic staging (ONLY for local disk, bare bucket root, or
    inaccessible cross-project buckets):**
    Use `scripts/stage_byo_profile.sh` **only** when traces are on local disk,
    sitting directly at a bare bucket root (`gs://{bucket}/*.xplane.pb`, which
    causes a broken `"."` folder path in the scanner), or stored in a
    cross-project bucket where granting P4SA bucket access is not feasible.
    -   **Always preview with `--dry-run` first:**

        ```bash
        bash scripts/stage_byo_profile.sh \
          --source {local_path_or_gs_uri} \
          --dest-gcs gs://{dest_bucket}/{prefix} \
          --session-id {session_slug} \
          --project {project_id} \
          --dry-run
        ```

        Pass `--no-attribution` if the user opted out of usage attribution.
        Inspect the JSON output (`files_found`, `session_folder_uri`,
        `gcs_path`, `warnings`) and resolve any exit-code `2` validation error
        (missing `.xplane.pb` files or duplicate multi-host basenames).
    -   **Explicit confirmation gate:** Before uploading to Cloud Storage, show
        the target `session_folder_uri` and file count and obtain **explicit
        user confirmation**, then re-run `scripts/stage_byo_profile.sh` without
        `--dry-run`.

### Step 2: Create the Read-Only BYO `MachineLearningRun`

Obtain **explicit user confirmation** before executing
`machine-learning-run create` (unless the user explicitly requested execution in
their prompt). Choose a descriptive positional `{run_id}` (for example,
`byo-{slug}-{YYYYMMDD-HHMMSS}`) and `--display-name`:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-byo-profile)" \
gcloud alpha mldiagnostics machine-learning-run create {run_id} \
  --location={region} \
  --project={project_id} \
  --gcs-path=gs://{bucket}/{narrow_prefix} \
  --display-name={display_name} \
  --tools=xprof \
  --labels="created_by=cli,list_existing_sessions_only=true" \
  --format=json
```

**Strict BYO guardrails:**

-   **ALWAYS omit `--orchestrator`** and all `--gke-*`, `--slurm-*`, and
    `--custom-*` flags. Omitting them leaves `orchestrator` as
    `ORCHESTRATOR_UNSPECIFIED` (immutable after creation); never mislabel
    standalone BYO traces as `CUSTOM`.
-   **`list_existing_sessions_only=true`** tells the backend to scan
    `--gcs-path` verbatim (without appending `{run_id}/plugins/profile/`) and
    forces `runPhase: COMPLETED` (immutable; no live captures or updates).
-   If `machine-learning-run create` fails with `PERMISSION_DENIED` on
    `storage.buckets.get`, look up the project number (`gcloud projects describe
    {project_id} --format="value(projectNumber)"`) and follow the P4SA IAM
    remediation in
    [GCS Scanned Layout and Edge Cases](references/gcs-scanned-layout.md).

### Step 3: Discover `KIND_SCANNED` Sessions and Return Managed XProf URIs

List the scanned sessions under the BYO run:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-byo-profile)" \
gcloud alpha mldiagnostics profiler-session list \
  --machine-learning-run={run_id} \
  --location={region} \
  --project={project_id} \
  --format=json
```

Report every discovered session's `name`, `kind` (`KIND_SCANNED`),
`storageFolderUri`, `dashboardUri`, and the Cluster Director run details Console
deep link:

```text
https://console.cloud.google.com/cluster-director/diagnostics/details/{region}/{run_id}?project={project_id}
```

Handle post-create edge cases immediately:

-   **`dashboardUri` is empty (`""`):** The managed XProf proxy for the run is
    still `STATE_PROVISIONING`. Wait briefly and re-run `profiler-session list`
    — `dashboardUri` populates automatically once the XProf tool reaches
    `STATE_ACTIVE`.
-   **Empty session list (`[]`):** Verify that at least one `*.xplane.pb` file
    exists in a subdirectory under `--gcs-path` (non-`.xplane.pb` files are
    ignored) and that `--gcs-path` is narrow enough not to trigger the 30-second
    `DeadlineExceeded` listing timeout.
-   **Rescanning future uploads:** New `.xplane.pb` session folders added later
    under the same `--gcs-path` appear automatically on subsequent
    `profiler-session list` calls without recreating the run (avoid duplicate
    leaf folder names across nested paths, because the scanner keys sessions by
    leaf directory basename).

### Step 4: Verify, Handle Cost Awareness, Teardown, and Hand Off

Run this verification checklist before closing:

-   [ ] Zone normalized to parent region without unauthorized `us-central1`
    fallback.
-   [ ] Existing accessible GCS prefixes used zero-copy directly (no
    unnecessary `gcloud storage cp` or staging script).
-   [ ] Local, bucket-root, or cross-project staging ran `--dry-run` first and
    obtained explicit user confirmation before uploading.
-   [ ] `machine-learning-run create` omitted `--orchestrator` and all workload
    detail flags, set `--tools=xprof`, and passed
    `--labels="created_by=cli,list_existing_sessions_only=true"`.
-   [ ] `profiler-session list` returned `KIND_SCANNED` sessions with
    `storageFolderUri`, `dashboardUri` (re-polled if `STATE_PROVISIONING`), and
    the Console link.

## Cost Awareness and Teardown

Point users to official pricing pages rather than hardcoding rates (an active
billing account is required even when usage stays within free tiers):

-   [Cloud Storage pricing](https://cloud.google.com/storage/pricing) — trace
    storage and managed XProf cache objects stored under the configured bucket
    incur standard Cloud Storage storage and operations charges.

Request **explicit user confirmation** before executing teardown commands:

-   **Delete the BYO `MachineLearningRun` metadata record:**

    ```bash
    gcloud alpha mldiagnostics machine-learning-run delete {run_id} \
      --location={region} \
      --project={project_id} \
      --force
    ```

    `--force` removes the `MachineLearningRun` and its child `ProfilerSession`
    metadata records cleanly while leaving your Cloud Storage `.xplane.pb` trace
    files completely intact. Because `--force` only instructs the API to delete
    child sessions and `gcloud` still prompts interactively
    (`Do you want to continue (Y/n)?`), agents executing teardown directly after
    explicit user confirmation should pass `--quiet` alongside
    `CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` (per `references/attribution.md`),
    while omitting both from copy-pasteable user commands.
-   **Delete staged Cloud Storage trace blobs (only if explicitly requested):**
    `gcloud storage rm -r {session_folder_uri} --project={project_id}`
    (irreversible; confirm separately before deleting user traces).

## Official Documentation

-   [Google Cloud CLI installation](https://docs.cloud.google.com/sdk/docs/install-sdk.md)
-   [ML Diagnostics overview](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/overview.md)
-   [Managed profiling with XProf](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/xprof.md)
-   [ML Diagnostics CLI reference](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md)
-   [View ML Diagnostics runs](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/view-runs.md)
