# Live Profile Capture Troubleshooting

Use this reference to diagnose pre-flight blockers, empty target lists, exact
Cluster Director API error messages, and port `9999` or TorchTPU capture
failures without modifying user workload source code.

## Contents

-   [Backend Error Decision Table](#backend-error-decision-table): Lines 14-28
-   [Empty Profiler Targets Diagnosis](#empty-profiler-targets-diagnosis): Lines 29-51
-   [Port 9999 and TorchTPU Diagnostics](#port-9999-and-torchtpu-diagnostics): Lines 52-85
-   [Session Polling and Per-Target Failure Inspection](#session-polling-and-per-target-failure-inspection): Lines 86-101

## Backend Error Decision Table

| Exact API Error Pattern | Root Cause | Safe Remediation |
| :--- | :--- | :--- |
| `metric only run does not support profiler session creation` | Run has label `metric_only_run=true` (metrics-only workload). | Live profiling is unsupported on metric-only runs. Create a run with profiling enabled (see [ML Diagnostics SDK guide](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md)). |
| `Xprof tool is not enabled for run` | `tools[]` on the `MachineLearningRun` does not include `xprof` (where automatic XProf provisioning is not enabled). | Partial REST `updateMask=tools` is unsupported. Either run a full `gcloud alpha mldiagnostics machine-learning-run update` (preserving all existing fields alongside `--etag`, `--tools=xprof`, and `--gcs-path`) or re-create the run with `--tools=xprof` (CLI) / `on_demand_xprof=True` (SDK). |
| `run artifacts are not configured` | `artifacts.gcsPath` is empty on the `MachineLearningRun`. | Strictly required for `start-continuous-profiling` (default bucket auto-resolution does not run on continuous sweeps). Re-create or update the run with a Cloud Storage `--gcs-path` artifact path. |
| `cannot start ON_DEMAND profiler session: continuous profiling is already active or starting` | `continuousProfilingSweep` is in `STATE_UNSPECIFIED`, `ACTIVE`, or `SUCCEEDED`. | If the sweep is `SUCCEEDED`, then offer `capture --kind=snapshot` (omitting `--duration`). Only if the user explicitly confirms stopping the sweep, then run `stop-continuous-profiling` first. |
| `cannot start continuous profiling: active session ... exists` | Another profiler session is currently in `state: "ACTIVE"` on this run. | Inspect `profiler-session list`, wait for the active session to finish, then retry `start-continuous-profiling`. |
| `cannot capture snapshot: continuous profiling is not active for run ...` | `continuousProfilingSweep` is absent, `CANCELLED`, `FAILED`, `STATE_UNSPECIFIED`, or still `ACTIVE` (not yet `SUCCEEDED`). | Re-run `machine-learning-run describe`. If `STATE_UNSPECIFIED` or `ACTIVE`, then wait until `state == "SUCCEEDED"`. If inactive, then start a sweep first or use `--kind=on-demand`. |
| `target ... is not in the active continuous profiling sweep` | One or more `--targets` passed to `--kind=snapshot` are missing from `continuousProfilingSweep.profilerTargets`. | Restrict `--targets` to a strict subset of `continuousProfilingSweep.profilerTargets`. To profile additional targets, obtain user confirmation to stop and restart the sweep. |
| `continuous profiling is not enabled` or `snapshot session is not supported` | Project or region is not allowlisted for Preview Continuous Profiling, or the run environment does not support snapshots. | Fall back to confirmed `capture --kind=on-demand` with `--duration`, or verify Preview allowlisting for the project. |
| `ACS supports profiling at most one pod per node` | The request targets a secondary pod sharing a GKE node with the primary profiled pod. | The node daemon binds only to the single primary pod per GKE node returned by `profiler-target list`. Secondary pods on the same node fail even when captured sequentially; schedule one workload pod per node if independent profiling is required. |
| `FAILED_PRECONDITION` on `COMPLETED` or `FAILED` run | Live captures require `runPhase == "ACTIVE"`. | Report that the run has finished (bring-your-own runs also remain `COMPLETED`). Inspect existing sessions by transitioning directly to `mldiagnostics-run-analysis` (or opening `dashboardUri` in managed XProf UI; see [Managed profiling with XProf](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/xprof.md)), or transition directly to `mldiagnostics-byo-profile` to import existing `.xplane.pb` traces using a BYO run (`list_existing_sessions_only=true`; see [ML Diagnostics CLI reference](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md)). |

## Empty Profiler Targets Diagnosis

When `profiler-target list` returns `[]` on an `ACTIVE` run, stop before
attempting any capture and verify these checks in order:

1.  **Check `runPhase` and workload age:** Confirm `runPhase == "ACTIVE"` in
    `machine-learning-run describe`. Newly launched pods or Slurm jobs can take
    30 to 90 seconds to register targets after the training process starts.
2.  **Verify daemon health (read-only checks):**
    -   **GKE:** Check `diagon-daemon` pods in namespace `diagon` (for example,
        `kubectl get pods -n diagon -o wide`). Confirm pods are `Running` on
        the same nodes hosting the workload pods.
    -   **Slurm or Compute Engine / Custom:** Verify `diagon-daemon.service` (or
        the `mldiagnostics-daemon` container) is active on the compute nodes and
        configured with `-channel=hypercomputecluster.googleapis.com/diagnostics`.
3.  **Check node IAM and OAuth scopes:** Nodes running `mldiagnostics-daemon`
    require `--scopes=cloud-platform` (and workload service accounts require
    `roles/hypercomputecluster.editor`, `roles/storage.objectUser`, and
    `roles/storage.bucketViewer`).
4.  **Hand off infrastructure fixes:** If the daemon is missing, crashing, or
    failing heartbeat registration, then hand off cluster or VM remediation to
    `mldiagnostics-infra-setup` with `{project_id}` and the target orchestrator.

## Port 9999 and TorchTPU Diagnostics

Live capture connects locally from the node daemon to the in-process XProf
profiler server on TCP port `9999` (default) inside the workload process.
Diagnose connection-refused or timeout failures without editing user code:

-   **Verify the XProf profiler server is running:** Confirm the framework
    started the XProf server (for JAX, `jax.profiler.start_server(9999)` or ML
    Diagnostics SDK initialization with `on_demand_xprof=True`; refer users to
    [ML Diagnostics SDK guide](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md)).
-   **Non-default server port:** If the workload runs its XProf server on a port
    other than `9999`, then pass `--xprof-server-port={port}` on
    `start-continuous-profiling` or use the `v1alpha` REST escape hatch in
    [Tracer Levels and Port Reference](tracer-levels.md) for `on-demand`
    captures.
-   **TorchTPU multi-rank and proxy checks:**
    -   **Continuous profiling unsupported:** Preview Continuous Profiling
        (`start-continuous-profiling` and `--kind=snapshot`) supports JAX,
        vLLM, and Tunix (`libtpu >= 0.0.43`, `jax >= 0.11.0`) and does **not**
        support TorchTPU. Use `--kind=on-demand` for TorchTPU workloads.
    -   **`rank == 0` gating and rank environment variables:** On TorchTPU
        workloads, verify that profiler server initialization does not gate
        startup behind `rank == 0` on multi-host setups, and verify `LOCAL_RANK`
        and `LOCAL_WORLD_SIZE` are set in the worker environment.
    -   **Network and firewall checks:** Confirm no Kubernetes NetworkPolicy,
        host firewall rule, or conflicting process blocks loopback or pod-local
        traffic on port `9999`.
    -   **No source-code edits and infrastructure routing:** Report exact
        runtime findings, route daemon, IAM, or cluster and firewall
        infrastructure remediation to `mldiagnostics-infra-setup`, and point the
        user to
        [ML Diagnostics SDK guide](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/sdk.md)
        for any code changes.

## Session Polling and Per-Target Failure Inspection

`profiler-session capture` returns immediately after dispatching the signal to
the node daemon while the session is still in `state: "ACTIVE"`. Wait for
`duration` plus a 15 to 30 second upload buffer, then run:

1.  `profiler-session describe {session_id}` to inspect terminal `state`
    (`SUCCEEDED` or `FAILED`) and per-target entries in the `targetSessions`
    map (keyed by full target resource name, exposing target-specific
    connection, timeout, or upload errors).
2.  `profiler-session list` to confirm `storageFolderUri` and `dashboardUri`
    are populated once Cloud Storage upload finishes.
3.  If `storageFolderUri` upload failed with `403` or permission errors, then
    verify the workload service account has `roles/storage.objectUser` and
    `roles/storage.bucketViewer` on the destination bucket (hand off project or
    cluster IAM changes to `mldiagnostics-infra-setup`).
