# Path D: Healthy telemetry (rule out performance degradation) `[Low Risk]`

If there are no `PERFORMANCE_DEGRADATION` events in the window, TPU duty cycle
shows no drop of 15% or more, and HBM and host memory aren't close to their
limits, rule out TPU performance degradation.

- If Step 2's `core_throttling_indicator` is non-zero during the window while
  duty cycle stays steady, run the Step 3 `kubectl get nodes` lookup in
  `SKILL.md` for those instances, report the throttling values and their
  `reason` label (follow the "compute" section of
  [Google Cloud metrics: API prefix is C](https://docs.cloud.google.com/monitoring/api/metrics_gcp_c.md)),
  and mention that the user can create a Cloud Monitoring alerting policy on
  `core_throttling_indicator` by following the "Use PromQL in Cloud Monitoring
  alerting policies" section of
  [Use PromQL to create alerting policies](https://docs.cloud.google.com/monitoring/alerts/using-promql.md).
  Don't reuse the `metadata_user_goog-k8s-cluster-name` metadata label in an
  alerting policy (see the "PromQL rules and alerts" section of
  [PromQL for Cloud Monitoring](https://docs.cloud.google.com/monitoring/promql.md)).
  Do not cordon or replace nodes.
- Otherwise (including when `core_throttling_indicator` is zero or these Beta
  metrics return no time series), tell the user that no remediation is needed.
