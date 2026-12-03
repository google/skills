# Cause classification

## Contents

- [Capacity and quota causes](#capacity-and-quota-causes): Lines 11-41
- [Node pool, IP, and auto-provisioning limits](#node-pool-ip-and-auto-provisioning-limits): Lines 43-80
- [Scheduling, storage, and ComputeClass configuration](#scheduling-storage-and-computeclass-configuration): Lines 82-114
- [Queued requests, provisioning errors, backoff, and fallback causes](#queued-requests-provisioning-errors-backoff-and-fallback-causes): Lines 116-170
- [Closing check for non-capacity causes](#closing-check-for-non-capacity-causes): Lines 172-175

## Capacity and quota causes

- **Resource unavailability in the zone**: any of these signals, each
  documented in the section next to it.
  - `scale.up.error.out.of.resources`:
    [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md.txt).
  - `GCE out of resources` in a `FailedScaleUp` Pod event:
    [Node scale up failed: Compute Engine out of resources](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md.txt).
  - `no.scale.up.nap.resource.exhausted`, or a MIG error that contains
    `ZONE_RESOURCE_POOL_EXHAUSTED`, "does not have enough resources available
    to fulfill the request", or "resource pool exhausted":
    [Check for resource unavailability](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt).
  - `ZONE_RESOURCE_POOL_EXHAUSTED_WITH_DETAILS`:
    [Resolve errors by error reasons](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md.txt).
    When the error lists recommended zones (`AVAILABLE_ZONES` in the message,
    or `zonesAvailable` in the error details), record them for Step 4.
  - `RESOURCE_POOL_EXHAUSTED` as the per-ComputeClass failure reason:
    [Interpret failure reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt).
  - `GCE_STOCKOUT` for TPUs:
    [Insufficient TPU resources to satisfy the TPU request](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md.txt).

  Confirm with
  [Check for resource unavailability](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  and go to Step 4.
- **Compute Engine quota limit**: `scale.up.error.quota.exceeded`,
  `QUOTA_EXCEEDED`, or a relevant quota at its limit. Confirm with
  [Verify project quotas](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  (and for TPUs,
  [Insufficient quota to satisfy the TPU request](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md.txt))
  and go to Step 4. When quota and resource unavailability both appear for
  the same workload, report them as two findings and handle both in Step 4.

## Node pool, IP, and auto-provisioning limits

- **IP range exhausted (not capacity)**: `scale.up.error.ip.space.exhausted`
  or `IP_SPACE_EXHAUSTED`. Point the user to
  [Not enough free IP address space for Pods](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/vpc-clusters.md.txt)
  and don't propose a fallback change.
- **Node pool at its maximum size (not capacity)**: the node pool's node count
  equals its autoscaling maximum and the autoscaler skips it. Per
  [Minimum and maximum node pool size](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/cluster-autoscaler.md.txt)
  the node pool does not scale above the maximum you specified; point the
  user to
  [Enabling autoscaling for an existing node pool](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cluster-autoscaler.md.txt)
  to raise the limit.
- **Node auto-provisioning could not add a node group in the zone**:
  `no.scale.up.nap.pod.zonal.resources.exceeded`. It has three documented
  causes in
  [NoScaleUp Pod-group-level node auto-provisioning reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md.txt)
  (cluster-wide limits, zone resources, or no fitting machine type), so don't
  report it as a capacity constraint yet. Check the other two causes first,
  and stop at the first check that finds the cause:
  1. The limits, with
     [Check resource limits for node pool auto-creation](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt).
     If the limits are the cause, point the user to that section's fix.
  2. Whether a machine type fits the Pod's requests, with
     [Verify Pod resource requests](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt).
     If none fits, point the user to that section's resolution. If the
     workload uses no custom ComputeClass, point the user to the mitigation
     for this message in
     [NoScaleUp Pod-group-level node auto-provisioning reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md.txt)
     instead.
  3. On Autopilot clusters, both checks in
     [Nodes fail to scale up: Pod zonal resources exceeded](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md.txt).
     If the Pods' requests are the cause, point the user to that section.
     If the Pod IP address range is too small, point the user to
     [Not enough free IP address space for Pods](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/vpc-clusters.md.txt).

  Only when none of these checks finds the cause, treat the message as
  resource unavailability and go to Step 4.

## Scheduling, storage, and ComputeClass configuration

- **Scheduling constraint (not capacity)**: `no.scale.up.mig.failing.predicate`,
  `no.scale.up.nap.pod.zonal.failing.predicates`, or `FailedScheduling` that
  names taints, affinity, or volume node affinity. Follow
  [Verify Pod resource requests](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  and
  [Check for conflicting taints and tolerations](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  and point the user to the fix. A PersistentVolume zone conflict stays in
  this skill:
  [Check for resource unavailability](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  names a Pod "constrained by PersistentVolume affinity to a zone that's
  experiencing resource unavailability" as a resource unavailability case. If
  the volume's zone shows one of the resource unavailability signals above,
  classify the cause as resource unavailability and go to Step 4. If it shows
  none, the conflict is not a capacity constraint: report the volume's zone
  and the zones that the priority rules or node pools allow, and point the
  user, for a custom ComputeClass, to the "location" section of
  [ComputeClass](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md.txt),
  for manually created node pools, to "Considerations" of
  [Place GKE Pods in specific zones](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/gke-zonal-topology.md.txt)
  (node pools with nodes in the requested zones), and, for new volumes, to
  [Improve scheduling reliability by using StorageClasses](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md.txt).
  Hand off only volume problems that aren't about the zone to
  `gke-storage-troubleshooting`.
- **ComputeClass configuration (not capacity)**: the `Health` condition is
  `False` with `NodePoolNotExist`, `ReservationUnusable`, or `Invalid machine
  type`, or the Pod selects a ComputeClass that doesn't exist. Point the user
  to the fix for that `Reason` in
  [Check ComputeClass health and status](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  or to
  [Verify Pod status and selector](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  for the selector.

## Queued requests, provisioning errors, backoff, and fallback causes

- **Flex-start request waiting for capacity**: a node pool that uses
  flex-start with queued provisioning has a `ProvisioningRequest` that stays
  queued. Point the user to
  [Observe the status of a Provisioning Request](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/provisioningrequest.md.txt)
  which covers `Failed=true` and `ResourcePoolExhausted`.
- **Provisioning error (not capacity)**: `PERMISSIONS_ERROR`,
  `scale.up.error.service.account.deleted`,
  `scale.up.error.waiting.for.instances.timeout`, or another error. Point the
  user to the mitigation for that message in
  [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md.txt)
  or in
  [Interpret failure reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
  for GKE 1.37 and later.
- **TPU node pool queued for capacity**: the user reports that node pool
  creation said that nodes can't be created "due to lack of capacity", and
  the provisioning request remains in the `Provisioning` state. Per
  [How GKE handles capacity issues](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md.txt)
  GKE queues the request and creates the nodes when capacity becomes
  available. Point the user to that section for what they can do while the
  request is queued, and to
  [Insufficient TPU resources to satisfy the TPU request](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md.txt)
  for the consumption options. Don't delete the node pool or the queued
  request yourself.
- **Scale-up in backoff**: the top-level reason `no.scale.up.in.backoff`. If
  an attributed scale-up error is also in the window, classify that error.
  If this reason is the only signal, per
  [NoScaleUp top-level reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md.txt)
  the message should be transient: ask the user to check again after a few
  minutes, and if it persists, direct the user to Cloud Customer Care by
  following
  [Get support](https://docs.cloud.google.com/kubernetes-engine/docs/getting-support.md.txt).
  If a priority rule also sets `flexStart` with
  `capacityCheckWaitTimeSeconds`, apply the "Flex-start priority within its
  configured wait" bullet as well.
- **Another documented reason**: any other `noScaleUp` reason, such as
  `no.scale.up.mig.skipped` or `no.scale.up.nap.disabled`. Point the user to
  the mitigation for that message in
  [Reasons for a noScaleUp event](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md.txt)
  (including "NoScaleUp MIG-level reasons" for MIG-level messages).
- **Flex-start priority within its configured wait**: no scale-up error is
  attributed to the workload yet, and a priority rule recorded in Step 2
  sets `flexStart` and `capacityCheckWaitTimeSeconds`. Configuration, not a
  signal, identifies this cause: go to the "Fallback delay on a priority"
  pattern in `references/fallback-patterns.md` before you treat the evidence
  as matching none of these causes.
- **Readable evidence that matches none of these causes**: per
  [NoScaleUp event](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cluster-autoscaler-visibility.md.txt)
  `noScaleUp` events are best-effort and don't cover all possible reasons.
  Report what you checked and direct the user to Cloud Customer Care by
  following
  [Get support](https://docs.cloud.google.com/kubernetes-engine/docs/getting-support.md.txt).
- **Insufficient evidence**: no autoscaler evidence is readable. Name the
  missing access, report hypotheses only, and ask the user for the events.

## Closing check for non-capacity causes

Before closing a non-capacity cause, also check
[Check if the issue is caused by a limitation](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md.txt).
