# Automated Profile Analysis and Routing Reference

Use this reference to inspect `ProfilerSession` automated analysis fields, fetch
or re-trigger `GET` and `POST` `/analysis` JSON reports safely, group
disaggregated RL and PyTorch-TPU sessions, and apply the complete next-step
routing matrix for Google Cloud ML Diagnostics.

## Contents

-   [ProfilerSession Fields, Gating, and Grouping](#profilersession-fields-gating-and-grouping): Lines 14-61
-   [HTTP /analysis GET and POST Contracts](#http-analysis-get-and-post-contracts): Lines 62-175
-   [Console Links, IAM Remediation, and Routing Matrix](#console-links-iam-remediation-and-routing-matrix): Lines 176-223

## ProfilerSession Fields, Gating, and Grouping

Run attributed `profiler-session list` to inspect all captured and auto-captured
sessions for a run:

```bash
gcloud alpha mldiagnostics profiler-session list \
  --machine-learning-run={run_id} \
  --location={region} \
  --project={project_id} \
  --format=json </dev/null
```

If you need full details for a single session (such as one linked from
`autoCaptureDetails[].profilerSession`), then run `profiler-session describe
{session_id} --machine-learning-run={run_id} --location={region}
--project={project_id} --format=json </dev/null`.

### Key Session Fields and Allowlist Gating

-   **`autoCaptured` and `monitoredEvents[]`:** When `autoCaptured` is `true`,
    highlight the session distinctly and link the associated monitored event IDs
    from `monitoredEvents[]` (or `autoCaptureDetails[]`).
-   **`storageFolderUri` and `dashboardUri`:** Always surface both fields in the
    summary table so the user can open Managed XProf directly or inspect raw
    trace artifacts.
-   **Provisioning gates:** Automated profile analysis is provisioned only when
    automated analysis is enabled for the run (Preview
    automated profile analysis setting) **and**
    the `xprof` tool is enabled on the `MachineLearningRun`.
-   **`analysisExecution`:** Tracks `phase` (`PHASE_UNSPECIFIED`, `PENDING`,
    `RUNNING`, `SUCCEEDED`, `FAILED`), `status`, `startTime`, and `endTime`.
-   **`analysisReport.reportUri`:** Populated **only** when
    `analysisExecution.phase` is `SUCCEEDED` or `FAILED`. The backend clears
    `reportUri` while `phase` is `PENDING` or `RUNNING`. If `phase` is
    `PHASE_UNSPECIFIED` and no `reportUri` is present, then automated profile
    analysis was not enabled or triggered for that session; route directly to
    `dashboardUri` and `storageFolderUri`.

### Grouping Multi-Session Workloads

-   **Disaggregated RL workloads:** Group sessions matching
    `actor_invocation_*` and `rollout_invocation_*` separately so users can
    compare actor training and rollout serving steps without mixing them.
-   **PyTorch-TPU timestamp splits:** Group consecutive timestamp-split sessions
    belonging to the same logical capture window together and note the time span
    clearly.

## HTTP /analysis GET and POST Contracts

When `analysisReport.reportUri` is present on a `ProfilerSession`, parse it and
reject any `userinfo@` component, quotes, or whitespace before sending an OAuth
bearer token. Verify the URL matches the strict ML Diagnostics proxy regex
(`https://`, proxy hostname, and `/analysis?resource=`):

```text
^https://[A-Za-z0-9-]+(?:\.dot\.[A-Za-z0-9-]+)?\.machinelearningtools(?:-(?:staging|dev))?\.googleusercontent\.com/analysis\?resource=[A-Za-z0-9._~/%-]+$
```

Store the validated URL in `REPORT_URI` (without shell-interpolating unvalidated
text) and run `GET` with `--proto =https --proto-redir =https`, `&format=json`,
`-w "\n%{http_code}"`, and [Usage Attribution](attribution.md), passing the
bearer token via `curl --config -` on `stdin` (or a `0600` `mktemp` file passed
to `-K` and removed with `trap`, never on CLI `argv`):

```bash
curl -sS --proto =https --proto-redir =https -w "\n%{http_code}" \
  --config - "${REPORT_URI}&format=json" <<EOF
header = "Authorization: Bearer $(gcloud auth print-access-token)"
EOF
```

### `DiagnosisResponse` JSON Schema

A successful `200 OK` JSON response returns a `DiagnosisResponse` object:

```json
{
  "resource": "projects/my-project/locations/us-central1/machineLearningRuns/run-gke-slow-01/profilerSessions/auto-capture-01",
  "job_name": "profile-analysis-job-01",
  "analysis_execution": {
    "phase": "SUCCEEDED",
    "status": {"code": 0, "message": "OK"}
  },
  "analysis": {
    "profile_analysis_report": {
      "session_id": "auto-capture-01",
      "profile_path": "gs://my-profiles-bucket/runs/run-gke-slow-01/auto-capture-01",
      "overall_health": "NEEDS_ATTENTION",
      "status": "SUCCESS",
      "summary": "High all-reduce wait time observed on slice 0.",
      "overview": {},
      "device_information": {},
      "kpi_metrics": {},
      "roofline_analysis": {},
      "memory_analysis": {},
      "hlo_op_profile": {},
      "llo_analysis": {},
      "kernel_stats": {},
      "findings": [
        {
          "title": "Collective communication bottleneck",
          "priority": "P0",
          "category": "COMMUNICATION",
          "root_cause": "Inter-chip interconnect latency increased all-reduce wait time.",
          "impact_and_gain": "Accounts for 38% of step time.",
          "verification_evidence": "All-reduce ops dominate HLO profile.",
          "action_items": ["Inspect ICI link health and collective fusion."]
        }
      ]
    }
  }
}
```

When reporting findings, always read nested fields under
`analysis.profile_analysis_report.*` (not a flat `analysis.status`). Valid
values are `overall_health` (`OPTIMAL` or `NEEDS_ATTENTION`) and `status`
(`SUCCESS` or `FAILED`). Synthesize headline metrics and prioritized
`findings[]` rather than dumping raw `kpi_metrics` or `hlo_op_profile` JSON
blobs.

### Failure Modes and Failure-Safety Invariant

Treat the automated profile analysis report strictly as **`FAILED`** (**never**
infer `OPTIMAL`) when any of the following conditions occur:

-   HTTP status is non-`2xx`, including **HTTP `404` plain text**
    (`analysis report not found`) when the analysis Kubernetes job failed before
    uploading `summary.html`.
-   HTTP status is `401` or `403`, or the response body is non-JSON HTML (for
    example, an inverting proxy authentication redirect).
-   `analysis_execution.phase == "FAILED"`.
-   `analysis.error_report` is present.
-   `analysis.profile_analysis_report.status == "FAILED"`.

On any failure, surface `analysisExecution.status` (from `profiler-session list`
or `describe`) and direct the user to `dashboardUri` and `storageFolderUri` for
direct inspection in Managed XProf.

### Confirmed Re-Analysis (`POST` with `force_reanalysis=true`)

Offer asynchronous re-analysis **only** when `analysisExecution.phase` is
`FAILED`, the fetched report failed (HTTP `404` or `status == "FAILED"`), or the
report is stale, **and** `analysisReport.reportUri` already exists and passes
the proxy validation above. Obtain explicit user confirmation before running
(following [Usage Attribution](attribution.md)):

```bash
curl -sS --proto =https --proto-redir =https -w "\n%{http_code}" -X POST \
  --config - "${REPORT_URI}&force_reanalysis=true" <<EOF
header = "Authorization: Bearer $(gcloud auth print-access-token)"
EOF
```

-   `POST` returns `202 Accepted` with `analysis_execution.phase: "PENDING"`.
-   The backend clears `analysisReport.reportUri` while the re-analysis job is
    `PENDING` or `RUNNING`.
-   If an analysis job is already `PENDING` or `RUNNING`, then the backend
    ignores `force_reanalysis=true`.
-   Do not invoke `POST` when `reportUri` is absent (`PHASE_UNSPECIFIED`).

## Console Links, IAM Remediation, and Routing Matrix

### Google Cloud console Deep Links

-   **GKE runs:**
    `https://console.cloud.google.com/kubernetes/aiml/run/{region}/{run_id}?project={project_id}`
    (also note the Cluster Director view below when inspecting
    multi-orchestrator runs).
-   **Slurm or Compute Engine / Custom runs:**
    `https://console.cloud.google.com/cluster-director/diagnostics/details/{region}/{run_id}?project={project_id}`

### API Enablement and Least-Privilege IAM Remediation

Check read access before recommending IAM changes. Only recommend the following
after confirming the relevant error:

-   **`SERVICE_DISABLED`:** Enable `hypercomputecluster.googleapis.com` after
    explicit user confirmation:
    `gcloud services enable hypercomputecluster.googleapis.com` with
    `--project={project_id}`
    and route cluster or daemon onboarding to `mldiagnostics-infra-setup`.
-   **Read-only access (`roles/hypercomputecluster.viewer`):** Covers
    `hypercomputecluster.monitoredEvents.get`,
    `hypercomputecluster.monitoredEvents.list`, and
    `hypercomputecluster.locations.analysis` (used for `/analysis` `GET`).
    `hypercomputecluster.machineLearningRuns.analysis` is deprecated. Because
    `roles/hypercomputecluster.viewer` is limited to allowlisted preview
    projects (not publicly available), recommend
    **`roles/hypercomputecluster.editor`** as the publicly available default for
    public projects.
-   **Public default and mutating access (`roles/hypercomputecluster.editor`):**
    Unrestricted across public projects; includes viewer permissions and adds
    `hypercomputecluster.monitoredEvents.create` and
    `hypercomputecluster.monitoredEvents.delete` for on-demand analysis creation
    and REST `DELETE` cleanup.

### Complete Cross-Skill and Tool Routing Matrix

| Observed Finding or Scenario | Recommended Next-Step Skill or Tool | Exact Context and Identifiers to Pass |
| :--- | :--- | :--- |
| GKE TPU multi-slice stall (`HANG`, `HANG_DETECTED`, `MXLA Hang Analyzer`) | `gke-ai-troubleshooting-tpu-mxla-hang` | `{project_id}`, `{region}`, `cluster`, `namespace`, `workloadDetails`, `{event_id}` or `MonitoredEvent` |
| GKE TPU slowdown (`PERFORMANCE_DEGRADATION` or `SLICE_DEGRADATION`) | `gke-ai-troubleshooting-tpu-performance-degradation` | `{project_id}`, `{region}`, `cluster`, `workloadDetails`, `analyzerReports[]` |
| Trace drill-down (report missing or `FAILED`, `NEEDS_ATTENTION`, GPU run, or HLO/roofline/memory/kernel request) | Managed XProf UI (`dashboardUri`), optional external [OpenXLA XProf repository](https://github.com/openxla/xprof) (if installed; not bundled in `google/skills`), and [Managed profiling with XProf](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/xprof) | `storageFolderUri`, `dashboardUri` |
| Active run (`runPhase == "ACTIVE"`) with zero `ProfilerSessions` | `mldiagnostics-profile-capture` | `{project_id}`, `{region}`, `{run_id}` |
| Unknown `{run_id}` or workload-to-run search (upfront scope boundary) | `mldiagnostics-mlrun-discovery` | `{project_id}`, `{region}`, workload name or job ID |
| Import standalone local or Cloud Storage `.xplane.pb` traces (upfront scope boundary) | `mldiagnostics-byo-profile` (or [ML Diagnostics CLI reference](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md)) | `{project_id}`, `{region}`, trace path |
| Non-GKE-TPU run (Slurm, Compute Engine / Custom, or GPU) with empty `monitored-events` or needing raw logs/metrics | Cloud Logging, Cloud Monitoring, or Slurm `scontrol` and host logs (with [View ML Diagnostics runs](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/view-runs.md)) | `{run_id}`, `orchestrator`, `errorDetails`, `workloadDetails`, Console link |
| `SERVICE_DISABLED` or IAM `PERMISSION_DENIED` | `mldiagnostics-infra-setup` | `{project_id}`, target orchestrator |
