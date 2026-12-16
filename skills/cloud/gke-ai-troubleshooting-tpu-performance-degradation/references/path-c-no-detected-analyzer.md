# Path C: Event fired with no `DETECTED` analyzer `[Low Risk]`

When a `PERFORMANCE_DEGRADATION` event exists in `[{start_time}, {end_time}]`
(Step 1 of `SKILL.md`), meaning Workload Monitoring observed a 15% or greater
drop in TPU duty cycle, but every entry in `analyzerReports` has
`detectionState: "NOT_DETECTED"`—or when no event exists while Step 2 shows a
TPU duty-cycle drop of 15% or more:

1. **Do not cordon, drain, or replace nodes**: No analyzer identified a culprit
   instance or hardware fault.
2. **Share what the Step 2 metrics show**: Report which nodes show the TPU
   duty-cycle drop in `kubernetes_io:node_accelerator_duty_cycle` and whether
   HBM, host memory, or host CPU utilization shifted during the event window.
   Also report Step 2's TPU power (`power_draw`, `hbm_power_draw`,
   `tray_power`) and `core_throttling_indicator` findings
   (following the "TPU metrics" and "Beta" sections of
   [Monitor TPU VMs](https://docs.cloud.google.com/tpu/docs/monitor-tpu.md)
   and the "compute" section of
   [Google Cloud metrics: API prefix is C](https://docs.cloud.google.com/monitoring/api/metrics_gcp_c.md)),
   noting any observed drops, zero readings, or per-node differences without
   naming a cause, and run the Step 3 `kubectl
   get nodes` lookup in `SKILL.md` to verify `{cluster_name}` membership and
   resolve `node_name` and topology labels (`block`, `subblock`, `host`) for
   any instance whose `core_throttling_indicator` is non-zero during the window
   (or an `instance_id` provided by the user):
   - **Non-zero `core_throttling_indicator`**: Group `core_throttling_indicator`
     by `reason` to check for thermal throttling (for example,
     `thermal_throttle_clocks_skipped`; if thermal, follow Path B items 2 and
     3). Otherwise, suggest a profile as in item 3 below, opening a support case
     if the drop persists.
3. **Suggest an on-demand profile if set up**: Suggest capturing a profile as in
   item 1 of
   [Path A: Workload resource bottlenecks](path-a-workload-bottlenecks.md)
   (`gcloud alpha mldiagnostics profiler-target list` and `profiler-session
   capture` in
   [Get started with the ML Diagnostics CLI](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/cli.md))
   if on-demand XProf and the cluster's ML Diagnostics `connection-operator` are
   configured (or link
   [Configure GKE for ML Diagnostics](https://docs.cloud.google.com/tpu/docs/ml-diagnostics/gke.md)
   if not yet set up). If the drop persists without a clear workload cause, the
   user can open a support case
   ([Get support](https://docs.cloud.google.com/kubernetes-engine/docs/getting-support.md))
   with the `MonitoredEvent` resource name (when present), any mapped GKE node
   names and topology labels, and the Step 2 metric findings.
