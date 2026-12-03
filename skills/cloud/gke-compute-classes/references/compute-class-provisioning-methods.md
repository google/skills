# ComputeClass: Provisioning methods & binding

## Table of contents

- [node pool auto-creation vs. manual node pools](#node-pool-auto-creation-vs-manual-node-pools): Lines 13-47
- [Stateful workloads & storage](#stateful-workloads-storage): Lines 48-67
- [Intent-based vs. strict configuration](#intent-based-vs-strict-configuration): Lines 68-73
- [Binding manual pools to ComputeClass](#binding-manual-pools-to-computeclass): Lines 74-87
- [Default class selection](#default-class-selection): Lines 88-96
- [Integration with Kueue (batch/job queuing)](#integration-with-kueue-batchjob-queuing): Lines 97-119
- [Standby & headroom patterns: `min-nodes` vs `CapacityBuffer` vs `minimumCapacity`](#standby-headroom-patterns-min-nodes-vs-capacitybuffer-vs-minimumcapacity): Lines 120-153

## node pool auto-creation vs. manual node pools

| Method          | Description                      | Pinning via `nodepools` |
| --------------- | -------------------------------- | ----------------------- |
| **node pool     | Autoscaler creates/deletes pools | ❌ (Ephemeral names)     |
: auto-creation** : dynamically at the ComputeClass  :                         :
:                 : level. **Does NOT require        :                         :
:                 : cluster-level Node Auto          :                         :
:                 : Provisioning.**                  :                         :
| **Manual**      | Pre-provisioned by admin. Faster | ✅ (Stable names)        |
:                 : scheduling.                      :                         :

1.  Node pool is a GKE API resource, not a Kubernetes CRD.
2.  On regional clusters, auto-created node pools are regional by default
3.  No way to set a prefix or custom name for auto-created node pools

### Custom node initialization

ComputeClass node pool auto-creation dynamically manages nodes and **does not
natively support custom UserData or startup scripts** via the `nodePoolConfig`.
To initialize nodes:

1.  **Privileged DaemonSets (Recommended):** Deploy a DaemonSet with an
    `initContainer` to perform host-level setup or install proprietary
    monitoring agents.
2.  **Custom OS Images:** GKE supports custom OS images via the
    [gke-custom-image-builder](https://github.com/GoogleCloudPlatform/gke-custom-image-builder-cos)
    (Private preview; contact account team), though DaemonSets are the primary
    K8s-native workaround.

### Hybrid strategy

Put manual pools at the top for zero-latency scheduling; use node pool
auto-creation fallbacks below for infinite scale.

## Stateful workloads & storage

For Zonal PVs, use `volumeBindingMode: WaitForFirstConsumer` in the
`StorageClass` to avoid cross-zone deadlocks between disks and autoscaled nodes.

**Recommended (GKE 1.35.3-gke.1290000+): the built-in `dynamic-rwo`
StorageClass** (`type: dynamic`, `pd-type: pd-balanced`, `hyperdisk-type:
hyperdisk-balanced`, `use-allowed-disk-topology: "true"`).
`use-allowed-disk-topology` makes the **Cluster Autoscaler disk-topology-aware**
— it reads the workload's disk requirements and scales up **only disk-compatible
node options** ("machine serenity"), skipping incompatible-generation priorities
instead of provisioning a node that then fails PV attach. This is what lets a
stateful ComputeClass keep a broad `priorities[]` fallback list across machine
families/generations safely (see
[Gen Isolation exception](./compute-class-prioritization.md)). Built-in on
supported clusters (reference by name; no need to create); asset
`dynamic-rwo-storageclass.yaml` documents its contents. NOTE: this is the
**data-PV StorageClass**, distinct from `priorities[].storage.bootDiskType` (the
node boot disk).

## Intent-based vs. strict configuration

-   **Intent-based (Preferred):** `machineFamily: n4`, `minCores: 16`. Allows
    GKE to find best-fit shape or substitute families.
-   **Strict:** `machineType: n4-standard-16`. Pins to exact SKU.

## Binding manual pools to ComputeClass

Manual pools must be labeled/tainted to be eligible for a ComputeClass (unless
it's the cluster default).

```bash
gcloud container node-pools update <POOL> \
    --node-labels="cloud.google.com/compute-class=<CLASS-NAME>" \
    --node-taints="cloud.google.com/compute-class=<CLASS-NAME>:NoSchedule"
```

When using node pool auto-creation, ComputeClasses auto-tolerate these taints;
workloads do **not** need matching tolerations.

## Default class selection

-   **Cluster Default:** Create ComputeClass named `default` + enable feature on
    cluster.
-   **Namespace Default:** Label NS
    `cloud.google.com/default-compute-class=<name>`.
-   **Workload Selection:** `nodeSelector: cloud.google.com/compute-class:
    <name>`.

## Integration with Kueue (batch/job queuing)

For AI/ML batch workloads, use **Kueue** to manage quotas and job admission,
while relying on **ComputeClasses** to handle hardware provisioning (fallback
routing between Spot, DWS, and On-Demand).

To map a Kueue `ResourceFlavor` to a ComputeClass, use the node label in the
flavor definition:

```yaml
apiVersion: kueue.x-k8s.io/v1beta1
kind: ResourceFlavor
metadata:
  name: "ccc-flavor"
spec:
  nodeLabels:
    cloud.google.com/compute-class: "your-compute-class-name"
```

When Kueue admits the job, it automatically injects this `nodeSelector` into the
Pod. The GKE Autoscaler will then provision hardware according to the
ComputeClass's prioritized fallback list.

## Standby & headroom patterns: `min-nodes` vs `CapacityBuffer` vs `minimumCapacity`

| Mechanism | Scope / Type | Interaction with ComputeClass Priorities | Recommendation |
|---|---|---|---|
| **Manual `--min-nodes`** | Static floor on individual manual node pool | **Anti-pattern**: `kube-scheduler` assigns incoming pods to idle nodes held by `min-nodes` *before* Cluster Autoscaler evaluates ComputeClass priorities. If configured on fallback pools, workloads permanently schedule on fallback hardware, completely bypassing preferred tiers. | **Avoid on fallback pools**. Set `min-nodes: 0` when using ComputeClasses. |
| **`CapacityBuffer` CRD (`autoscaling.x-k8s.io`)** | In-memory simulated buffer capacity | **Recommended Golden Path**: Cluster Autoscaler simulates buffer pods in memory so pre-warmed buffer nodes stay empty for direct pod scheduling without eviction or preemption, while preserving ComputeClass priority evaluation (GKE consumes available buffer capacity before provisioning higher-priority nodes). | **Current Golden Path** for fast startup / bursty serving without priority bypass. |
| **`spec.minimumCapacity.targetNodeCount`** | Native ComputeClass CRD field (GKE `1.36.3-gke.1253000+`) | **In-Tree Native Mechanism**: Available for explicit `machineType` priority rules (cannot be combined with `buffers` on the same ComputeClass). Reconciled by Cluster Autoscaler using synthetic in-memory placeholder pods (`min-nodes-fake-ccc-pod-*`, `min-nodes-fake-priority-pod-*`) against the ComputeClass priority ladder. | **Recommended native floor** for explicit `machineType` ComputeClasses (including Agent Substrate microVM scale-from-zero). |
| **`SandboxWarmPool` (`extensions.agents.x-k8s.io`)** | Workload-layer pre-warmed pod pool | **Agent Sandbox Headroom**: Pre-provisions ready gVisor sandboxed Pods via `SandboxTemplate` and holds them warm. When a user requests an agent session, `SandboxClaim` binds to an existing warm pod in <1s, while the WarmPool controller scales up replenishments via ComputeClass. | **Recommended for GKE Agent Sandbox** interactive sessions to avoid both VM boot (60–120s) and container startup latency. |
| **`WorkerPool` (`ate.dev/v1`)** | Workload-layer microVM worker pool | **Agent Substrate Headroom**: Pre-allocates worker Pods hosting Cloud Hypervisor microVMs (`spec.sandboxClasses: [{name: microvm}]`) on standard `cos_containerd` nodes with `enableNestedVirtualization: true` (do **not** set `nodePoolConfig.sandbox.type: microvm`, which blocks `atelet`). Workloads claim warm microVMs with sub-500ms snapshot/restore. | **Recommended for Agent Substrate** hardware-isolated microVM sessions. Pair with `minimumCapacity`, `CapacityBuffer`, or pre-created 0-node pools for `ate.dev/kvm` scale-from-zero. |

### Why manual `min-nodes` bypasses ComputeClass fallbacks

```
Incoming Pod (Selects ComputeClass: Preferred C4 -> Fallback N2)
       |
       v
+---------------------------------------------------------+
| Kubernetes kube-scheduler (Evaluates existing capacity) |
+---------------------------------------------------------+
       |
       +---> Are there existing nodes with free capacity?
             |
             +--[YES, idle N2 nodes held by min-nodes: 20]---> Pod scheduled on N2 immediately!
             |                                                (ComputeClass C4 evaluation BYPASSED)
             |
             +--[NO, cluster is fully utilized]--------------> Pod stays Pending
                                                                    |
                                                                    v
                                              +--------------------------------------------+
                                              | Cluster Autoscaler evaluates ComputeClass: |
                                              | 1. Try C4 (Scale-up)                       |
                                              | 2. Fall back to N2 only if C4 fails        |
                                              +--------------------------------------------+
```
