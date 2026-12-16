# Path B: Infrastructure or network fabric throttling `[High Risk]`

When an infrastructure analyzer reports `detectionState: "DETECTED"` on specific
instances:

1. **Identify the culprit node**: Provide the `kubectl get nodes` command from
   Step 3 of `SKILL.md` to map the reported instance IDs to GKE node names, and
   review the analyzer report's `recommendedActions`.
   - **For `TPU Throttling Analyzer`, collect Step 2 TPU power and throttling
     metrics**: Provide and inspect Step 2's `gce_instance` PromQL queries for
     `power_draw`, `hbm_power_draw`, `tray_power`, and
     `core_throttling_indicator` (follow the "TPU metrics" and "Beta" sections
     of
     [Monitor TPU VMs](https://docs.cloud.google.com/tpu/docs/monitor-tpu.md),
     and group `core_throttling_indicator` by `reason` to inspect the reported
     cause, such as `thermal_throttle_clocks_skipped`, following the "compute"
     section of
     [Google Cloud metrics: API prefix is C](https://docs.cloud.google.com/monitoring/api/metrics_gcp_c.md)).
     If those Beta metrics return no time series for the cluster across the
     window, treat that absence as unavailable telemetry and rely on the firing
     analyzer. Always proceed with items 2 and 3 below — opening a support case
     with these findings attached is the main action. You can also suggest
     capturing an on-demand profile alongside (without delaying) escalation by
     following the "Capture on-demand profiler sessions" section of
     [Get started with the ML Diagnostics CLI](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md).
2. **Handle node repair through GKE, not Compute Engine**:
   - Don't change the node's VM or the node pool's managed instance group
     through Compute Engine.
   - GKE node auto-repair repairs nodes that meet the
     [Repair criteria](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/node-auto-repair.md),
     which states that a node reporting a `Ready` status is considered healthy.
     None of the listed repair conditions, including the TPU slice conditions in
     [Configure auto repair for TPU slice nodes](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/tpus.md),
     mention thermal/power throttling or ICI link issues. Because a throttled or
     ICI-degraded node can stay `Ready`, auto-repair might not catch this
     condition, so opening the support case in item 3 below is the main action.
   - If the node does transition to an unhealthy condition, Autopilot clusters
     always auto-repair nodes, and Standard cluster users can check or turn on
     auto-repair by following the "Verify node auto-repair is enabled for a
     Standard node pool" and "Enable auto-repair for an existing Standard node
     pool" sections of
     [Auto-repair nodes](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/node-auto-repair.md)
     (note per "Node auto repair in TPU slice nodes" in that document that GKE
     re-creates the entire multi-host TPU slice node pool when a node in it
     needs repair).
3. **Escalate to Google Cloud Support (main action)**:
   - Follow
     [Get support](https://docs.cloud.google.com/kubernetes-engine/docs/getting-support.md)
     and open a support case with the `MonitoredEvent` resource name
     (`projects/{project_id}/locations/{location}/machineLearningRuns/{ml_run_id}/monitoredEvents/{event_id}`,
     when present), the firing analyzer report, the mapped Compute Engine
     instance ID(s), GKE `{node_name}`, physical topology labels
     (`cloud.google.com/gce-topology-block`, `subblock`, `host`), and Step 2's
     power and throttling metric findings.
