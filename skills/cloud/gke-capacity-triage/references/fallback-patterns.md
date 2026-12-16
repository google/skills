# General, storage, and Spot fallback patterns

Step 4 always uses this file. `SKILL.md` Step 4 says when to also read
`references/accelerators-and-reservations.md`.

## Table of Contents

- [Quota limit](#quota-limit): Lines 18-55
- [Fallback delay on a priority](#fallback-delay-on-a-priority): Lines 57-87
- [One zone or one machine series](#one-zone-or-one-machine-series): Lines 89-105
- [Zone pinned by the Pod](#zone-pinned-by-the-pod): Lines 107-136
- [Only large machine types](#only-large-machine-types): Lines 138-147
- [Disk type that the fallback series can't attach](#disk-type-that-the-fallback-series-cant-attach): Lines 149-163
- [Spot-only priorities](#spot-only-priorities): Lines 165-183
- [Last-resort behavior and recovery](#last-resort-behavior-and-recovery): Lines 185-199
- [No custom ComputeClass](#no-custom-computeclass): Lines 201-222

## Quota limit

Read the quota name from the MIG's **Errors** tab, as described in
[ScaleUp errors](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md).
Before you say whether a fallback can help, work out which quotas in
`{project_id}` each priority rule draws on. Use the "Regional and global
quotas", "CPU quota limits", "Disk quotas", "GPU quota", "TPU quota",
"Preemptible quotas", and "External IP addresses" sections of
[Allocation quotas](https://docs.cloud.google.com/compute/resource-usage.md),
and take each quota's name and dimension from those sections, not from the
machine series name. "GPU quota" and "TPU quota" say that standard and Spot
VMs have different quotas, and "Preemptible quotas" says that Spot VMs and
Flex-start VMs consume preemptible quota after the project requests it, and
standard quota if the project has never requested preemptible quota, so a
zero preemptible limit in such a project is not a finding. Cite the specific
section of Allocation quotas (such as "CPU quota limits", "Disk quotas", or
"Preemptible quotas") for each quota finding, and report a quota that you
could not read as unverified, never as zero or as having room.

For flex-start with queued provisioning,
[Troubleshoot quota issues](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/provisioningrequest.md)
says that all VMs provisioned by Provisioning Request requests use
preemptible quotas. For TPU reservations,
[Quota for on-demand or Spot VMs](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md)
says that a TPU slice node pool that consumes a TPU reservation does not
require any TPU quota (see also "Insufficient quota to satisfy the TPU
request" on that page for TPU quota troubleshooting). Per
[Analyze autoscaler fallback behavior](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
the cluster autoscaler immediately tries the next priority rule after a
`QUOTA_EXCEEDED` error, and the same section states one exception: "There is
no waiting period before GKE falls back to the next priority, except when
using TPUs or the Flex Start provisioning model, which support a
configurable delay." Say so, apply the "Fallback delay on a priority"
pattern before you call the fallback immediate, and note that a fallback
helps only if every CPU, GPU, TPU, storage, and IP quota it draws on has
room. For the quota itself, point the user to the increase request in
[Verify project quotas](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
and report it separately from the capacity finding.

## Fallback delay on a priority

Check whether a priority rule sets `capacityCheckWaitTimeSeconds`, described
in the "priorities" section of
[ComputeClass](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md).
Per that section, the field is the duration for which GKE attempts to
provision the priority before falling back to lower priorities, values
shorter than the time required for the initial provisioning attempt are
ignored, and the field is "Only supported for flex-start priorities, except
single-host TPUs". If it's set on a flex-start priority other than a
single-host TPU, report the value and say that GKE attempts that priority
for that duration before it falls back. If that delay is the only finding,
report "no ComputeClass change"; whether to change the value is the user's
decision. If it's set on a single-host TPU priority (see the "Single-host
TPU slice node pools" and "Multi-host TPU slice node pools" sections of
[About TPUs in GKE](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/tpus.md);
if the recorded `tpu` fields don't tell you which, ask the user), cite that
sentence, don't state that the delay applies, and, if no other Step 4
pattern applies, continue with the "Readable evidence that matches none of
these causes" bullet in `references/cause-classification.md`. If it's set on
a TPU priority that doesn't use flex-start, cite that sentence and the
exception in
[Analyze autoscaler fallback behavior](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
("TPUs or the Flex Start provisioning model"), say that the two pages
differ, and don't state whether the delay applies. If it's unset, treat the
fallback as immediate: per the "priorities" section of
[ComputeClass](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md),
GKE falls back as soon as the initial provisioning attempt is unsuccessful.
When `capacityCheckWaitTimeSeconds` is not set, state in the report that
priority fallback is immediate for each attributed error (a resource
unavailability error as well as `QUOTA_EXCEEDED`).

## One zone or one machine series

Every priority rule allows the same zone, or only one `machineFamily` or
`machineType`. Follow
[Choose your fallback compute priorities](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md)
and
[Request machine series instead of machine types](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md)
to widen the class. If `{location}` is a single zone (zonal cluster), widen
machine series, not ComputeClass zones: "Considerations" of
[Place GKE Pods in specific zones](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/gke-zonal-topology.md)
says that Standard clusters must be regional clusters. When the error lists
recommended zones (recorded in Step 3), propose those zones, as described in
[Resolve errors by error reasons](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md).
Per that section, when no other zones in the region have capacity, the error
message doesn't list alternative zones. For a TPU priority, don't add a
machine-series fallback; see the "TPU slices" pattern in
`references/accelerators-and-reservations.md`.

## Zone pinned by the Pod

The Pod pins a zone with `nodeSelector` or `nodeAffinity`, uses required
zonal `podAntiAffinity` across more replicas than eligible zones, or has a
topology spread constraint with `whenUnsatisfiable: DoNotSchedule`. Point the
user to the Pod-level fix that the docs give, and say that it is the user's
decision:

- For the topology spread constraint: per "Limitations" of
  [About GKE cluster autoscaling](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/cluster-autoscaler.md),
  the cluster autoscaler does not support strict Pod topology spread
  constraints when `whenUnsatisfiable` is `DoNotSchedule`, and the spread
  requirements can be softened by setting `ScheduleAnyway`.
- For a `nodeSelector` or `nodeAffinity` zone pin: per
  [Node scale up failed: Compute Engine out of resources](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md),
  "If your Pod has a zonal restriction such as a topology selector, remove
  the restriction if you can." To let the Pods run in more zones instead,
  the user can follow
  [Place Pods in multiple zones using nodeAffinity](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/gke-zonal-topology.md).
  If a bound zonal volume also pins the zone, report both pins and use the
  "Disk type that the fallback series can't attach" pattern for the fix
  instead of proposing to remove the Pod's pin.
- For required `podAntiAffinity`: point the user to the mitigation for the
  anti-affinity messages in
  [Node auto-provisioning fails scheduling predicates](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/cluster-autoscaler-scale-up.md).

Don't propose ComputeClass zones in the same change. Per the caution in
[Prioritize Pod placement in selected zones using a compute class](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/gke-zonal-topology.md):
"We don't recommend combining zonal preferences in compute classes with
previous zonal topology methods in Kubernetes."

## Only large machine types

The priorities allow only large shapes and nothing smaller. Per
[Node scale up failed: Compute Engine out of resources](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md)
smaller machine types are more likely to have available resources (the note
in
[Overview of Spot VMs in GKE](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/spot-vms.md)
gives the same advice for Spot VMs). Propose smaller shapes of the same
series below the current one, or a workload split if one Pod needs the large
shape.

## Disk type that the fallback series can't attach

Compare the bound volume's disk type with
[Machine series support](https://docs.cloud.google.com/compute/docs/disks/persistent-disks.md)
for Persistent Disk and with the "Machine series support for Hyperdisk" and
"Restrictions for machine series support" sections of
[Google Cloud Hyperdisk overview](https://docs.cloud.google.com/compute/docs/disks/hyperdisks.md)
for Hyperdisk. Report what those sections say about each series in their
words, including a restriction. A priority whose series can't attach the
volume never schedules the Pod. Offer both documented fixes: machine series
that support the volume's disk type, or the StorageClass approach in
[Improve scheduling reliability by using StorageClasses](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md)
for new volumes. On Autopilot clusters, also see
[Workload scheduled on older machine series or stuck in Pending state due to storage incompatibility](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md).
A bound zonal volume also pins the zone: widen machine series, not zones.

## Spot-only priorities

Every priority sets `spot: true`. Check Spot availability for the shapes by
following
[View the availability of Spot VMs](https://docs.cloud.google.com/compute/docs/instances/view-vm-availability.md)
and, to choose between zones and machine types for the Spot priorities,
follow
[View the preemption rate and pricing for Spot VMs](https://docs.cloud.google.com/compute/docs/instances/view-spot-preemption-price.md).
Both pages cover Spot VMs only (both features are in Preview; check each
page's "Limitations" section): don't use them to predict on-demand
availability, and repeat the caution in "Obtainability score for Spot VMs"
or "Estimated uptime for Spot VMs" of
[View the availability of Spot VMs](https://docs.cloud.google.com/compute/docs/instances/view-vm-availability.md)
when you quote a score or uptime. Confirm reclaims with
[Confirm node preemption](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/node-notready.md)
whose resolution recommends on-demand VMs for workloads that can't tolerate
interruptions. Propose an on-demand priority below the Spot ones. See also
[Verify Spot VMs configuration](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
for the ComputeClass side.

## Last-resort behavior and recovery

Check `whenUnsatisfiable` against
[Explicitly define the last-resort scaling behavior](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md)
where `ScaleUpAnyway` suits workloads that can run on any machine series and
`DoNotScaleUp` suits workloads that need specific hardware; state the
trade-off instead of presenting either value as the fix. For stateless
workloads, mention `activeMigration.optimizeRulePriority` as described in
[Active migration](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md)
and check
[Disable active migration](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md)
before suggesting it for stateful ones. Before you mention it for a
ComputeClass that a standby capacity buffer uses, check "Standby buffer nodes
fail to resume" in
[Troubleshoot capacity buffers](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/capacity-buffers.md).

## No custom ComputeClass

The workload has no priority rules to change. For resource unavailability,
point the user to the resolutions in
[Node scale up failed: Compute Engine out of resources](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md)
and to the "Use regional clusters" and "Use Compute Engine reservations"
resolutions in
[Check for resource unavailability](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md).
"Node scale up failed: Compute Engine out of resources" also recommends
defining a custom ComputeClass with fallback machine series: if the user
gives a draft, review it as described in Step 5; if the user wants one
written, hand off to `gke-compute-classes`. For a workload on Spot-only node
pools, confirm reclaims with
[Confirm node preemption](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/node-notready.md),
whose resolution recommends on-demand VMs for workloads that can't tolerate
interruptions. For a quota limit, point the user to
[Verify project quotas](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md).
The "Zone pinned by the Pod" and "Disk type that the fallback series can't
attach" patterns above, and the "Accelerator unavailable in every zone" and
"TPU slices" patterns in `references/accelerators-and-reservations.md`,
still apply. If no documented fix is possible, escalate as described in Step
6.
