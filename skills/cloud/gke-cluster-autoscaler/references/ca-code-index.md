# Cluster Autoscaler authoritative code index

This reference maps GKE Cluster Autoscaler behavioral domains, limits, and
troubleshooting events directly to source files and key function symbols in the
open-source repository (`main` branch):
[https://github.com/GoogleCloudPlatform/cluster-autoscaler](https://github.com/GoogleCloudPlatform/cluster-autoscaler).

When verifying behavior or investigating edge cases, default to fetching
read-only raw source files directly from GitHub (or official `.md.txt` GKE
documentation). Ask for explicit user confirmation before running `git clone`
onto the local host.

---

## Code mapping by behavioral domain

### 1. Location policies and balancing

| Behavior / Feature | Source File Path | Key Structs & Functions | Behavioral Notes |
|---|---|---|---|
| **`locationPolicy: BALANCED`** | `pkg/processors/locationpolicy/location_policy_processor.go` | `Processor.BalanceScaleUpBetweenGroups`, `BalancingNodeGroupSetProcessor` | Best-effort balancing across zones. Skews unconstrained pods across healthy zones during single-zone stockout without falling back to lower tiers. |
| **`locationPolicy: ANY`** | `pkg/processors/locationpolicy/location_policy_any_balancer.go` | `locationPolicyAnyBalancer.Balance`, `consultRecommendLocations` | Consults GCE Recommend Locations API to select optimal zone based on real-time fleet availability. |
| **Pod topology spread integration** | `pkg/podtopologyspread/pod_topology_spread_processor.go` | `PodTopologySpreadProcessor.Process` | Enforces zonal topology spread constraints during node group expansion simulations. |

---

### 2. Standby capacity, buffers, and quotas

| Behavior / Feature | Source File Path | Key Structs & Functions | Behavioral Notes |
|---|---|---|---|
| **`CapacityQuota` selector validation** | Admission-time ValidatingAdmissionPolicy (`capacityquota-blocklisted-selectors.gke.io`) and `pkg/capacityquota/validator.go` | `BlocklistedLabelsValidator`, `Validate` | Both admission-time VAP and controller-side validation reject `node.kubernetes.io/instance-type` and `beta.kubernetes.io/instance-type` in selectors. Scale-up enforcement caps `cpu`, `memory`, `nodes`, `nvidia.com/gpu`, and `google.com/tpu` and emits `exceeded quota: "CapacityQuota/<name>"`. |
| **`CapacityBuffer` in-memory simulation** | `pkg/processors/capacitybuffers/gke_buffers_controller.go`, `pkg/autoscaler/processors.go` | `InitializeAndRunBufferController`, `NewCapacityBufferClientIfCRDPresent`, `IsCapacityBufferCRDPresent`, `ColdProvisioningStrategy`, `cbPodInjectionProcessor` | CRD group `autoscaling.x-k8s.io`, active (`buffer.x-k8s.io/active-capacity`) and standby (`ColdProvisioningStrategy` = `buffer.gke.io/standby-capacity`). Constructs upstream `controller.NewBufferController` and wires upstream `CapacityBufferPodListProcessor` via `cbPodInjectionProcessor` to simulate buffer pods in memory so buffer nodes stay empty and real workloads schedule directly without eviction or preemption. |
| **Native `minimumCapacity` fake pods** | `pkg/computeclass/processors/min_capacity_pod_list_processor.go` | `MinCapacityPodListProcessor.Process` | Available GKE `1.36.3-gke.1253000+` for explicit `machineType` rules (incompatible with `buffers`). Injects synthetic in-memory fake pods (`min-nodes-fake-ccc-pod`, `min-nodes-fake-priority-pod`) into scale-down/scale-up simulations. |
| **GCE reservation cache lag** | `pkg/cloudprovider/gke/gceclient/reservations_puller.go` | `reservationsPuller.run`, `inactiveSleep = 1 hour` | Cluster Autoscaler polls reservations every 1h with jitter when none exist, causing ~30m cache discovery lag on newly created reservations. |
| **GCE reservation shape matching** | `pkg/reservations/matcher.go`, `pkg/reservations/affinity.go` | `MatchingUnusedReservations`, `MatchSpecificReservationShapeWithReasons`, `MatchAggregateReservationShapeWithReasons` | Matches `Specific`, `AnyBestEffort`, and `AnyThenFail` reservation affinities against node templates and reports shape mismatch reasons. |

---

### 3. Visibility and scale-down blocking

| Behavior / Feature | Source File Path | Key Structs & Functions | Behavioral Notes |
|---|---|---|---|
| **No-scale-down event classification** | `pkg/visibility/noscaledown/no_scale_down.go` | `VisibilityProcessor.Process` | Generates structured visibility events for nodes blocked from scale-down. |
| **Drainability and eviction blockers** | `pkg/visibility/types/messages.go` | `NoScaleDownNodePodNotSafeToEvictAnnotation`, `NoScaleDownNodePodNotEnoughPdb`, `NoScaleDownNodePodKubeSystemUnmovable` | Defines exact message constants emitted to Cloud Logging (`container.googleapis.com/cluster-autoscaler-visibility`). |
| **DaemonSet filtering** | `pkg/defrag/processor/simulation.go` | `podutils.FilterRecreatablePods` | Strips DaemonSet pods from node removal simulations; DaemonSets do not block node scale-down. |
| **Standard GCE MIG backoff schedule** | `pkg/backoff/gke_mig_backoff.go` | `singleMigBackoff`, `NodeGroupBackoffResetTimeout = 3 * time.Hour` | Exponential backoff curve (5m -> 10m -> 20m -> 30m) with 3-hour reset window for manual node pools. |
| **ComputeClass status backoff timers** | `pkg/computeclass/status/history/crd_backoff_observer.go` | `CrdBackoffObserver.OnNpcBackoff`, `OnBackoff` | Emits `ProvisioningSuspended` and `ProvisioningConstrained` with `lastTransitionTime` and `until YYYY-MM-DD HH:MM:SS UTC` (flushed to Cloud Audit Logs under `com.google.cloud.v1.computeclasses.status`). Proactive synchronous capacity filtering emits `CapacityConstrained` with no fixed `until` timestamp and refreshes Compute Engine availability every 10–20 seconds. |

---

## Code verification instructions

When troubleshooting or investigating behavioral changes (using read-only raw
GitHub source fetches by default; only run `git` commands below after explicit
user confirmation to clone locally):

1. **Search Git Log by Symbol:**
   ```bash
   git log -S "<function_or_const_name>" -p -- <filepath>
   ```
2. **Inspect Blame on Target File:**
   ```bash
   git blame -L <start_line>,<end_line> <filepath>
   ```
3. **Trace Behavioral Evolution:**
   - Determine the commit date and message when a logic branch was altered.
   - If the exact GKE patch version is unreleased or not yet documented,
     communicate the commit hash, upstream PR, and date range to the user.
