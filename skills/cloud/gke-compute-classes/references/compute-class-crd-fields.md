# ComputeClass: CRD fields & spec reference

## Table of contents

- [Minimal shape](#minimal-shape): Lines 16-28
- [Top-level spec fields](#top-level-spec-fields): Lines 29-76
- [`nodePoolConfig` (node pool auto-creation only)](#nodepoolconfig-node-pool-auto-creation-only): Lines 77-98
- [`priorities[]` fields](#priorities-fields): Lines 99-205
- [Important schema constraints](#important-schema-constraints): Lines 206-255
- [`ccc_priority_index` node annotation](#ccc_priority_index-node-annotation): Lines 256-284
- [Version floors by GKE release](#version-floors-by-gke-release): Lines 285-313
- [`whenUnsatisfiable`](#whenunsatisfiable): Lines 314-319

Full CRD: `kubectl describe crd computeclasses.cloud.google.com`.

## Minimal shape

```yaml
apiVersion: cloud.google.com/v1
kind: ComputeClass
metadata: { name: my-class }
spec:
  nodePoolAutoCreation: { enabled: true }
  priorities:
  - machineFamily: n4
    minCores: 16
```

## Top-level spec fields

| Field                          | Purpose              | Default / Note       |
| ------------------------------ | -------------------- | -------------------- |
| `description`                  | Usage guidelines.    | Optional string.     |
| `nodePoolAutoCreation.enabled` | Enable node pool     | `false`              |
:                                : auto-creation for    :                      :
:                                : this ComputeClass.   :                      :
:                                : **Does NOT require   :                      :
:                                : cluster-level Node   :                      :
:                                : Auto Provisioning.** :                      :
| `nodePoolAutoCreation.shieldedInstanceConfig` | Shielded GKE Nodes   | Optional. Toggles    |
:                                               : settings for auto-   : `enableSecureBoot`   :
:                                               : created pools.       : and `enableIntegrity-:
:                                               :                      : Monitoring` (GKE     :
:                                               :                      : 1.36.3-gke.1244000+).:
| `nodePoolConfig`               | Defaults for node    | See below (image, SA, |
:                                : pool auto-creation   : labels, taints,      :
:                                : pools (image, SA,    : sandbox.type).       :
:                                : labels, taints).     :                      :
| `priorityDefaults`             | Defaults applied to  | e.g. `zones`,        |
:                                : all `priorities[]`   : `sysctls`,           :
:                                : entries.             : `enableNestedVirtua- :
:                                :                      : lization`.           :
| `priorities[]`                 | Ordered list of      | Tried top-to-bottom. |
:                                : provisioning         :                      :
:                                : attempts.            :                      :
| `autoscalingPolicy`            | Consolidation        | `1` min floor.       |
:                                : thresholds and       :                      :
:                                : delay.               :                      :
| `activeMigration`              | Drift logic to       | Honors PDBs.         |
:                                : higher priorities    : `optimizeRulePriori- :
:                                : (`optimizeRulePrior- : ty` (`required` in   :
:                                : ity`) and node       : schema, default      :
:                                : replacement for      : `false`);            :
:                                : unschedulable        : `ensureAllDaemonSet- :
:                                : DaemonSet pods       : PodsRunning`         :
:                                : (`ensureAllDaemonSe- : (optional, default   :
:                                : tPodsRunning`).      : `false` on Standard  :
:                                :                      : unless `autopilot.e- :
:                                :                      : nabled: true`;       :
:                                :                      : always on / ignored  :
:                                :                      : on Autopilot         :
:                                :                      : clusters).           :
| `whenUnsatisfiable`            | Fallback behavior    | `DoNotScaleUp`       |
:                                : when priorities      : (Default).           :
:                                : exhaust.             :                      :

## `nodePoolConfig` (node pool auto-creation only)

Applied to pools created by the autoscaler.

-   `imageType`: `cos_containerd`, `ubuntu_containerd` (must be **lowercase**).
-   `sandbox.type`: `gvisor` (GKE 1.36.2+) or `microvm` (GKE 1.37.0+). Sets container runtime sandboxing (`runsc`) or hardware-isolated microVMs (`kata-clh` via `/dev/kvm`).
-   `nodeLabels`: Key-value pairs.
-   `taints`: List of `{ key, value, effect }`. Valid for an intentional
    dedication taint; GKE admission rejects reserved system substrings
    (`cloud.google.com`, `kubernetes.io`, `k8s.io`, `gke.io`) in both
    `nodePoolConfig.taints` and `priorities[].taints` (with an explicit
    exception for `startup-taint.cluster-autoscaler.kubernetes.io/` and
    `status-taint.cluster-autoscaler.kubernetes.io/`; older clusters rejected
    those too). **DO NOT re-add `cloud.google.com/compute-class` on
    auto-created pools — GKE applies and auto-tolerates it, admission rejects
    it, and Cluster Autoscaler drops system keys from `nodePoolConfig.taints`.
    (Manual pools, by contrast, REQUIRE it as label + taint to bind.)**
-   `serviceAccount`: Identity for nodes (use custom SA with least privilege,
    not default).
-   `gvnic`: `{ enabled: true }` (`boolean`, default `false`) to enable Google
    Virtual NIC on auto-created node pools (GKE `1.34.1-gke.3759000+`).

## `priorities[]` fields

-   `machineFamily` / `machineType`: Intent vs. strict. Prefer family.
-   `enableNestedVirtualization`: Boolean (GKE 1.37.0+). Configurable
    per-priority or globally in `priorityDefaults`. Required by OpenAPI CEL
    whenever `nodePoolConfig.sandbox.type: microvm` is set. Supported on Intel
    Haswell+ (`n4`, `c4`, `c3`, `n2`, `c2`), memory-optimized `m4`/`m4n`, and
    AMD `n4d`; rejected on `e2`, Arm (`c4a`, `t2a`), and older memory-optimized
    (`m1`–`m3`). Note: x86 bare-metal (`-metal`) instances run KVM natively for
    Agent Substrate without requiring `enableNestedVirtualization: true` (but
    cannot be used with `sandbox.type: microvm` because CRD CEL requires
    `enableNestedVirtualization: true`).
-   `priorityScore`: Int 1–1000, **higher = more preferred** (GKE
    1.35.2-gke.1842000+; absent from the CRD on 1.34.10 and earlier). Overrides
    list position as the ordering mechanism. If **any** rule has a score,
    **all** must. Max **3 rules per score**; tied rules are evaluated together
    by the autoscaler expander (lowest unit cost wins, with random tie-breaking
    when costs are equal — no round-robin guarantee). See
    [prioritization](./compute-class-prioritization.md).
    -   **Observability trap:** the `ccc_priority_index` node annotation records
        the rule's **list index, not its score rank**. On a score-ordered class
        where a higher-scoring rule appears later in `priorities[]`, nodes
        receive that rule's YAML list index (e.g., `"2"`), so "% served by rule
        0" dashboards can read 0% even when the class consistently provisions
        its highest-scoring shape.
    -   **Why, in source** (`GoogleCloudPlatform/cluster-autoscaler`; see
        [code index](./compute-class-code-index.md)): the matcher has two
        methods and they disagree on a scored class.
        `matcher.FirstMatchedRule` walks `crd.Rules()` — `priorities[]` in raw
        YAML order, built with no sorting — and returns that **list index**.
        `matcher.FirstMatchedRuleGroup` walks `crd.GroupedRules()`, which groups
        by `priorityScore` sorted **descending**, and returns a **rank**.
        `nodeannotator_plugin.go` calls the former, as do backoff
        (`npc_backoff.go`), the scale-up node processor and CRD status
        reporting. Only **active migration**
        (`defrag/plugins/highprioritymigration`) uses the grouped variant, so
        its `priorityGroupIndex > 0` "node is on a lower rung" test is score
        rank. On a scored class these index different things: migration can see
        a node as already optimal (`group 0`) while the node reads
        `ccc_priority_index: 2`.
    -   **Mixed scored/unscored is not rejected — it silently degrades.**
        `withPriorityScore()` requires **all** priorities to carry a score; if
        only some do, it logs `Found mixed priorities ... Considering this CCC
        as index based` and falls back to list order. Expect no admission error.
-   `minCores`, `minMemoryGb`: Lower bounds for intent-based matching.
-   `spot`: `true` for Spot, `false` for On-Demand.
-   `location.zones`: List of zones to attempt. **Cannot combine with
    `reservations.affinity: Specific`** (error: *location config with specific
    reservations enabled*) — with Specific reservations, zones come from
    `reservations.specific[].zones` and you keep only a policy-only
    `location.locationPolicy`.
-   `location.locationPolicy`: `ANY` (default; packs for utilization, tends to
    fill one zone) or `BALANCED` (best-effort even **node** spread across zones
    at scale-up — *infrastructure* layer; still scales up if a zone is short).
    Balances nodes, **not** pods — for even *pod* distribution add pod
    `topologySpreadConstraints`/`DoNotSchedule` (*workload* layer).
-   `reservations`: `affinity: Specific` (requires `specific[]`), `AnyThenFail`
    (GKE `1.36.0-gke.3204000+`; skips On-Demand when full), `AnyBestEffort`, or
    `None` (when `reservations` is omitted on Standard GKE, GCE defaults to
    `any` and auto-consumes matching open reservations; on Autopilot or
    `spec.autopilot.enabled: true`, omitted non-TPU `reservations` defaults to
    `NO_RESERVATION`).
-   `flexStart`: `{ enabled: true }` for DWS queued provisioning. Optional
    nested `nodeRecycling: { leadTimeSeconds: <1..604800> }` specifies how many
    seconds before a Flex Start node's scheduled termination Cluster Autoscaler
    starts provisioning a replacement node (exists only under
    `priorities[].flexStart.nodeRecycling`, not top-level `spec`).
-   `gpu` / `tpu`: Accelerator requests (count, type, topology).
-   `nodepools`: (Standard Only) List of manual pool names to target.
-   `nodeLabels`: Per-priority key-value node labels (can also be set in
    `priorityDefaults` or `nodePoolConfig`). Note: sub-selecting priority rules
    via custom `nodeSelector` labels works when
    `activeMigration.optimizeRulePriority: false`, but causes continuous
    eviction churn when `optimizeRulePriority: true` (see
    [lifecycle](./compute-class-lifecycle.md)).
-   `taints`: Per-priority list of `{ key, value, effect }` taints (can also be
    set in `priorityDefaults` or `nodePoolConfig`).
-   `nodeSystemConfig` (also valid under `spec.priorityDefaults`):
    -   `linuxNodeConfig`:
        -   `sysctls` (e.g., `net.ipv4.tcp_tw_reuse: true`,
            `net.core.somaxconn: 4096`), `transparentHugepageEnabled` (`string`
            enum: `TRANSPARENT_HUGEPAGE_ENABLED_ALWAYS`,
            `TRANSPARENT_HUGEPAGE_ENABLED_MADVISE`,
            `TRANSPARENT_HUGEPAGE_ENABLED_NEVER`, or
            `TRANSPARENT_HUGEPAGE_ENABLED_UNSPECIFIED`). **Never quote integer
            or boolean values.**
        -   `swapConfig`: Node memory swap configuration (`enabled: true`,
            optional `encryptionConfig: { disabled: false }`), with **at most
            one** mutually exclusive swap backing profile: `bootDiskProfile`
            (`swapSizeGib` or `swapSizePercent` 1–50),
            `ephemeralLocalSsdProfile` (`swapSizeGib` or `swapSizePercent`
            1–80), or `dedicatedLocalSsdProfile` (`diskCount`). These three
            profiles configure **memory swap backing**, not general boot-disk
            performance tiers or workload scratch storage.
    -   `kubeletConfig`: `cpuCfsQuota`, `podPidsLimit`, and (on `spot: true`
        priorities only, GKE `1.36.0-gke.3204000+`)
        `shutdownGracePeriodSeconds` (`0`, `30`, or `120` to extend graceful
        Spot shutdown up to 120s).
-   `storage`: Set `bootDiskType`, `bootDiskSize`, `localSSDCount`, and
    `secondaryBootDisks` (`[{ diskImageName, mode: CONTAINER_IMAGE_CACHE,
    project }]` for pre-warmed container image caches) specifically for this
    priority. Overrides cluster/nodePoolConfig defaults. **This is the NODE boot
    disk, NOT the workload's data PV** — for attached PVs use a Kubernetes
    `StorageClass` (recommend the built-in `dynamic-rwo` with
    `use-allowed-disk-topology: "true"` on GKE 1.35.3-gke.1290000+; see
    [provisioning methods](./compute-class-provisioning-methods.md)).

## Important schema constraints

-   **Case Sensitivity**: `imageType` must be lowercase (e.g.,
    `cos_containerd`).
-   **Version-Gated Fields (Verify Against the Target Cluster CRD)**: Several
    fields were introduced in newer GKE releases and will be rejected only on
    older clusters:
    -   `spec.description` — GKE **1.33+**.
    -   `spec.nodePoolConfig.gvnic` (`{enabled: true}`) — GKE
        **1.34.1-gke.3759000+**.
    -   `spec.priorities[].nodeSystemConfig.linuxNodeConfig.transparentHugepageEnabled`
        — GKE **1.34.1-gke.3084001+**.
    -   `spec.priorities[].nodeSystemConfig.kubeletConfig.shutdownGracePeriodSeconds`
        (`0 | 30 | 120`, **Spot priorities only — CEL-enforced**) — GKE
        **1.36.0-gke.3204000+** (`nodeSystemConfig` itself requires 1.32+).
    -   Verify supported fields directly on the target cluster CRD:

        ```bash
        kubectl get crd computeclasses.cloud.google.com -o json \
          | jq '.spec.versions[0].schema.openAPIV3Schema.properties.spec.properties | keys'
        ```
-   **Field Nesting**: Place `spec.description` at top-level `spec`,
    `gvnic.enabled` under `spec.nodePoolConfig`, and
    `transparentHugepageEnabled` / `swapConfig` / `shutdownGracePeriodSeconds`
    (`spot: true` only) under `priorities[].nodeSystemConfig` (or
    `spec.priorityDefaults`).
-   **Spot-Only `shutdownGracePeriodSeconds`**: The CRD rejects
    `shutdownGracePeriodSeconds` on any priority that does not set `spot: true`
    (*shutdownGracePeriodSeconds is only supported for Spot*), and in
    `priorityDefaults.nodeSystemConfig` unless every priority is Spot.
-   **YAML Formatting**: ALWAYS use literal integers for fields like
    `bootDiskSize`, `minCores`, and `somaxconn`. **DO NOT wrap them in quotes.**
    -   **Correct**: `bootDiskSize: 50`
    -   **Incorrect**: `bootDiskSize: "50"`
-   **Storage**: Use `bootDiskSize`, NOT `bootDiskSizeGb`.
-   **Sandbox & microVM CEL Validation Rules (GKE 1.37.0+)**:
    -   *Rule 1 (Nested Virtualization Mandatory)*: `ComputeClass with sandbox
        type 'microvm' requires enableNestedVirtualization to be true for all
        priorities that are not preexisting nodepools`. Setting
        `priorityDefaults.enableNestedVirtualization: true` satisfies this
        requirement cleanly.
    -   *Rule 2 (Non-Empty Priorities)*: `ComputeClass with sandbox type
        'microvm' requires at least one priority to be specified`.
    -   *Hardware Compatibility*: Nested virtualization is supported on Intel
        Haswell+ (`n4`, `c4`, `c3`, `n2`, `c2`), memory-optimized `m4`/`m4n`,
        and AMD `n4d`, and rejected on `e2`, Arm (`c4a`, `t2a`), and older
        memory-optimized (`m1`–`m3`). x86 `-metal` instances run KVM natively
        for Agent Substrate without `enableNestedVirtualization: true` (but
        cannot be paired with `sandbox.type: microvm` due to Rule 1).

## `ccc_priority_index` node annotation

Behavior below follows `pkg/computeclass/nodeannotator_plugin.go` in
`GoogleCloudPlatform/cluster-autoscaler` (see
[code index](./compute-class-code-index.md)).

-   **Key is bare `ccc_priority_index`**, with **no `cloud.google.com/`
    prefix** (`CCCPriorityIndexAnnotationKey` in
    `pkg/cloudprovider/gke/labels/system_labels.go`). Querying the prefixed form
    returns nothing and looks like an unsupported cluster.
-   **It is re-derived each cycle, not a provenance record.** The annotator
    takes the node's MIG and asks which rule **matches it now**, stamping the
    first match — not which rung actually provisioned it. If two rules can
    match the same shape you always get the earlier one.
-   **Cadence `defaultInterval = 1 * time.Minute`** (`pkg/nodeannotator`),
    giving a ~60s stamping lag after node creation. A missing annotation on a
    node younger than ~1 minute is *pending*, not *absent*.
-   **No annotation at all** is a distinct state: the node has no compute-class
    label, or the cycle errored and will retry, or the cluster predates 1.33.

Sentinel values, all written to that same key:

| Value | Condition |
| --- | --- |
| `<integer>` | First rule matching the node's MIG; its **list index**. |
| `ccc_deleted` | Node carries a compute-class label whose CCC no longer exists. |
| `ccc_scale_up_anyway` | No rule matched **and** the class sets `whenUnsatisfiable: ScaleUpAnyway`. |
| `ccc_no_rule_matching` | No rule matched and it does not — a real misconfiguration. |

## Version floors by GKE release

Fields marked "no" are rejected by the Kubernetes API server on that release:

| Field / feature | 1.31 | 1.32 | 1.33 | 1.34 | 1.36 | 1.37 |
| --- | --- | --- | --- | --- | --- | --- |
| `ccc_priority_index` stamped | no | no | **yes** | yes | yes | yes |
| `priorityScore` | no | no | no | no | **yes** (1.35.2+) | yes |
| `spec.description` | no | no | **yes** | yes | yes | yes |
| `nodePoolConfig.gvnic` | no | no | no | **yes** (1.34.1+) | yes | yes |
| `priorities[].nodeSystemConfig` | no | **yes** | yes | yes | yes | yes |
| `priorities[].location` | no | no | **yes** | yes | yes | yes |
| `nodePoolConfig.sandbox.type` (gvisor) | no | no | no | no | **yes** (1.36.2+) | yes |
| `sandbox.type` (microvm) & nested-virt | no | no | no | no | no | **yes** |

-   **`ccc_priority_index` (GKE 1.33+):** Present on all active release
    channels (1.33+); absent on 1.31/1.32 clusters (nodes still provision
    normally, but are not stamped).
-   **`nodePoolConfig` on 1.31:** Supports only `serviceAccount` (not
    `imageType`, `nodeLabels`, or `taints`), and list order is the sole
    priority ordering mechanism.
-   **`nodePoolAutoCreation.enabled` (GKE 1.33.3-gke.1136000+):** Schema
    presence alone does not guarantee feature activation — check
    `status.conditions`. A class with `nodePoolAutoCreation.enabled: false` and
    no matching manual pool reports
    `CrdMisconfigured/NapDisabledAndNoMatchingNodegroups`, and **cluster-level
    NAP does not satisfy it** because the check reads the ComputeClass's own
    flag.

## `whenUnsatisfiable`

-   `DoNotScaleUp` (Default): Pods stay `Pending`. Best for specific hardware
    needs.
-   `ScaleUpAnyway`: Provisions **E2** nodes on Standard with node pool
    auto-creation. Avoid for specialized workloads.
