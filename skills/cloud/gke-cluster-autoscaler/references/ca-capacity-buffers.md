# Cluster Autoscaler: Capacity Buffers (Pre-warm)

## Table of contents

- [Standby Headroom Comparison](#standby-headroom-comparison): Lines 16-22
- [`CapacityBuffer` (CRD)](#capacitybuffer-crd): Lines 24-45
- [Standby buffers (`buffer.gke.io/standby-capacity`)](#standby-buffers-buffergkeiostandby-capacity): Lines 47-67
- [Sizing Modes](#sizing-modes): Lines 69-74
- [Why use Buffers?](#why-use-buffers): Lines 76-92
- [Architectural Flow: Scheduler vs Autoscaler](#architectural-flow-scheduler-vs-autoscaler): Lines 94-117

**Launch stage: Preview** (Pre-GA Offerings Terms). Version gates: active
buffers require GKE **1.35.2-gke.1842000+**; standby buffers require GKE
**1.36.0-gke.2253000+**.

## Standby Headroom Comparison

| Mechanism | Architecture | Interaction with ComputeClass Priorities | Best For |
|---|---|---|---|
| **Manual `--min-nodes`** | Static floor on a specific manual GCE MIG | **Anti-Pattern**: `kube-scheduler` assigns incoming pods to idle nodes *before* Cluster Autoscaler evaluates ComputeClass priorities. If set on fallback pools, workloads permanently run on fallback hardware and bypass preferred tiers. | Legacy clusters without ComputeClasses. Avoid on fallback pools. |
| **`CapacityBuffer` (`autoscaling.x-k8s.io`)** | In-memory simulated buffer pods (empty warm nodes) | **Recommended Golden Path**: Cluster Autoscaler simulates buffer pods in memory so buffer nodes remain **empty**; incoming workloads schedule directly without eviction or preemption. Note: GKE consumes available buffer capacity **before** provisioning higher-priority nodes, so target buffers to preferred priorities. | Bursty serving, instant scale-up, eliminating 60–120s provisioning delay. |
| **`spec.minimumCapacity.targetNodeCount`** | Native ComputeClass CRD field (GKE `1.36.3-gke.1253000+`) | **In-Tree Native Mechanism**: Available for **explicit `machineType` rules**; reconciled by Cluster Autoscaler via synthetic in-memory fake pods (`min-nodes-fake-ccc-pod`, `min-nodes-fake-priority-pod`). **Incompatible with `buffers` on the same ComputeClass.** | Native node floor on explicit `machineType` ComputeClass rules without `CapacityBuffer`. |

## `CapacityBuffer` (CRD)

- **API:** `autoscaling.x-k8s.io/v1beta1`, `kind: CapacityBuffer`.
  **Namespace-scoped.**
- Targets a specific `ComputeClass` via `nodeSelector` in the `podTemplateRef`;
  works with node pool auto-creation (buffers honor the class's `priorities[]`).
- **In-memory simulation (no eviction/preemption):** Cluster Autoscaler
  simulates buffer pods in memory instead of scheduling real placeholder pods
  onto nodes. Buffer nodes stay **empty**, so real workloads schedule directly
  onto them with zero eviction or preemption overhead. Because buffer nodes have
  available capacity, GKE consumes existing buffer capacity **before**
  provisioning higher-priority nodes.
- **`minimumCapacity.targetNodeCount` exclusivity:** Available in GKE
  **`1.36.3-gke.1253000+`** for explicit `machineType` rules, and **cannot be
  combined with `buffers` on the same ComputeClass**.
- **Two `provisioningStrategy` values** (do not confuse the domains):
  - **Active:** `buffer.x-k8s.io/active-capacity` (default) — Cluster Autoscaler
    simulates buffer pods in memory to hold empty, fully **running** warm nodes;
    real workloads schedule directly onto them without eviction or preemption.
    You pay full node price while idle.
  - **Standby:** `buffer.gke.io/standby-capacity` (June 2026) — nodes are fully
    initialized (DaemonSets started, images pulled), then **suspended**.

## Standby buffers (`buffer.gke.io/standby-capacity`)

- **Cost model:** while suspended you pay only **persistent disk + IP address**
  (node state is stored to disk; compute/memory charges stop). Resume takes
  **~30s** — 2–3x faster than provisioning a fresh node.
- **Requires:** GKE **1.36.0-gke.2253000+**; **Standard** clusters with node
  auto-provisioning / node pool auto-creation enabled. ComputeClass targeting
  works as with active buffers.
- **Annotations (on the CapacityBuffer):**
  - `buffer.gke.io/standby-capacity-init-time` (default `"5m"`): how long a
    (re)created buffer node stays active before suspending.
  - `buffer.gke.io/standby-capacity-refresh-frequency` (default `"24h"`;
    `"never"` disables): how often standby nodes are recreated.
- **Detection:** suspended nodes carry node condition **`Suspended`**
  (`True` = suspended, `False` = resumed, absent = never suspended).
- **Hybrid pattern:** small active buffer + larger standby buffer — GKE refills
  the active buffer by resuming standby nodes (~30s) and backfills standby in
  the background.
- **Exclusions:** no GPU/TPU nodes, Local SSD, CMEK, or Confidential Computing
  nodes; Compute Engine suspend/resume limits apply (e.g., >208 GB memory
  nodes). Accelerator pre-warming must use **active** buffers.

## Sizing Modes

- **Fixed:** `replicas: 3`. Always keep N units warm.
- **Dynamic:** `percentage: 20` + `scalableRef: <Deployment>`. Headroom scales
  with workload.
- **Resource limits:** `limits: {cpu, memory}` caps total buffered capacity.

## Why use Buffers?

- **Bursty Serving:** Pod-pending SLOs can't tolerate 60–120s node pool
  auto-creation delay.
- **HPA outpaces cluster autoscaler:** Workload scales faster than nodes can
  arrive.
- **Pre-warming:** Warm GPUs/TPUs before known traffic windows (active buffers
  only).
- **Standby = cheap headroom:** overprovisioned warm capacity at disk+IP cost
  instead of full node cost, if workloads tolerate the ~30s resume delay.

*Note:* Replaces the "dumb" floor of `--min-nodes` with shape-aware,
class-targeted warm capacity.

*Related:* node pool auto-creation itself is up to **85% faster** from GKE
**1.34.1-gke.1829001** (multiple node pools created concurrently; no
configuration needed).

## Architectural Flow: Scheduler vs Autoscaler

```
Incoming Pod (Targeting ComputeClass: Preferred Spot -> Fallback On-Demand)
       │
       ▼
Kubernetes kube-scheduler
       │
       ├─► Are there existing nodes with free capacity?
       │     │
       │     ├─► [YES: Idle fallback nodes held by min-nodes] ──► Pod scheduled on fallback node immediately!
       │     │                                                   (Preferred tier evaluation BYPASSED)
       │     │
       │     └─► [YES: Empty warm nodes held by CapacityBuffer] ► Real pod schedules DIRECTLY (no eviction/preemption)
       │                                                         (Buffer capacity consumed before provisioning
       │                                                          higher-priority nodes; target preferred tiers)
       │
       └─► [NO: Cluster fully utilized] ─────────────────────► Pod remains Pending
                                                                     │
                                                                     ▼
                                                  Cluster Autoscaler evaluates ComputeClass priorities:
                                                  1. Scale up Preferred Spot nodes
                                                  2. Fall back to On-Demand only on stockout
```
