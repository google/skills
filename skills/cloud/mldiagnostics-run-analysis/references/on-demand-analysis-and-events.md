# On-Demand Analysis and Monitored Events Reference

Use this reference to trigger user-initiated `ON_DEMAND_ANALYSIS` checks, chain
`monitored-events list` with `monitored-events describe`, delete monitored event
records using `v1alpha` REST cleanup, and apply verified analyzer-boundary
guardrails for Google Cloud ML Diagnostics.

## Contents

-   [On-Demand Analysis CLI Flags and Rules](#on-demand-analysis-cli-flags-and-rules): Lines 15-70
-   [Listing and Describing Monitored Events](#listing-and-describing-monitored-events): Lines 71-124
-   [Delete a Monitored Event with REST](#delete-a-monitored-event-with-rest): Lines 125-151
-   [Analyzer-Boundary and False-Positive Guardrails](#analyzer-boundary-and-false-positive-guardrails): Lines 152-213

## On-Demand Analysis CLI Flags and Rules

User-triggered `ON_DEMAND_ANALYSIS` supports **GKE** runs only. Before
proposing `monitored-events create`, inspect `machine-learning-run describe` and
confirm `orchestrator == "GKE"` and a full `workloadDetails.gke.cluster`
resource path (`projects/{project}/locations/{location}/clusters/{cluster}`).
Slurm, Compute Engine / Custom, bring-your-own (BYO) runs, and runs with bare
cluster names lacking a full resource path fail with `FAILED_PRECONDITION`.

### Timing Semantics

-   **`performance` (`PERFORMANCE`):** Evaluates `ACTIVE` runs at request time
    (the workload must have started running on all nodes). For `COMPLETED` or
    `FAILED` runs, it anchors the evaluation window at `run.endTime` (available
    only for a limited time after the run ends).
-   **`slice-health` (`SLICE_HEALTH`):** Always checks slices as they are when
    the analysis runs (it does not anchor at `run.endTime`). Currently, it
    supports only running TPU7x workloads; deleted slices, TPU v6e workloads,
    and GPU workloads return `NOT_DETECTED`.

### `gcloud alpha mldiagnostics monitored-events create` Flags

| Flag | Accepted Values | Required | Notes |
| :--- | :--- | :--- | :--- |
| `{monitored_event_id}` (positional) | Regex `^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$` (1 to 63 chars) | Yes | Unique within the machine learning run (for example, `perf-check-20261217-120000`). Mapped to `monitoredEventId`. |
| `--machine-learning-run` | Canonical `{run_id}` | Yes | Target ML Diagnostics run identifier. |
| `--location` | Regional `{region}` | Yes | Must be a region such as `us-central1`, not a compute zone. |
| `--project` | Alphanumeric `{project_id}` | Yes | Pass per command instead of mutating global `gcloud` config. |
| `--analyzer-type` | `performance` or `slice-health` | Yes | Each request runs one analyzer group. Maps to `PERFORMANCE` or `SLICE_HEALTH` on `analyzerSpec.analyzerType`. |
| `--display-name` | Arbitrary display string | No | Defaults to `{monitored_event_id}` when omitted or blank. |

`--analyzer-type=performance` runs the performance analyzer suite together to
check TPU devices (throttling, thermals, and ICI links), HBM capacity and
bandwidth, host memory and CPU utilization, top-of-rack (ToR) networking, and
framework bottlenecks (Megascale transfer latency, PyGrain data loading, Orbax
asynchronous checkpointing). `--analyzer-type=slice-health` checks TPU slices
for unhealthy partitions and nodes that are not ready.

### Polling and Error Handling

`monitored-events create` returns as soon as the analysis starts (the backend
sets `monitoredEvent.type` to `ON_DEMAND_ANALYSIS` automatically). Poll
`monitored-events describe {monitored_event_id}` until `analysisExecution.phase`
reaches `SUCCEEDED` or `FAILED` (typically 1 to 10 seconds). Inspect
`analysisExecution.status` on failure and read findings from `analyzerReports`.

-   **`PERMISSION_DENIED`:** Creating a monitored event requires
    `hypercomputecluster.monitoredEvents.create`, which is included in
    `roles/hypercomputecluster.editor`. Route IAM remediation to
    `mldiagnostics-infra-setup` and fall back to existing
    `monitored-events list`, `monitored-events describe`, and
    `profiler-session list` results.
-   **`FAILED_PRECONDITION`:** Explain that `ON_DEMAND_ANALYSIS` supports GKE
    runs with full cluster metadata only, then proceed directly with existing
    monitored events, `errorDetails`, and profiler sessions.

## Listing and Describing Monitored Events

The `gcloud alpha mldiagnostics monitored-events list` command applies a client
response hook (`RemoveAnalyzerReports`) that clears `analyzerReports` to an
empty list on every returned item. Always follow `list` with
`monitored-events describe {event_id}` for every relevant event before drawing
conclusions.

```bash
gcloud alpha mldiagnostics monitored-events list \
  --machine-learning-run={run_id} \
  --location={region} \
  --project={project_id} \
  --format=json </dev/null

gcloud alpha mldiagnostics monitored-events describe {event_id} \
  --machine-learning-run={run_id} \
  --location={region} \
  --project={project_id} \
  --format=json </dev/null
```

### Public `MonitoredEvent.type` Values

| Event Type | Meaning | Priority Notes |
| :--- | :--- | :--- |
| `HANG` | Workload execution stalled or stopped responding. | High priority. Check `MXLA Hang Analyzer` codes before suggesting node actions. |
| `SLICE_DEGRADATION` | TPU slice health or partition degradation detected. | High priority. Verify node health evidence before suggesting replacement. |
| `PERFORMANCE_DEGRADATION` | Duty-cycle drop relative to baseline. | Subject to the 15-minute active warmup gate. |
| `TERMINATION` | Abnormal workload or pod termination. | Subject to suppression rules when other open events exist. |
| `ORCHESTRATOR_INTERRUPTION` | Node pool, slice, or orchestrator-level interruption. | Use this public enum in filters and reports. |
| `ON_DEMAND_ANALYSIS` | User-triggered `performance` or `slice-health` check. | Check `analysisExecution.phase` (`RUNNING`, `SUCCEEDED`, `FAILED`). |

### Common `analyzerReports[].analyzer` Names

Each entry in `analyzerReports[]` contains `analyzer`, `detectionState`
(`DETECTED` or `NOT_DETECTED`), `details`, `recommendedActions[]`
(`description`, `documentationUrl`), and optional `autoCaptureConfig` /
`autoCaptureDetails[]` (`profilerSession`, `state`, `createTime`). Exact
analyzer names emitted by the backend include:

-   `ICI Link Analyzer`
-   `ToR Uplink Congestion`
-   `PyGrain Data Analyzer`
-   `Async Checkpointing Analyzer`
-   `MXLA Hang Analyzer`
-   `SliceHealthAnalyzer`
-   `HBM Capacity Analyzer`
-   `Host Memory Utilization Analyzer`
-   `CPU Utilization Analyzer`

Always group `DETECTED` entries separately from `NOT_DETECTED` entries so the
user sees both confirmed findings and ruled-out hardware or fabric causes.

## Delete a Monitored Event with REST

The `gcloud alpha mldiagnostics monitored-events` group has no `delete`
subcommand. To remove a monitored event record after explicit user confirmation
(requires `hypercomputecluster.monitoredEvents.delete` from
`roles/hypercomputecluster.editor`), first validate every path segment against
strict identifier allowlists (rejecting `.`, `..`, `/`, `?`, `#`, quotes, and
whitespace) before interpolating into a mutating URL:

-   `{project_id}`: `^[a-z][-a-z0-9]{4,28}[a-z0-9]$`
-   `{region}`: `^[a-z]+-[a-z]+[0-9]+$`
-   `{run_id}`: `^[A-Za-z0-9][A-Za-z0-9._-]{0,255}$` (must not be `.` or `..`)
-   `{monitored_event_id}`: `^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$`

Then follow [Usage Attribution](attribution.md) and call `v1alpha` REST
`DELETE` with `--proto =https --proto-redir =https`, passing the bearer token
via `curl --config -` on `stdin` (or a `0600` `mktemp` file passed to `-K` and
removed with `trap`, never on CLI `argv`):

```bash
curl -sS --proto =https --proto-redir =https -w "\n%{http_code}" -X DELETE \
  --config - \
  "https://hypercomputecluster.googleapis.com/v1alpha/projects/{project_id}/locations/{region}/machineLearningRuns/{run_id}/monitoredEvents/{monitored_event_id}" <<EOF
header = "Authorization: Bearer $(gcloud auth print-access-token)"
EOF
```

## Analyzer-Boundary and False-Positive Guardrails

Apply these four guardrails whenever interpreting monitored events so you never
produce false-healthy verdicts or destructive node recommendations.

### 1. 15-Minute `PERFORMANCE_DEGRADATION` Warmup Gate

Baseline duty-cycle comparison requires at least 15 minutes of active runtime.
When computing elapsed runtime from `createTime` and `endTime`, ignore the
sentinel value `"0001-01-01T00:00:00Z"` emitted by `machine-learning-run
describe` on active runs and compute elapsed time against the current timestamp
instead. If elapsed active runtime is under 15 minutes, or if the baseline duty
cycle is `0`, then zero `PERFORMANCE_DEGRADATION` events is **not** proof of
healthy performance.

### 2. `TERMINATION` Suppression Rule

The backend suppresses `TERMINATION` events in four situations:

1.  All workload pods reached a clean `Succeeded` exit (`CLEAN_EXIT`).
2.  The workload was deleted while running (`WORKLOAD_DELETED`).
3.  An open `HANG`, `SLICE_DEGRADATION`, or `ORCHESTRATOR_INTERRUPTION` event
    already covers the termination (`COVERED_BY_OPEN_EVENT`).
4.  No terminated instance mappings exist for the event (`NO_INSTANCE_MAPPINGS`).

Always inspect open `HANG`, `SLICE_DEGRADATION`, and `ORCHESTRATOR_INTERRUPTION`
events before assuming a missing `TERMINATION` event means the workload exited
cleanly.

### 3. `MXLA Hang Analyzer` Code Taxonomy and `UNKNOWN` Rule

Classify every `MXLA Hang Analyzer` outcome into one of four categories:

| Category | Reason Codes | Allowed Node Action |
| :--- | :--- | :--- |
| Compiler or HLO divergence | `DIFFERENT_MODULE`, `FINGERPRINT_MISMATCH`, `LAUNCHES_ORDER_INCONSISTENT` | **Never** cordon, drain, or replace nodes. Investigate software/compilation determinism and inspect HLO dumps. |
| Host queueing or input stall | `DATA_INPUT_STALL`, `PROGRAM_NOT_QUEUED` | **Never** cordon, drain, or replace nodes. Inspect input pipelines, PyGrain, and host threads. |
| Hardware or fabric fault | `BAD_TPU_CHIP`, `BAD_SC_CHIP`, `NETWORKING_ISSUE`, `ICI_ERROR`, `UNRECOVERABLE_ERROR` | Route to `gke-ai-troubleshooting-tpu-mxla-hang` to verify fault evidence and follow GKE-managed remediation. |
| Unknown or not detected | `UNKNOWN`, `UNKNOWN_CAUSE`, or `NOT_DETECTED` | **Never** cordon, drain, or replace nodes. Route to `gke-ai-troubleshooting-tpu-mxla-hang` and capture or inspect traces. |

For compiler divergence codes (`DIFFERENT_MODULE`, `FINGERPRINT_MISMATCH`,
`LAUNCHES_ORDER_INCONSISTENT`), link
[Dump HLO Computations](https://openxla.org/xla/hlo_dumps) alongside
`mldiagnostics-profile-capture` and `gke-ai-troubleshooting-tpu-mxla-hang`.

### 4. `SliceHealthAnalyzer` (`SLICE_HEALTH`) and Workload Bottleneck Guardrail

Never recommend blind node replacement when any of the following conditions
apply:

-   Only workload resource bottlenecks fire (`HBM Capacity Analyzer`,
    `Host Memory Utilization Analyzer`, or `CPU Utilization Analyzer`).
-   `SliceHealthAnalyzer` reports
    `Slice degradation was detected, but a potential cause was unable to be
    determined.`
    without verified node health evidence.
-   Pod exit status or container logs indicate software or user signal
    termination (`SI_USER` or `SIGKILL` application kills) rather than hardware
    faults.
-   The command would invoke `gcloud compute instance-groups managed` directly
    on GKE-managed node pools. Always route GKE node and slice remediation to
    the GKE-aware troubleshooting skills.
