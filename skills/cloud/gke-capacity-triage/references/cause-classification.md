# Cause classification

## Table of Contents

- [Attribute evidence first](#attribute-evidence-first): Lines 12-30
- [Capacity and quota causes](#capacity-and-quota-causes): Lines 32-124
- [Node pool, IP, and auto-provisioning limits](#node-pool-ip-and-auto-provisioning-limits): Lines 126-173
- [Scheduling and ComputeClass config](#scheduling-and-computeclass-config): Lines 175-243
- [Queued, backoff, and other causes](#queued-backoff-and-other-causes): Lines 245-309
- [Closing check for non-capacity causes](#closing-check-for-non-capacity-causes): Lines 311-314

## Attribute evidence first

A scale-up error is in an `eventResult` event, which lists event IDs and error
messages but no Pods. Match each `eventResult` to the `scaleUp` event that has
the same `eventId` and check that event's `triggeringPods`, as in steps 3–5 of
[Example: Troubleshoot an issue over 72 hours old](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md).
For a `noScaleUp` event, check `unhandledPodGroups`: the Pods are grouped by
their immediate controller, and each group shows one example Pod
(`samplePod`). The event fields are described in the "ScaleUp event",
"EventResult event", and "NoScaleUp event" sections of
[View cluster autoscaler events and metrics](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cluster-autoscaler-visibility.md).
Per those sections, `triggeringPods` and `unhandledPodGroups` are each
truncated to 50 entries: when `triggeringPodsTotalCount` or
`unhandledPodGroupsTotalCount` is higher than the number of entries shown, say
that the workload can be missing from the list for that reason. `skippedMigs`
reasons and the top-level `reason` and `napFailureReason` name no Pods: report
them as cluster-wide, not as evidence for this workload alone. If no event
names the workload, say that the error may belong to another workload and
lower your confidence.

## Capacity and quota causes

- **Resource unavailability in the zone**: any of these signals, each
  documented in the section next to it.
  - `scale.up.error.out.of.resources`:
    [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md).
  - `scale.up.error.invalid.reservation` when the workload doesn't use a
    reservation and isn't targeting an unsupported flex-start TPU zone:
    [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md)
    and
    [Resolve resource availability errors](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md).
    If the workload uses flex-start without a reservation, check the
    "Requirements" section of
    [About GPU, TPU, and H4D consumption with flex-start provisioning mode](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/dws.md)
    first; if the target zone doesn't support flex-start for the requested TPU
    version, classify it under "Unsupported flex-start TPU zone (not
    capacity)" below instead. If the workload uses a reservation, classify it
    under "Reservation failure or exhaustion" below.
  - `scale.up.error.waiting.for.instances.timeout` for TPU workloads
    (including Spot VMs) when Compute Engine doesn't allocate the requested
    TPU capacity before the node provisioning timeout expires: present all
    three mitigations in
    [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md)
    (retrying later, using another zone that supports the TPU version, or
    using a reservation per the "Reservation consumption options in GKE" and
    "Consuming TPU reservations" sections of
    [Consuming reserved zonal resources](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/consuming-reservations.md))
    and go to Step 4 (`references/accelerators-and-reservations.md`, "TPU
    slices"). If the cause of the timeout isn't yet clear, check MIG instance
    errors first using only the read-only step 1 of
    [MIG instances failed to appear in time](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md);
    for non-capacity timeout causes, see "Provisioning error (not capacity)"
    below.
  - `GCE out of resources` in a `FailedScaleUp` Pod event:
    [Node scale up failed: Compute Engine out of resources](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md).
  - `no.scale.up.nap.resource.exhausted`, or a MIG error that contains
    `ZONE_RESOURCE_POOL_EXHAUSTED`, "does not have enough resources available
    to fulfill the request", or "resource pool exhausted":
    [Check for resource unavailability](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md).
  - `ZONE_RESOURCE_POOL_EXHAUSTED_WITH_DETAILS`:
    [Resolve errors by error reasons](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md).
    When the error lists recommended zones (`AVAILABLE_ZONES` in the message,
    or `zonesAvailable` in the error details), record them for Step 4.
  - `RESOURCE_POOL_EXHAUSTED`, `INSUFFICIENT_CAPACITY`, or
    `INVALID_RESERVATION` when the node pool doesn't consume a reservation:
    [Interpret failure reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md);
    or `ProvisioningSuspended` or `ProvisioningConstrained` with reason
    `OutOfResources` or `CapacityConstrained`:
    [Issues with node creation and fallback behavior](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md).
  - `GCE_STOCKOUT` for TPUs:
    [How GKE handles capacity issues](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md).

  Confirm with
  [Check for resource unavailability](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  and go to Step 4.
- **Compute Engine quota limit**: `scale.up.error.quota.exceeded`,
  `QUOTA_EXCEEDED`, `ProvisioningSuspended` or `ProvisioningConstrained` with
  reason `QuotaExceeded` (see
  [Issues with node creation and fallback behavior](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)),
  or a relevant quota at its limit. Confirm with
  [Verify project quotas](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  (and for TPUs,
  [Insufficient quota to satisfy the TPU request](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md))
  and go to Step 4. When quota and resource unavailability both appear for
  the same workload, report them as two findings and handle both in Step 4.
- **Reservation failure or exhaustion**: `scale.up.error.invalid.reservation`
  when the workload uses a reservation (see
  [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md);
  if the workload doesn't use a reservation, classify it under "Unsupported
  flex-start TPU zone (not capacity)" below when a flex-start TPU request
  targets an unsupported zone, or under "Resource unavailability in the zone"
  above otherwise), `ProvisioningConstrained` with reason
  `ReservationCapacityExceeded` (see
  [Issues with node creation and fallback behavior](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)),
  or a reservation failure reason from
  [Interpret failure reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  (`RESERVATION_CAPACITY_EXCEEDED`, `AUTOMATIC_RESERVATIONS_NO_CAPACITY`,
  `RESERVATION_NOT_FOUND`, `RESERVATION_NOT_READY`,
  `RESERVATION_INCOMPATIBLE`, `AUTOMATIC_RESERVATIONS_NOT_AVAILABLE`, or
  `INVALID_RESERVATION` when the priority consumes a reservation; if the
  node pool doesn't consume a reservation, classify `INVALID_RESERVATION` as
  resource unavailability above). Go to Step 4 and open
  `references/accelerators-and-reservations.md` to check the reservation, its
  consumable instances, shared-project settings, the one-hour discovery
  window, and the Standard-cluster TPU reservation hand-off before pointing
  the user to the corrective action in "Interpret failure reasons" or, for
  `scale.up.error.invalid.reservation`, to
  [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md)
  and the "Reservation consumption options in GKE", "Consuming a specific
  single-project reservation", "Consuming a specific shared reservation", and
  "Troubleshooting consuming reservations in Autopilot" sections of
  [Consuming reserved zonal resources](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/consuming-reservations.md)
  to verify the reservation name, zone, project, and machine configuration.

## Node pool, IP, and auto-provisioning limits

- **IP range exhausted (not capacity)**: `scale.up.error.ip.space.exhausted`,
  `IP_SPACE_EXHAUSTED`, or `ProvisioningSuspended` or
  `ProvisioningConstrained` with reason `IpSpaceExhausted` (see
  [Issues with node creation and fallback behavior](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)).
  Point the user to
  [Not enough free IP address space for Pods](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/vpc-clusters.md)
  and don't propose a fallback change.
- **Node pool at its maximum size (not capacity)**: the node pool's node count
  equals its autoscaling maximum and the autoscaler skips it. Per
  [Minimum and maximum node pool size](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/cluster-autoscaler.md)
  the node pool does not scale above the maximum you specified; point the
  user to
  [Enabling autoscaling for an existing node pool](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cluster-autoscaler.md)
  to raise the limit.
- **Node auto-provisioning could not add a node group in the zone**:
  `no.scale.up.nap.pod.zonal.resources.exceeded`. Per
  [NoScaleUp Pod-group-level node auto-provisioning reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md),
  this message has three documented causes (always name all three and don't
  report a capacity constraint yet): violating the cluster-wide maximum
  resource limits, exceeding the available resources in the zone, or having
  no machine type that fits the request. Check the two non-capacity causes
  first, and stop at the first check that finds the cause:
  1. **Cluster-wide resource limits**: compare current cluster capacity plus
     a new node against the maximum limits using
     [Check resource limits for node pool auto-creation](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md).
     If the limits are exceeded or current usage leaves too little headroom
     for a new node, report the cluster-wide limit as the cause (or likely
     cause when the new node size isn't shown) and point the user to that
     section's fix.
  2. **No fitting machine type**: check whether a machine type fits the
     Pod's requests with
     [Verify Pod resource requests](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md).
     If none fits, point the user to that section's resolution. If the
     workload uses no custom ComputeClass, point the user to the mitigation
     for this message in
     [NoScaleUp Pod-group-level node auto-provisioning reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md)
     instead.

  On Autopilot clusters, also run both checks in
  [Nodes fail to scale up: Pod zonal resources exceeded](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md):
  if the Pods' requests are the cause, point the user to that section; if
  the Pod IP address range is too small, point the user to
  [Not enough free IP address space for Pods](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/vpc-clusters.md).
  Only when none of these checks finds the cause, treat the message as
  resource unavailability (exceeding the available resources in the zone)
  and go to Step 4.

## Scheduling and ComputeClass config

- **Unsupported flex-start TPU zone (not capacity)**:
  `scale.up.error.invalid.reservation` for a workload that uses flex-start
  without a reservation when the target zone isn't listed for the requested
  TPU version in the "Requirements" section of
  [About GPU, TPU, and H4D consumption with flex-start provisioning mode](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/dws.md)
  (see
  [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md)).
  Don't treat an unsupported zone as temporary resource unavailability. Report
  the unsupported zone, quote the supported zones for that TPU version from
  "Requirements", and point the user to the Autopilot and Standard
  zone-restriction guidance in "Requirements" and to
  [Zonal placement methods](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/gke-zonal-topology.md).
  If a ComputeClass priority needs to change, go to Step 4 ("TPU slices" in
  `references/accelerators-and-reservations.md`). Otherwise, report "no
  ComputeClass change", run "Closing check for non-capacity causes" below, and
  stop.
- **Scheduling constraint (not capacity)**: `no.scale.up.mig.failing.predicate`,
  `no.scale.up.nap.pod.zonal.failing.predicates`, or `FailedScheduling` that
  names taints, affinity, or volume node affinity. Follow
  [Verify Pod resource requests](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  and
  [Check for conflicting taints and tolerations](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  and point the user to the fix. A PersistentVolume zone conflict stays in
  this skill:
  [Check for resource unavailability](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  names a Pod "constrained by PersistentVolume affinity to a zone that's
  experiencing resource unavailability" as a resource unavailability case. If
  the volume's zone shows one of the resource unavailability signals above,
  classify the cause as resource unavailability and go to Step 4. If it shows
  none, the conflict is not a capacity constraint: report the volume's zone
  and the zones that the priority rules or node pools allow, and point the
  user, for a custom ComputeClass, to the "location" section of
  [ComputeClass](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md),
  for manually created node pools, to "Considerations" of
  [Place GKE Pods in specific zones](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/gke-zonal-topology.md)
  (node pools with nodes in the requested zones), and, for new volumes, to
  [Improve scheduling reliability by using StorageClasses](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md).
  Hand off only volume problems that aren't about the zone to
  `gke-storage-troubleshooting`.
- **ComputeClass configuration (not capacity)**: the `Health` condition is
  `False` with `NodePoolNotExist`, `ReservationUnusable`, or `Invalid machine
  type`, `ProvisioningConstrained` has reason `IncorrectConfig` (a subset of
  the possible hardware configurations in the priority rule isn't compatible
  with its parameters), or the Pod selects a ComputeClass that doesn't exist.
  Point the user to the fix for that `Reason` in
  [Check ComputeClass health and status](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md),
  to
  [Issues with node creation and fallback behavior](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  and the "priorities" section of
  [ComputeClass](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md)
  for `IncorrectConfig`, or to
  [Verify Pod status and selector](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  for the selector.
- **Capacity buffer that didn't help**: the workload relies on a capacity
  buffer, and the buffer or its ComputeClass reports a condition, or standby
  nodes fail to resume. Match the condition or the audit-log error to the
  "Capacity buffer not ready due to billing model", "Buffer Pods aren't
  scheduled on nodes provisioned by custom ComputeClasses", "Standby buffer
  nodes fail to resume", or "Capacity buffer fails to provision due to quota
  limits" section of
  [Troubleshoot capacity buffers](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/capacity-buffers.md)
  (for the `spec.buffers` field of a ComputeClass,
  [Troubleshoot capacity buffer issues](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)),
  report what that section says in its words, and point the user to its
  resolution. Report it as a separate finding about the buffer: it names no
  Pods, so it is not evidence for this workload alone. Classify the scale-up
  error that keeps the Pods Pending with the other bullets in this file.

## Queued, backoff, and other causes

- **Flex-start request waiting for capacity**: a node pool that uses
  flex-start with queued provisioning has a `ProvisioningRequest` that stays
  queued. Point the user to
  [Observe the status of a Provisioning Request](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/provisioningrequest.md)
  which covers `Failed=true` and `ResourcePoolExhausted`.
- **Provisioning error (not capacity)**: `PERMISSIONS_ERROR`,
  `scale.up.error.service.account.deleted`,
  `scale.up.error.waiting.for.instances.timeout` (or `timeout` on GKE 1.37
  and later) for non-capacity causes, or another non-capacity,
  non-reservation error. For `scale.up.error.waiting.for.instances.timeout`
  (or `timeout`), check MIG instance errors first using only the read-only
  step 1 of
  [MIG instances failed to appear in time](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md):
  if the MIG reports `ZONE_RESOURCE_POOL_EXHAUSTED`, `QUOTA_EXCEEDED`, or
  `IP_SPACE_EXHAUSTED`, classify by that underlying error above; and for TPU
  workloads (including Spot VMs) when Compute Engine doesn't allocate the
  requested TPU capacity before the timeout expires, classify under "Resource
  unavailability in the zone" above and go to Step 4. For instances that
  booted but didn't register or other non-capacity errors, point the user to
  the mitigation for that message in
  [ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md),
  [MIG instances failed to appear in time](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md),
  or
  [Interpret failure reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
  for GKE 1.37 and later.
- **TPU node pool queued for capacity**: the user reports that node pool
  creation said that nodes can't be created "due to lack of capacity", and
  the provisioning request remains in the `Provisioning` state. Per
  [How GKE handles capacity issues](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md)
  GKE queues the request and creates the nodes when capacity becomes
  available. Point the user to that section for what they can do while the
  request is queued, and to the consumption options in that same section.
  Don't delete the node pool or the queued request yourself.
- **Scale-up in backoff**: the top-level reason `no.scale.up.in.backoff`. If
  an attributed scale-up error is also in the window, classify that error.
  If this reason is the only signal, per
  [NoScaleUp top-level reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md)
  the message should be transient: ask the user to check again after a few
  minutes, and if it persists, direct the user to Cloud Customer Care by
  following
  [Get support](https://docs.cloud.google.com/kubernetes-engine/docs/getting-support.md).
  If a priority rule also sets `flexStart` with
  `capacityCheckWaitTimeSeconds`, apply the "Flex-start priority within its
  configured wait" bullet as well.
- **Another documented reason**: any other `noScaleUp` reason, such as
  `no.scale.up.mig.skipped` or `no.scale.up.nap.disabled`. Point the user to
  the mitigation for that message in
  [Reasons for a noScaleUp event](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md)
  (including "NoScaleUp MIG-level reasons" for MIG-level messages).
- **Flex-start priority within its configured wait**: no scale-up error is
  attributed to the workload yet, and a priority rule recorded in Step 2
  sets `flexStart` and `capacityCheckWaitTimeSeconds`. Configuration, not a
  signal, identifies this cause: go to the "Fallback delay on a priority"
  pattern in `references/fallback-patterns.md` before you treat the evidence
  as matching none of these causes.
- **Readable evidence that matches none of these causes**: per
  [NoScaleUp event](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cluster-autoscaler-visibility.md)
  `noScaleUp` events are best-effort and don't cover all possible reasons.
  Report what you checked and direct the user to Cloud Customer Care by
  following
  [Get support](https://docs.cloud.google.com/kubernetes-engine/docs/getting-support.md).
- **Insufficient evidence**: no autoscaler evidence is readable. Name the
  missing access, report hypotheses only, and ask the user for the events.

## Closing check for non-capacity causes

Before closing a non-capacity cause, also check
[Check if the issue is caused by a limitation](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md).
