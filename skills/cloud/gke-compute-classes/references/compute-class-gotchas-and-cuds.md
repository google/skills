<!-- disableFinding(LINK_RELATIVE_G3DOC) -->

# ComputeClass: Gotchas, CUDs & constraints

## Table of contents

- [Common traps](#common-traps): Lines 14-39
- [Provisioning nuance](#provisioning-nuance): Lines 40-49
- [CUDs vs. reservations](#cuds-vs-reservations): Lines 50-90
- [System configuration allowlist](#system-configuration-allowlist): Lines 91-100
- [Service mesh / networking nuances](#service-mesh-networking-nuances): Lines 101-114
- [Sandbox, microVM & nested virtualization traps](#sandbox-microvm-nested-virtualization-traps): Lines 115-150

## Common traps

-   **`AnyBestEffort` Reservation:** Consumes On-Demand capacity at the GCE level before evaluating your remaining ComputeClass priorities. Avoid if you want to fall back to Spot or cheaper families; use `AnyThenFail` (GKE 1.36.0-gke.3204000+) or `Specific` affinity.
-   **Reservations are Zonal:** Pin zones via `reservations.specific[].zones`.
    `location.zones` (per-priority or `priorityDefaults.location`) collides with
    `Specific` — omit it; a policy-only `location.locationPolicy: BALANCED` is
    fine.
-   **Disk Generation:**
    -   **Gen 4** (`n4`, `c4`): Requires **Hyperdisk**.
    -   **Gen 2** (`n2`, `c2`): Requires **Persistent Disk**.
    -   *Rule:* For stateful PV workloads, do NOT mix Gen 2 and Gen 4 priorities
        (fallback attach fails -> `ContainerCreating` trap).
    -   *Exception (GKE 1.35.3-gke.1290000+):* back data PVs with the built-in
        `dynamic-rwo` StorageClass (`type: dynamic` +
        `use-allowed-disk-topology: "true"`). The autoscaler reads disk
        requirements and scales up only compatible nodes, so mixing generations
        in `priorities[]` becomes safe. See
        [Asset: dynamic-rwo-storageclass.yaml](../assets/dynamic-rwo-storageclass.yaml).
    -   *Caveat:* `dynamic-rwo` only governs **newly provisioned** PVs. An
        **existing** PV already created as a fixed PD or Hyperdisk does **not**
        retroactively become flexible — migrate its data onto a
        `dynamic-rwo`-backed volume (snapshot/restore or app/DB-level copy;
        PD↔Hyperdisk is not an in-place conversion).
    -   *Reference:*
        [Asset: postgres-primary-compute-class.yaml](../assets/postgres-primary-compute-class.yaml)

## Provisioning nuance

-   **DWS FlexStart:** Queued (~3 min). If `capacityCheckWaitTimeSeconds` is
    unset, GKE falls back once the initial provisioning attempt fails; set it
    (GKE 1.33.1-gke.1788000+) to keep retrying before falling back.
    `maxRunDurationSeconds` doesn't help obtainability.
-   **ComputeClass ≠ Full Node API:** node pool auto-creation doesn't support
    every `gcloud node-pools create` flag. If missing, use a **Manual Pool**
    bound to the ComputeClass.

## CUDs vs. reservations

-   **Committed Use Discounts (CUDs):**
    -   **Automatic Consumption:** GKE cluster autoscaler automatically consumes
        CUDs based on the machine family of the node provisioned. If you have an
        `n4` CUD, provisioning an `n4` VM automatically consumes the discount up
        to exhaustion.
    -   **No Configuration Required:** A ComputeClass does **not** need to be
        specifically configured to consume CUDs. Consumption is implicit.
    -   **Flexible CUDs (FlexCUDs):** Portable across most families (C3, N2,
        N4). The discount follows whichever family the ComputeClass provisions
        for the On-Demand floor.
-   **Reservations (Open `any` vs. `Specific`):**
    -   **Open / Automatically Consumed (`specificReservationRequired: false` —
        binds running Standard VMs in place, NO node recreation):** Omitting
        `reservations:` on a **Standard (non-Autopilot)** ComputeClass leaves
        node pool reservation affinity unset (Compute Engine default `any` /
        `ANY_RESERVATION`; on Autopilot or `spec.autopilot.enabled: true`,
        omitted non-TPU `reservations:` defaults to `NO_RESERVATION` unless
        `AnyBestEffort`/`AnyThenFail` is set). Compute Engine automatically
        binds **both existing running Standard On-Demand GKE nodes in place
        (zero node recreation/drain)** and future scale-ups **only when every
        property matches identically** (always enumerate
        `specificReservationRequired: false` + all properties in responses):
        `machineType`, exact `zone`, `minCpuPlatform`, `GPU type/count`, `local
        SSDs`, `no compact placement policy` (compact placement requires
        `Specific` reservations), and `non-Spot` provisioning (Spot VMs never
        bind). **Caveats under `machineFamily`:** (1) untargeted `machineFamily`
        scale-ups may choose a different shape or regional zone than an open
        zonal reservation; (2) once an open reservation fills, GCE falls back to
        unreserved On-Demand in place instead of stepping down `priorities[]`
        unless `reservations.affinity: AnyThenFail` (GKE `1.36.0-gke.3204000+`)
        or `Specific` is configured.
    -   **Specific (`specificReservationRequired: true` — explicit block + node
        recreation required):** **Never** binds to nodes with default/unset
        (`any`) affinity. Because node pool reservation affinity is immutable on
        existing GCE Instance Templates, moving running nodes onto a Specific
        reservation requires configuring `reservations.affinity: Specific` +
        `specific[]` (or `--reservation-affinity=specific` on manual pools) and
        recreating/migrating the nodes.

## System configuration allowlist

GKE allows only specific `sysctls` and `kubeletConfig` fields.

-   **Check CRD:** `kubectl describe crd computeclasses.cloud.google.com` for
    the authoritative allowlist.
-   **Symptoms:** Unsupported keys show up in `status.conditions`.
-   **Version Gating:** Many fields (e.g. `singleProcessOOMKill`) require 1.33+
    or 1.34+.

## Service mesh / networking nuances

-   Nodes provisioned by ComputeClasses (especially via node pool auto-creation)
    must be compatible with existing network policies or service mesh (e.g.,
    Anthos/Istio) sidecar requirements.
-   Ensure any required taints or labels for mesh injection or network traffic
    routing are included in the `nodePoolConfig`. An intentional **dedication**
    taint is valid here; the only redundant one is
    `cloud.google.com/compute-class` — node pool auto-creation applies and
    auto-tolerates it, so don't re-add it. **Manual pools, by contrast, DO
    require it as label + taint to bind to the ComputeClass.** Note: a
    `nodePoolConfig.taints` key cannot contain the reserved `kubernetes.io`
    substring (GKE Warden rejects it).

## Sandbox, microVM & nested virtualization traps

-   **Nested Virtualization Machine Compatibility:**
    -   *Supported:* Modern Intel x86 (Haswell+) families (`n4`, `c4`, `c3`,
        `n2`, `c2`), memory-optimized `m4`/`m4n`, and AMD `n4d`.
    -   *Bare-metal (`-metal`) nuance:* x86 bare-metal instances run KVM
        natively for Agent Substrate without requiring
        `enableNestedVirtualization: true` (however, GKE MicroVM Sandbox CRD CEL
        still requires `enableNestedVirtualization: true` whenever
        `sandbox.type: microvm` is set, so `-metal` cannot be used with
        `sandbox.type: microvm`).
    -   *Excluded:* `e2`, Arm (`c4a`, `t2a`), and older memory-optimized
        (`m1`–`m3`) families do not support nested virtualization.
-   **Sandbox Node Selectors: Warden Warning vs. VAP Requirement:**
    -   *Standard Workloads (Deployments/Pods):* Omit `sandbox.gke.io/runtime`
        from `nodeSelector`. `runtimeClassName: gvisor|microvm` routes
        scheduling automatically. Manually specifying `sandbox.gke.io/runtime`
        in `nodeSelector` produces a GKE Warden warning: *"Key
        'sandbox.gke.io/runtime' is not recommended with node selector; Consider
        using Custom Compute Classes mechanisms"*.
    -   *GKE Agent Sandbox (`SandboxTemplate`):* GKE's built-in
        `sandbox-core-policy` ValidatingAdmissionPolicy explicitly **requires**
        `nodeSelector['sandbox.gke.io/runtime']: gvisor|microvm` along with the
        matching `NoSchedule` toleration.
-   **MicroVM Fixed Overhead (`podFixed`):**
    -   GKE automatically injects fixed infrastructure overhead into microVM
        pods to cover Cloud Hypervisor VMM and virtiofsd memory usage (`250m`
        CPU, `130Mi` memory). Factor this overhead into worker resource requests
        and node capacity planning.
-   **Agent Sandbox Admission Governance (`sandbox-core-policy` & `sandbox-hardening-policy`):**
    -   Workloads managed via `SandboxTemplate` must satisfy:
        `automountServiceAccountToken: false`, `securityContext.runAsNonRoot:
        true`, `securityContext.capabilities.drop: ["ALL"]`,
        `allowPrivilegeEscalation: false`, no host namespaces (`hostNetwork`,
        `hostPID`, `hostIPC`), no hostPath/projected service account tokens, and
        container memory requests >= 1 GiB per 1 vCPU.
