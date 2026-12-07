# Workload, Target, and Session Mapping Reference

## Table of Contents

-   [1. Orchestrator `workloadDetails` Mapping](#1-orchestrator-workloaddetails-mapping) (lines 11–46)
-   [2. Live vs. Persisted Target Disambiguation](#2-live-vs-persisted-target-disambiguation) (lines 48–60)
-   [3. Canonical `run_id` vs. `displayName`](#3-canonical-run_id-vs-displayname) (lines 62–72)
-   [4. Disaggregated RL Profiler Sessions](#4-disaggregated-rl-profiler-sessions) (lines 74–85)
-   [5. PyTorch-TPU Session Folder Timestamp Splitting](#5-pytorch-tpu-session-folder-timestamp-splitting) (lines 87–95)

## 1. Orchestrator `workloadDetails` Mapping

Each `MachineLearningRun` records orchestrator-specific workload metadata under
`workloadDetails` (camelCase JSON returned by `gcloud --format=json`).

### GKE (`orchestrator: "GKE"`)

| Field (`workloadDetails.gke.*`) | Description | Example |
| :--- | :--- | :--- |
| `id` | Kubernetes workload name | `maxtext-v6e-train` |
| `namespace` | Kubernetes namespace | `ml-training` |
| `cluster` | Full or short GKE cluster resource name | `projects/my-project/locations/us-central1/clusters/my-cluster` |
| `kind` | Kubernetes workload kind | `JobSet`, `Job`, `LeaderWorkerSet`, `StatefulSet`, `RayCluster`, `RayJob`, `Deployment` |
| `parentWorkload` | Parent controller name when spawned by a higher-level job | `my-rayjob-01` |
| `labels` | Kubernetes workload label map | `{"app": "llm-train"}` |

### Slurm / Cluster Director (`orchestrator: "SLURM"`)

| Field (`workloadDetails.slurm.*`) | Description | Example |
| :--- | :--- | :--- |
| `jobId` | Slurm job ID (`SLURM_JOB_ID`, stored as a string) | `"42"` |
| `cluster` | Full Slurm cluster resource name (`projects/{project_id}/locations/{location}/clusters/{cluster}`) | `projects/my-project/locations/us-central1/clusters/ml-slurm-01` |
| `displayName` | Slurm job name or user label | `pretrain-70b` |
| `submitTime` | ISO-8601 job submission timestamp | `2026-11-20T04:15:00Z` |

### Compute Engine and Custom Orchestrators (`orchestrator: "CUSTOM"`)

Standalone Compute Engine GPU/TPU VMs and custom orchestrators emit
`orchestrator: "CUSTOM"` with `workloadDetails.custom.*` (the `gcloud` CLI and
SDK accept `custom`, `gke`, and `slurm`, not `gce`).

| Field (`workloadDetails.custom.*`) | Description | Example |
| :--- | :--- | :--- |
| `id` | Custom or VM workload identifier (`RUN_WORKLOAD_ID` / `--custom-workload-id`) | `train-vm-group-01` |
| `displayName` | Human-readable workload label | `train-vm-01` |
| `createTime` | ISO-8601 workload creation timestamp | `2026-11-20T06:00:00Z` |

## 2. Live vs. Persisted Target Disambiguation

ML Diagnostics exposes node/pod topology in two different places with distinct
lifetimes and field semantics:

| Aspect | Live Capture Targets (`profiler-target list`) | Persisted Workload Targets (`describe` → `workloadDetails.targets[]`) |
| :--- | :--- | :--- |
| **Populated on `ACTIVE` runs** | Yes (when daemon / profiler server registered) | Yes |
| **Populated on `COMPLETED` / `FAILED` runs** | **No** (always returns `[]`) | **Yes** (retains historical host/pod topology) |
| **Primary target identifier** | Resource suffix of `name` (for example, GKE pod name or target ID) | `displayName` (pod name on GKE, Slurm node name, or VM hostname) |
| **Host / VM name** | `hostname` (underlying Compute Engine node or VM hostname) | `hostname` (underlying Compute Engine node or VM hostname) |
| **Additional fields** | `nodeIndex` | `instanceId`, `state`, `zone` |
| **When to use** | Pass target IDs (`name` suffix) when capturing live on-demand or continuous profiles | Report historical host/pod topology and map instance IDs on finished runs |

## 3. Canonical `run_id` vs. `displayName`

-   On GKE (with Workload Monitoring or SDK injection) and Slurm clusters, ML
    Diagnostics assigns a generated unique `run_id` (often a 64-character hex
    identifier) as the resource suffix in `name`
    (`projects/{project_id}/locations/{region}/machineLearningRuns/{run_id}`),
    while preserving the human-chosen run string in `displayName`.
-   Do **not** assume the user's run name equals `{run_id}`. Search by
    `displayName` or `workloadDetails.*` first, then extract the canonical
    `{run_id}` from `name` (everything after `/machineLearningRuns/`) before
    calling `describe`, `profiler-target list`, or `profiler-session list`.

## 4. Disaggregated RL Profiler Sessions

Reinforcement learning workloads (such as MaxText, Tunix, or Pathways RL loops)
often separate policy training workers from rollout/sampling workers within the
same run or run group. When summarizing `profiler-session list` output:

-   Group sessions prefixed with **`actor_invocation_*`** as policy training /
    learner captures.
-   Group sessions prefixed with **`rollout_invocation_*`** as rollout /
    generation sampler captures.
-   Report `autoCaptured: true` separately from manual captures so operators
    can distinguish degradation-triggered traces from ad-hoc profiles.

## 5. PyTorch-TPU Session Folder Timestamp Splitting

On PyTorch-TPU (`torch_tpu`) runs, custom `session_id` names may not yet be
honored in the Cloud Storage folder layout: traces are written under stop-time
timestamp directories. When a multi-rank capture finishes across a one-second
wall-clock boundary, workers can split into two adjacent timestamped session
entries in `profiler-session list`. Report both adjacent `storageFolderUri`
paths if their `createTime` values are within a few seconds of each other and
the rank count appears split.
