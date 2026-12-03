# Accelerator, TPU, and reservation patterns

Use these patterns when the workload requests a GPU or TPU, or when a
reservation is in the evidence (a `reservations` field on a priority, or the
user names one). If quota limits, fallback delays, Pod zone pins, storage
incompatibility, Spot-only priorities, or no custom ComputeClass also apply,
also read `references/fallback-patterns.md`.

## Contents

- [Accelerator unavailable in every zone](#accelerator-unavailable-in-every-zone): Lines 15-32
- [TPU slices](#tpu-slices): Lines 34-50
- [Reservation not used](#reservation-not-used): Lines 52-99

## Accelerator unavailable in every zone

The Pod requests a GPU or TPU and each zone of the region reports the error
for this workload, so more zones won't help. Name the options that the docs
list, without ranking them:

- A reservation, per
  [Use capacity reservations for in-demand hardware](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md.txt).
- The actions for the reported `reason` in
  [Resolve errors by error reasons](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md.txt).
- Flex-start, within the restriction in Rules in `SKILL.md`.
- A different accelerator type or location, as described in
  [Node scale up failed: Compute Engine out of resources](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/autopilot-clusters.md.txt),
  which is an application decision for the user.

Check GPU settings with
[Verify GPU configuration](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
as well.

## TPU slices

For a TPU request, also point the user to the options in
[Insufficient TPU resources to satisfy the TPU request](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/tpus.md.txt)
and
[Resolve errors when you create TPU slices](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-resource-availability.md.txt).
Before you offer flex-start for a TPU, open "Requirements" of
[About GPU, TPU, and H4D consumption with flex-start provisioning mode](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/dws.md.txt)
and quote the zones that it lists for that TPU version. If the user's zones
aren't listed, say that flex-start isn't available there; don't name zones
that you didn't read on that page. A multi-host slice is one atomic unit per
[Multi-host TPU slice node pools](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/tpus.md.txt),
so a machine-series fallback doesn't place it. To add zones for the same TPU
type and topology, follow the `location` fields in
[TPU configuration](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md.txt)
and the example in
[Target AI zones](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md.txt).

## Reservation not used

To find the reservation, its machine type and zone, and how many instances
can still consume it, follow the "View reservations" and "Determine the
number of consumable instances" sections of
[View reservations or future reservation requests](https://docs.cloud.google.com/compute/docs/instances/reservations-view.md.txt)
for `{project_id}`. Per "Limitations" on that page, a shared reservation can
be viewed only in the project where it was created. If no matching
reservation is listed in `{project_id}`, don't conclude that none exists:
ask the user whether a reservation is shared from another project, and if
so, ask the user to check it in the owner project. If a priority already
consumes the reservation, point the user, on GKE 1.37 and later, to the
reservation reasons in
[Interpret failure reasons](https://docs.cloud.google.com/kubernetes-engine/docs/troubleshooting/custom-computeclass.md.txt)
and, on Autopilot clusters, to "Troubleshooting consuming reservations in
Autopilot" of
[Consuming reserved zonal resources](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/consuming-reservations.md.txt).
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
[Consume Compute Engine reservations](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md.txt)
and
[Use capacity reservations for in-demand hardware](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md.txt)
to add a reservation priority; per
[Auto-create node pools to consume reservations](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md.txt),
non-TPU reservations can be used only when either the `machineType` or
`machineFamily` is defined. Whether or not a priority already consumes it,
for a reservation that is shared from another project, check that the
priority sets the `project` field described in
[Auto-create node pools to consume reservations](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-custom-compute-classes.md.txt)
and the IAM steps in
[Consuming a specific shared reservation](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/consuming-reservations.md.txt)
apply (on Autopilot clusters, use "Consume a specific shared reservation in
Autopilot" for the IAM steps). For a reservation created recently, cite
[Don't consume new reservations for at least one hour](https://docs.cloud.google.com/kubernetes-engine/docs/best-practices/computeclasses.md.txt)
first.
