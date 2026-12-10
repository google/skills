# GCS Scanned Layout and Edge Cases for BYO Profiles

Reference guide for Cloud Storage trace layout, scanner filtering rules, edge
cases, cross-project Hypercompute P4SA IAM bindings, and rescanning behavior on
Bring-Your-Own-Profile (`list_existing_sessions_only=true`) `MachineLearningRun`
resources.

## Table of Contents

-   [1. Zero-Copy vs. Staging Decision Matrix](#1-zero-copy-vs-staging-decision-matrix) (lines 18-30)
-   [2. Supported Trace File Filter and Multi-Host Layout](#2-supported-trace-file-filter-and-multi-host-layout) (lines 31-65)
-   [3. Verified Backend Scanner Edge Cases](#3-verified-backend-scanner-edge-cases) (lines 66-118)
-   [4. Cross-Project and Restricted Bucket P4SA Permissions](#4-cross-project-and-restricted-bucket-p4sa-permissions) (lines 119-148)
-   [5. Rescanning, Immutability, and Safe Teardown](#5-rescanning-immutability-and-safe-teardown) (lines 149-179)

---

## 1. Zero-Copy vs. Staging Decision Matrix

When `labels.list_existing_sessions_only` is `"true"`, the backend scans
`--gcs-path` verbatim without appending `{run_id}/plugins/profile/`. Always
choose the least-intrusive path:

| Trace Location | Recommended Action | Why |
| :--- | :--- | :--- |
| Accessible GCS subdirectory (`gs://{bucket}/{prefix}/...`) | **Zero-copy direct `--gcs-path`** (no `gcloud storage cp`, no staging script) | Avoids duplicate storage cost and egress; scanner reads existing folders in place. |
| Local disk (`/path/to/traces/...`) | Stage with `scripts/stage_byo_profile.sh --dry-run` -> confirm -> upload to `gs://{dest_bucket}/{prefix}/{session_id}/` | Managed XProf reads traces exclusively from Cloud Storage. |
| Bare GCS bucket root (`gs://{bucket}/*.xplane.pb`) | Stage into a named subdirectory (`gs://{bucket}/{prefix}/{session_id}/`) | Bucket-root `.xplane.pb` objects produce a broken `"."` parent path in the scanner (see Section 3). |
| Cross-project or restricted GCS bucket | Prefer granting P4SA bucket access (Section 4); stage into a local-project bucket only if cross-project IAM cannot be granted | Avoids copying large multi-host traces unless org policy blocks cross-project IAM. |

## 2. Supported Trace File Filter and Multi-Host Layout

The BYO scanner filters GCS objects strictly by the **`.xplane.pb`** filename
suffix (`strings.HasSuffix(objectName, ".xplane.pb")`):

-   **Indexed:** `*.xplane.pb` (standard XProf / TensorFlow / JAX / PyTorch-TPU
    XSpace protobuf traces).
-   **Ignored by the scanner (will NOT create a session by themselves):**
    -   `.pftrace.gz` (Perfetto trace archives)
    -   `.pt.trace.json` / `.trace.json.gz` (Chrome / PyTorch Kineto JSON)
    -   `.hlo_proto.pb` (standalone XLA HLO protos without a sibling `.xplane.pb`)
    -   `.op_stats_v2.pb` / `.memory_profile.json.gz` (derived cache artifacts)

### Multi-Host Session Layout

Place all host files belonging to the **same** profiling session inside one
session subdirectory with **distinct host-prefixed filenames**:

```text
gs://{bucket}/{narrow_prefix}/
  step-500/
    host-0.xplane.pb
    host-1.xplane.pb
  step-1000/
    host-0.xplane.pb
    host-1.xplane.pb
```

If every host originally wrote the same filename (for example,
`rank0/trace.xplane.pb` and `rank1/trace.xplane.pb`), rename them to distinct
host prefixes (`rank0.xplane.pb`, `rank1.xplane.pb`) before placing them into a
single session folder so they do not overwrite one another.
`scripts/stage_byo_profile.sh` detects duplicate basenames across subdirectories
and exits with code `2` before uploading.

## 3. Verified Backend Scanner Edge Cases

### 3.1 Bucket-Root `.xplane.pb` Files Produce a Broken `"."` Session

When a `.xplane.pb` object sits directly at `gs://{bucket}/trace.xplane.pb`
(no subdirectory) and `--gcs-path=gs://{bucket}` is used, deriving the parent
folder returns `"."`, producing a broken `storageFolderUri` (`gs://{bucket}/.`)
that fails to render in managed XProf.

**Fix:** Always stage bucket-root `.xplane.pb` objects into at least one
subdirectory (`gs://{bucket}/{prefix}/{session_id}/`) and pass
`--gcs-path=gs://{bucket}/{prefix}`.

### 3.2 Duplicate Leaf Directory Names Collide on `sessionID`

The scanner derives each session ID from the **leaf directory basename**
(`filepath.Base(dir)`). If two nested paths under the same `--gcs-path` share a
leaf folder name — for example:

```text
gs://{bucket}/experiments/run-a/step-100/host0.xplane.pb
gs://{bucket}/experiments/run-b/step-100/host0.xplane.pb
```

both map to session ID `step-100` and collide in the session map.

**Fix:** Either pass a narrower `--gcs-path` per run
(`gs://{bucket}/experiments/run-a`) or give each session folder a unique leaf
name (`run-a-step-100`, `run-b-step-100`).

### 3.3 30-Second GCS Listing Timeout Silently Returns Empty `[]`

The backend enforces a **30-second** Cloud Storage listing timeout
(`storageCallTimeout`). If a broad `--gcs-path` (such as an entire bucket root
with tens of thousands of checkpoints or logs) exceeds 30 seconds
(`DeadlineExceeded`), the scanner silently returns an **empty session list
(`[]`)** instead of an error.

**Fix:** Narrow `--gcs-path` to the tightest parent directory containing only
the target profile folders (for example,
`gs://{bucket}/experiments/exp-42/profiles` instead of `gs://{bucket}`).

### 3.4 Empty `dashboardUri` While XProf Proxy Is `STATE_PROVISIONING`

Immediately after `machine-learning-run create`, the managed XProf proxy may
still be starting (`STATE_PROVISIONING`). During provisioning,
`profiler-session list` returns discovered `KIND_SCANNED` sessions with
`storageFolderUri` populated and `dashboardUri: ""`.

**Fix:** Wait briefly and re-run `profiler-session list`. Once the XProf tool
reaches `STATE_ACTIVE`, `dashboardUri` is populated automatically on the live
list response.

## 4. Cross-Project and Restricted Bucket P4SA Permissions

During `machine-learning-run create`, the backend verifies bucket readability
(`storage.buckets.get`) using the target project's **Hypercompute Cluster
Service Agent (P4SA)**:

```text
service-{project_number}@gcp-sa-hypercomputecluster.iam.gserviceaccount.com
```

Managed XProf also writes derived summary/cache files (such as `op_stats`) into
the trace bucket. When the bucket lives in another project or has restricted
IAM, grant both `roles/storage.bucketViewer` (for `storage.buckets.get`) and
`roles/storage.objectUser` (for reading `.xplane.pb` and writing XProf caches).
Always obtain explicit user confirmation before executing these commands:

```bash
# 1. Look up the numeric project number for the project hosting the BYO run:
gcloud projects describe {project_id} --format="value(projectNumber)"

# 2. Grant bucket metadata read and object read/write access to the P4SA:
gcloud storage buckets add-iam-policy-binding gs://{trace_bucket} \
  --member="serviceAccount:service-{project_number}@gcp-sa-hypercomputecluster.iam.gserviceaccount.com" \
  --role="roles/storage.bucketViewer"

gcloud storage buckets add-iam-policy-binding gs://{trace_bucket} \
  --member="serviceAccount:service-{project_number}@gcp-sa-hypercomputecluster.iam.gserviceaccount.com" \
  --role="roles/storage.objectUser"
```

## 5. Rescanning, Immutability, and Safe Teardown

-   **Automatic rescanning:** `profiler-session list` scans `--gcs-path` live
    whenever the XProf tool is `ACTIVE` or `PROVISIONING`. Uploading new
    session subdirectories under the existing `--gcs-path` surfaces new
    `KIND_SCANNED` sessions on the next `profiler-session list` call without
    creating a new `MachineLearningRun`.
-   **`COMPLETED` phase immutability:** BYO runs
    (`list_existing_sessions_only=true`) are forced to `runPhase: COMPLETED` at
    creation time and keep `orchestrator: ORCHESTRATOR_UNSPECIFIED`. Live
    captures (`profiler-session capture`) and `start-continuous-profiling` fail
    with `FAILED_PRECONDITION`, and full-resource updates require matching
    `etag` and cannot mutate `orchestrator` or re-activate a `COMPLETED` run. To
    change `--gcs-path`, create a new BYO run (and optionally delete the old
    one).
-   **Safe metadata teardown (leaves GCS traces intact):**

    ```bash
    gcloud alpha mldiagnostics machine-learning-run delete {run_id} \
      --location={region} \
      --project={project_id} \
      --force
    ```

    Pass `--force` so the backend deletes both the `MachineLearningRun` and its
    child `ProfilerSession` metadata rows; Cloud Storage trace objects under
    `--gcs-path` are **not** deleted. When executing teardown directly after
    explicit user confirmation, pass `--quiet` (alongside
    `CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` per `references/attribution.md`) so
    `gcloud` does not block on its interactive `Do you want to continue (Y/n)?`
    prompt, while omitting both from copy-pasteable user commands.
