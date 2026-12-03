# Cluster Autoscaler: Consolidation Tuning

## `autoscalingPolicy` (ComputeClass)

Overrides cluster-wide profile defaults for class-managed nodes.

```yaml
spec:
  autoscalingPolicy:
    consolidationDelayMinutes: 5     # Floor = 1 min
    consolidationThreshold: 0        # % CPU util (0 = always candidate)
    gpuConsolidationThreshold: 0     # Accelerator counterpart
```

## Tuning by Workload

- **Serving:** 5–15 min delay; default threshold. Prevents "thrashing" on
  traffic spikes.
- **Batch:** 1–2 min delay; `0` threshold. Aggressive cost recovery.
- **Stateful:** 10+ min delay. Pair with PodDisruptionBudgets (PDBs) to control
  churn.

## Disruption Constraints

Consolidation respects:

- **PodDisruptionBudgets (PDB):** Node is skipped if eviction breaches
  `maxUnavailable` (or `minAvailable`).
- **`safe-to-evict: "false"`:** Annotation pins the node indefinitely.

*Note:* Maintenance windows do **NOT** block consolidation. Use PDBs for
time-windowed suppression.

## Graceful Termination Limits

- **Scale-down timeout (not configurable):** Cluster Autoscaler waits up to
  **1 hour** for pods to terminate gracefully during scale-down on GKE
  **`1.32.7-gke.1079000+`** (**10 minutes** on earlier GKE versions). This
  scale-down timeout is **not configurable**; pods still running after the limit
  are forcibly terminated. Upgrade to GKE `1.32.7-gke.1079000+` to get the
  1-hour window.
- **Longer node upgrade drains (up to 24 hours):** For planned node upgrades
  that require drain windows longer than 1 hour, use **Blue/Green upgrades**
  (which support up to **24 hours** for draining and graceful termination)
  rather than Surge upgrades.
