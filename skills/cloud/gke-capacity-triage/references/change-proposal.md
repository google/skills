# Propose and pre-flight a ComputeClass change

Step 5 uses this file whenever a Step 4 pattern calls for a ComputeClass
change, or when the user gives a draft ComputeClass to review for this
incident.

## Build the priorities list

Use only the linked public documentation sections for ComputeClass field
rules: don't open `gke-compute-classes` or rely on unlinked notes or code in
this response. Build the new `priorities` list from the rules and examples in
the "Choose your fallback compute priorities", "Priority rule scores",
"Top-level node properties for priority rules", and "Define scaling behavior
when no priority rules apply" sections of
[About custom ComputeClasses](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md),
with the field reference in
[ComputeClass specification](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md)
for each field. Respect the restrictions that the "priorities", "location",
"reservations", "specific", and "flexStart" sections of
[ComputeClass](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md)
state, the "Limitations" of
[About GPU, TPU, and H4D consumption with flex-start provisioning mode](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/dws.md)
(no Spot VMs, no reservations), and, for any `flexStart` priority, the
machine-type restriction in Rules in `SKILL.md`. Only state field
restrictions, limits, or minimum GKE versions that directly affect the
proposed change, and cite the exact section of ComputeClass or another public
doc page inline in the same sentence or bullet (including YAML comments,
trade-offs, Pod notes, and provisioning-path notes); omit any restriction or
limit you cannot cite inline to a public doc section. Don't call GPU and TPU
priorities in one class invalid: the example in
[Target AI zones](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md)
mixes them.

## Pre-flight checks for each new priority

Run these read-only checks before you present a priority that adds a machine
series, a shape, a zone, or a node pool. Report a check that you could not
run as unverified, never as passed.

- **Quota headroom**: work out which quotas the new priority draws on (CPU,
  disk, Local SSD, GPU or TPU, and external IP addresses) using the "Regional
  and global quotas", "CPU quota limits", "Disk quotas", "GPU quota", "TPU
  quota", "Preemptible quotas", and "External IP addresses" sections of
  [Allocation quotas](https://docs.cloud.google.com/compute/resource-usage.md),
  and cite the matching section for each quota finding. For the disk type that
  a machine series boots from, use "Machine series support for Hyperdisk" and
  "Design for flexibility on older machine series" in
  [Google Cloud Hyperdisk overview](https://docs.cloud.google.com/compute/docs/disks/hyperdisks.md).
  To read each limit and its usage, follow
  [View the quotas for your project](https://docs.cloud.google.com/docs/quotas/view-manage.md).
- **Subnet IP address headroom**: check that the node and Pod IP address
  ranges have room for the additional nodes using only the read-only
  diagnostic checks in "Diagnose IP address exhaustion" and "Not enough free
  IP address space for Pods" of
  [Troubleshoot IP address management in VPC clusters](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/vpc-clusters.md),
  and cite the section name in the report. If you can't read a range's
  utilization (for example on a Shared VPC cluster without access to the host
  project), say which range is unverified.
- **Allocatable fit**: compare the Pod's CPU and memory requests, plus the
  requests of DaemonSet Pods (which decrease available resources per
  "Limitations" of
  [About GKE cluster autoscaling](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/cluster-autoscaler.md)),
  with the allocatable resources of the new shape, using "Node allocatable
  resources" and "Memory and CPU reservations" of
  [About GKE node sizing](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/plan-node-sizes.md)
  and
  [Verify Pod resource requests](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md),
  and cite those sections. Allocatable is less than the machine type's vCPU
  and memory, so a slightly smaller shape can hold fewer of the workload's
  Pods per node, or none. Report that as a trade-off of the priority.
- **Version-gated and hardware-gated fields**: add a field to the draft only
  if the cluster and the priority's machine series or machine type meet the
  minimum GKE version, cluster mode, and hardware requirements that the
  field's entry states in
  [ComputeClass specification](https://docs.cloud.google.com/kubernetes-engine/docs/reference/crds/computeclass.md)
  (for example, "storage" says that the `bootDiskType` value must be
  supported by the machine series or machine type of the priority rule), and
  cite the exact section of ComputeClass inline for every requirement you
  mention. If the page doesn't state which machine series support a field
  that the class sets (such as `localSSDCount` or `confidentialNodeType`),
  report the fallback series' compatibility for that field as unverified.
