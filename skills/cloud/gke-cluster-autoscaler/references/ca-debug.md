# Cluster Autoscaler: Debugging & Performance

## Table of contents

- [Live Visibility Logs](#live-visibility-logs): Lines 12-14
- [`messageId` Cheat Sheet](#messageid-cheat-sheet): Lines 16-23
- [Pending Pod Checklist](#pending-pod-checklist): Lines 25-77
- [Finding Scale-down Blockers](#finding-scale-down-blockers): Lines 79-101
- [Performance and Sluggishness](#performance-and-sluggishness): Lines 103-114
- [Segregating System Pods (Expert Pattern)](#segregating-system-pods-expert-pattern): Lines 116-125

## Live Visibility Logs

- **Asset:** `assets/log-autoscaler-events.sh <cluster-name>` (Live tail).

## `messageId` Cheat Sheet

| ID | Meaning | Fix |
|----|---------|-----|
| `scale.up.error.out.of.resources` | GCE Stockout | Add zone/family fallback in ComputeClass. |
| `scale.up.error.quota.exceeded` | Project quota cap | Raise regional quota. |
| `scale.up.error.ip.space.exhausted` | Subnet full | Expand pod IP ranges. |
| `scale.up.no.scale.up` | No priority match | Check Pod requests vs ComputeClass bounds. |

## Pending Pod Checklist

1. `kubectl describe pod`: Check events for "insufficient cpu" or "taints".
2. **Hit `--max-nodes`?** Check pool limits.
3. **Selector Conflict?** Pod pins `gke-spot=true` while ComputeClass is
   On-Demand.
4. **node pool auto-creation Enabled?** Check
   `nodePoolAutoCreation.enabled: true`.
5. **Visibility Logs:** Read `noDecisionStatus.noScaleUp` for exact rejection
   reason.
6. **EKS to GKE Selector Translation:** If migrating from EKS/Karpenter, ensure
   the user translates AWS-style or generic selectors (`machine-family`) to
   GKE-native ones (`cloud.google.com/machine-family`). A common cause of
   `scale.up.no.scale.up` is a Pod asking for `machine-family: c3` while GKE
   only recognizes `cloud.google.com/machine-family: c3`.
7. **Machine Series Support:** If node pool auto-creation fails to provision
   nodes for a specific `machineFamily` or `instance-type` (e.g., N4, C3A),
   verify the GKE version supports that series for node pool auto-creation /
   Autopilot. Old GKE versions will ignore unsupported series. Check GKE
   release notes or node pool auto-creation docs for version requirements.
8. **Brand-new reservation?** A reservation created in the last ~30 min may not
   be in Cluster Autoscaler's cache yet. Targeting it before the cache catches
   up makes Cluster Autoscaler back off that reservation and stall. Wait
   **>=30 min** after creating the reservation before driving scale-up against
   it (see [`ca-optimization.md`](./ca-optimization.md)).
9. **ComputeClass Zonal vs Regional Stockout Cooldown:** A stockout in a single
   zone triggers a ~5-minute cooldown on that priority tier (regional in GKE <
   1.36.3-gke.1244000; strictly zonal in GKE 1.36.3-gke.1244000+). Check if
   zonally constrained pods (zonal PVs) are forcing scale-up in a stocked-out
   zone, causing subsequent pods to step down to lower tiers.
10. **Manual `priorities[].nodepools` Livelock:** If using manual node pools in
    ComputeClass priorities, having >6–8 pools causes early MIG backoffs to
    expire before lower priorities are simulated, resetting Cluster Autoscaler
    to the top of the list. Move to `machineFamily` with node pool
    auto-creation.
11. **DWS Flex Start Stalling Fallbacks:** If `flexStart: {enabled: true}` is
    placed above On-Demand or reservation tiers in `priorities[]`, the 3–15
    minute DWS queue wait lets higher-tier backoffs expire and resets the
    autoscaler to the top. Place `flexStart: {enabled: true}` after On-Demand
    and reservation tiers (`Reservations -> On-Demand -> DWS Flex Start ->
    Spot`, allowing a Spot last-resort rule after Flex Start).
12. **Checking ComputeClass Backoff Time Remaining:** Visibility logs omit
    priority indices and remaining timers; see
    [`ca-observability.md`](./ca-observability.md) for
    `status.priorityStatuses[].conditions[]` (`until - now` vs.
    `CapacityConstrained`) and `com.google.cloud.v1.computeclasses.status`
    Cloud Audit Logs.
13. **Custom Extended Resources (Scale-from-Zero Limitation):** Cluster
    Autoscaler does not support scaling up based on arbitrary manually patched
    extended resources (e.g., `my-custom-resource/foo`) because it cannot
    predict their presence on newly provisioned nodes during simulation. Use
    standard mechanisms such as standard GPU/TPU accelerator requests
    (`nvidia.com/gpu`, `google.com/tpu`) or node taints/tolerations instead.

## Finding Scale-down Blockers

- **Asset:** `assets/find-scale-down-blockers.sh` (Scan cluster for blockers).

### Common Causes

- **Bare Pods:** No controller (Deployment/Job); autoscaler won't evict.
- **Local Storage:** `emptyDir` on local SSD or `hostPath`.
- **Annotation:** `cluster-autoscaler.kubernetes.io/safe-to-evict: "false"`.
- **PDBs:** Currently allowing zero disruptions.
- **Floor:** `min-nodes` or `total-min-nodes` > 0, or ComputeClass
  `minimumCapacity.targetNodeCount` (GKE `1.36.3-gke.1253000+`, explicit
  `machineType` rules; injects synthetic `min-nodes-fake-ccc-pod` and
  `min-nodes-fake-priority-pod` floor pods and logs
  `no.scale.down.node.no.place.to.move.pods` as expected behavior for floor
  protection; see [`ca-observability.md`](./ca-observability.md)).

> **Metrics & Audit Logs:** For `k8s_entity` metrics (GKE `1.37+`:
> `cluster_pending_pods_per_ccc`,
> `cluster_node_provisioning_attempts_count_per_ccc`,
> `cluster_node_provisioning_failed_attempts_count_per_ccc` and all 15
> `metric.labels.reason` codes), see
> [`ca-observability.md`](./ca-observability.md).

## Performance and Sluggishness

- **Required Anti-affinity:** Explodes scheduler cost at scale. Use `preferred`
  or `topologySpreadConstraints`.
- **Pool Count:** Beyond ~200 pools, autoscaling slows down. Consolidate
  near-duplicate ComputeClasses.
- **Spot Grace Period:** Default preemption notice is ~30s, extensible up to
  120s on GKE `1.36.0-gke.3204000+` via
  `nodeSystemConfig.kubeletConfig.shutdownGracePeriodSeconds` (`0`, `30`, or
  `120`) on `spot: true` ComputeClass priorities. Keep
  `terminationGracePeriodSeconds` and SIGTERM handling within the configured
  window; rely on replicas and PDBs to absorb churn.

## Segregating System Pods (Expert Pattern)

Symptom: `kube-system` pods (metrics-server, coredns) land on expensive nodes
and pin them.

**Fix:** Segregate via namespace default ComputeClass.

1. Apply a "cheap" `system-pool` ComputeClass.
2. Label `kube-system` namespace:
   `kubectl label ns kube-system cloud.google.com/default-compute-class-non-daemonset=system-pool`
