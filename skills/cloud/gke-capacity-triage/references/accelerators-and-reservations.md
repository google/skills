# Accelerator, TPU, and reservation patterns

Step 4 patterns for a workload that requests a GPU or TPU, or for an incident
with a reservation in the evidence. Step 4 always uses
`references/fallback-patterns.md` as well.

## Table of Contents

- [Accelerator unavailable in every zone](#accelerator-unavailable-in-every-zone): Lines 13-31
- [TPU slices](#tpu-slices): Lines 33-50
- [Reservation not used](#reservation-not-used): Lines 52-99

## Accelerator unavailable in every zone

The Pod requests a GPU or TPU and each zone of the region in the evidence
reports the error for this workload (and no error lists alternative zones),
so state directly that adding more zones won't help. Name the options that
the docs list, without ranking them:

- A reservation, per
  [Use capacity reservations for in-demand hardware](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md).
- The actions for the reported `reason` in
  [Resolve errors by error reasons](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md).
- Flex-start, within the restriction in Rules in `SKILL.md`.
- A different accelerator type or location, as described in
  [Node scale up failed: Compute Engine out of resources](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md),
  which is an application decision for the user.

Check GPU settings with
[Verify GPU configuration](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
as well.

## TPU slices

For a TPU request, cite "How GKE handles capacity issues" of
[Troubleshoot TPUs in GKE](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md)
(which lists the TPU consumption options: reservations, flex-start, Spot VMs,
and on-demand) and
[Resolve errors when you create TPU slices](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md)
in the report. Before you offer flex-start for a TPU, open "Requirements" of
[About GPU, TPU, and H4D consumption with flex-start provisioning mode](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/dws.md)
and quote the zones that it lists for that TPU version. If the user's zones
aren't listed, say that flex-start isn't available there; don't name zones
that you didn't read on that page. A multi-host slice is one atomic unit per
[Multi-host TPU slice node pools](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/tpus.md),
so a machine-series fallback doesn't place it. To add zones for the same TPU
type and topology, follow the `location` fields in
[TPU configuration](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md)
and the example in
[Target AI zones](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md).

## Reservation not used

To find the reservation, its machine type and zone, and how many instances
can still consume it, follow the "View reservations" and "Determine the
number of consumable instances" sections of
[View reservations or future reservation requests](https://docs.cloud.google.com/compute/docs/instances/reservations-view.md)
for `{project_id}`. Per "Limitations" on that page, a shared reservation can
be viewed only in the project where it was created. If no matching
reservation is listed in `{project_id}`, don't conclude that none exists:
ask the user whether a reservation is shared from another project, and if
so, ask the user to check it in the owner project. If a priority already
consumes the reservation, point the user, on GKE 1.37 and later, to the
reservation reasons in
[Interpret failure reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md)
and, on Autopilot clusters, to "Troubleshooting consuming reservations in
Autopilot" of
[Consuming reserved zonal resources](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/consuming-reservations.md).
On Standard clusters earlier than 1.37, use the result of "Determine the
number of consumable instances" instead of the metric: if no instances can
still consume the reservation, say so and point the user to the corrective
action that "Interpret failure reasons" gives for
`RESERVATION_CAPACITY_EXCEEDED`. On a Standard cluster, for a specific TPU
reservation whose consumable instances are fewer than the slice needs, or
when unhealthy TPU node pools with node auto-repair disabled hold the
reserved capacity, name
`gke-ai-troubleshooting-tpu-reservation-stockout`, which finds the VMs and
node pools that hold the slots, and stop as described in Step 0; don't point
the user to the `RESERVATION_CAPACITY_EXCEEDED` action for that case (on
Autopilot clusters, point the user to the consumption options in the "TPU
slices" pattern instead). When a reservation for a matching shape has unused
capacity but no priority consumes it, or the priority uses an affinity that
lets Compute Engine fall back to on-demand, follow
[Consume Compute Engine reservations](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md)
and
[Use capacity reservations for in-demand hardware](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md)
to add a reservation priority; per
[Auto-create node pools to consume reservations](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md),
non-TPU reservations can be used only when either the `machineType` or
`machineFamily` is defined. Whether or not a priority already consumes it,
for a reservation that is shared from another project, check that the
priority sets the `project` field described in
[Auto-create node pools to consume reservations](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md)
and the IAM steps in
[Consuming a specific shared reservation](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/consuming-reservations.md)
apply (on Autopilot clusters, use "Consume a specific shared reservation in
Autopilot" for the IAM steps). For a reservation created recently, cite
[Don't consume new reservations for at least one hour](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md)
first.
