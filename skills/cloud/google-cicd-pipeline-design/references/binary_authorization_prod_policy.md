# Binary Authorization for Production Deployments

This guide defines how to proactively recommend, configure, and optionally
harden
[Binary Authorization](https://docs.cloud.google.com/binary-authorization/docs/overview.md)
for production Cloud Run and GKE deployments designed in Stage 1 and
implemented in Stage 2.

--------------------------------------------------------------------------------

## Table of Contents

-   [When to Recommend Binary Authorization](#when-to-recommend-binary-authorization)
    (Lines 26-54)
-   [Recommended Production Policy YAML](#recommended-production-policy-yaml)
    (Lines 58-124)
-   [Applying the Policy and Runtime Enforcement](#applying-the-policy-and-runtime-enforcement)
    (Lines 128-309)
-   [Optional Organization-Level Hardening](#optional-organization-level-hardening)
    (Lines 313-334)
-   [Disabling or Resetting Enforcement](#disabling-or-resetting-enforcement)
    (Lines 338-366)
-   [Official Documentation References](#official-documentation-references)
    (Lines 370-380)

## When to Recommend Binary Authorization

Whenever a pipeline deploys to a **production** Cloud Run service or GKE cluster
(including multi-environment Cloud Deploy pipelines promoting to `prod`),
proactively recommend enabling Binary Authorization during Stage 1:

*   **Why**: Binary Authorization verifies cryptographic build attestations at
    deploy time so only trusted container images built by your CI pipeline
    (using Cloud Build SLSA provenance via `requestedVerifyOption: VERIFIED` and
    top-level `images:` in `cloudbuild.yaml`) can run in production.
*   **Separate Build and Prod Deploy Stages (Immutable Digests)**: Cloud Build
    creates `built-by-cloud-build` attestations only after a build finishes, and
    Binary Authorization verifies attestations strictly against immutable
    SHA-256 image digests (`@sha256:<HEX>`), rejecting mutable tags like
    `:$SHORT_SHA` or `:latest`. Do not run a Binary-Authorization-enforced
    production deployment inside the same `cloudbuild.yaml` that builds the
    image—trigger the production deployment from a separate CD build/trigger or
    Cloud Deploy promotion stage referencing the image by `@sha256:<HEX>`
    after the image-building build completes.
*   **Environment Scope**: Recommend enabling enforcement for `prod` while
    keeping `dev` and ephemeral test environments unblocked for fast iteration.
*   **User Confirmation**: Ask the user to confirm whether to include Binary
    Authorization in the Stage 1 YAML plan, and whether to start in active
    blocking mode (`ENFORCED_BLOCK_AND_AUDIT_LOG`) for new production services
    or audit-only mode (`DRYRUN_AUDIT_LOG_ONLY`) first when onboarding existing
    production workloads.
*   **Respecting User Choice**: If the user declines, omit Binary Authorization
    from the final plan and briefly note the supply-chain risk of deploying
    unverified images to production.

--------------------------------------------------------------------------------

## Recommended Production Policy YAML

Cloud Build automatically creates the `built-by-cloud-build` attestor in your
build project once a build outputs container images. When a Cloud Build job
specifies a regional location, `options.requestedVerifyOption: VERIFIED` is
required for Cloud Build to generate the attestation.

### Option A: Dedicated Production Project (Cloud Run or GKE)

Use `defaultAdmissionRule` when the project hosts production workloads:

```yaml
name: projects/<PROD_PROJECT_ID>/policy
globalPolicyEvaluationMode: ENABLE
defaultAdmissionRule:
  evaluationMode: REQUIRE_ATTESTATION
  enforcementMode: ENFORCED_BLOCK_AND_AUDIT_LOG
  requireAttestationsBy:
    - projects/<BUILD_PROJECT_ID>/attestors/built-by-cloud-build
```

*   Replace `<BUILD_PROJECT_ID>` with `<PROD_PROJECT_ID>` if Cloud Build runs in
    the same project.
*   Keep `globalPolicyEvaluationMode: ENABLE` so Google-managed system images
    required by GKE remain exempt.
*   For existing production workloads, start with
    `enforcementMode: DRYRUN_AUDIT_LOG_ONLY`, review Cloud Audit Logs for
    violations, and then switch to `ENFORCED_BLOCK_AND_AUDIT_LOG`.
*   For multi-stage promotion gates (such as QA sign-off or security review),
    add a custom attestor (for example,
    `projects/<BUILD_PROJECT_ID>/attestors/prod-attestor`) to
    `requireAttestationsBy`.

### Option B: Shared Project with Dev and Prod Workloads

Because Binary Authorization enforcement is opt-in per GKE cluster
(`--binauthz-evaluation-mode=PROJECT_SINGLETON_POLICY_ENFORCE` vs. default
`DISABLED`) and per Cloud Run service (`--binary-authorization=default`), keep
`defaultAdmissionRule` set to `REQUIRE_ATTESTATION` so Cloud Run services and
newly enabled GKE clusters fail closed (Cloud Run ignores
`clusterAdmissionRules`). If a `dev` GKE cluster in the same project has
enforcement enabled, exempt only that cluster in `clusterAdmissionRules` keyed
by `<LOCATION>.<CLUSTER_NAME>`:

```yaml
name: projects/<PROJECT_ID>/policy
globalPolicyEvaluationMode: ENABLE
defaultAdmissionRule:
  evaluationMode: REQUIRE_ATTESTATION
  enforcementMode: ENFORCED_BLOCK_AND_AUDIT_LOG
  requireAttestationsBy:
    - projects/<BUILD_PROJECT_ID>/attestors/built-by-cloud-build
clusterAdmissionRules:
  <REGION_OR_ZONE>.<DEV_CLUSTER_NAME>:
    evaluationMode: ALWAYS_ALLOW
    enforcementMode: ENFORCED_BLOCK_AND_AUDIT_LOG
```

### Optional: GKE Continuous Validation Platform Policy (Preview)

For GKE clusters that need declarative Continuous Validation checks—such as
trusted registry directories, SLSA builder verification, and vulnerability
severity thresholds—you can also configure a GKE platform policy (**Preview**)
via `gcloud beta container binauthz policy create`. GKE Continuous Validation
platform policies monitor and log Pod violations alongside (rather than
replacing) deploy-time admission enforcement. See
[Manage Continuous Validation platform policies](https://docs.cloud.google.com/binary-authorization/docs/manage-platform-policies.md).

--------------------------------------------------------------------------------

## Applying the Policy and Runtime Enforcement

### Prerequisites (APIs, Initial Build, and Cross-Project IAM)

1.  Enable the required APIs (with user confirmation) in `<PROD_PROJECT_ID>`—and
    also in `<BUILD_PROJECT_ID>` for cross-project builds (Cloud Build silently
    skips creating `built-by-cloud-build` if the API is disabled in the build
    project):

    ```bash
    gcloud services enable \
      binaryauthorization.googleapis.com \
      containeranalysis.googleapis.com \
      --project=<PROD_PROJECT_ID>

    # Cross-project builds only:
    gcloud services enable \
      binaryauthorization.googleapis.com \
      containeranalysis.googleapis.com \
      --project=<BUILD_PROJECT_ID>
    ```

2.  **Bootstrap the `built-by-cloud-build` attestor**: Run an initial verified
    Cloud Build image build in `<BUILD_PROJECT_ID>` (with top-level `images:`
    and `options.requestedVerifyOption: VERIFIED`) before binding attestor IAM,
    importing the policy, or applying Terraform
    `google_binary_authorization_policy`. Cloud Build auto-creates
    `projects/<BUILD_PROJECT_ID>/attestors/built-by-cloud-build` only after a
    verified image build finishes, and policy import fails with `NOT_FOUND` if
    the attestor does not yet exist.

3.  **Cross-project builds only**: Obtain explicit user confirmation before
    modifying IAM, ensure the production project's Binary Authorization service
    agent exists, grant it `roles/binaryauthorization.attestorsVerifier` on the
    attestor, and scope Artifact Analysis read access to the single
    `built-by-cloud-build` note
    (`roles/containeranalysis.notes.occurrences.viewer`) rather than granting
    project-wide `roles/containeranalysis.occurrences.viewer` (which exposes
    vulnerability scans, SBOMs, and other attestors in `<BUILD_PROJECT_ID>`):

    ```bash
    # Create the service agent first if it does not exist yet:
    gcloud beta services identity create \
      --service=binaryauthorization.googleapis.com \
      --project=<PROD_PROJECT_ID>

    PROD_PROJECT_NUMBER=$(gcloud projects describe "<PROD_PROJECT_ID>" --format="value(projectNumber)")
    BINAUTHZ_SA="service-${PROD_PROJECT_NUMBER}@gcp-sa-binaryauthorization.iam.gserviceaccount.com"

    gcloud container binauthz attestors add-iam-policy-binding \
      "projects/<BUILD_PROJECT_ID>/attestors/built-by-cloud-build" \
      --project=<BUILD_PROJECT_ID> \
      --member="serviceAccount:${BINAUTHZ_SA}" \
      --role="roles/binaryauthorization.attestorsVerifier"

    # Preferred least-privilege note-level binding: read policy v3 in memory
    # (preserving conditional bindings, version, and etag), merge BINAUTHZ_SA,
    # wrap under {"policy": ...}, and POST to :setIamPolicy without writing
    # temp files or passing the bearer token on a command line:
    gcloud auth print-access-token | python3 -c '
    import json, sys, urllib.request
    project_id, member = sys.argv[1], sys.argv[2]
    token = sys.stdin.read().strip()
    base = (
        f"https://containeranalysis.googleapis.com/v1/"
        f"projects/{project_id}/notes/built-by-cloud-build"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "x-goog-user-project": project_id,
    }
    get_req = urllib.request.Request(
        f"{base}:getIamPolicy",
        data=json.dumps({"options": {"requestedPolicyVersion": 3}}).encode(),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(get_req) as resp:
        policy = json.load(resp)
    role = "roles/containeranalysis.notes.occurrences.viewer"
    bindings = policy.setdefault("bindings", [])
    for b in bindings:
        if b.get("role") == role and not b.get("condition"):
            if member not in b.setdefault("members", []):
                b["members"].append(member)
            break
    else:
        bindings.append({"role": role, "members": [member]})
    if any(b.get("condition") for b in bindings):
        policy["version"] = 3
    set_req = urllib.request.Request(
        f"{base}:setIamPolicy",
        data=json.dumps({"policy": policy}).encode(),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(set_req) as resp:
        resp.read()
    ' "<BUILD_PROJECT_ID>" "serviceAccount:${BINAUTHZ_SA}"
    ```

    Avoid project-wide `roles/containeranalysis.occurrences.viewer` bindings;
    if an organization explicitly approves a project-level `gcloud projects
    add-iam-policy-binding` fallback after reviewing the broader read scope,
    always pass `--condition=None` so non-interactive runs do not prompt when
    conditional bindings exist.

### Direct Implementation (`gcloud`)

1.  Back up the existing project policy before making changes:

    ```bash
    gcloud container binauthz policy export \
      --project=<PROD_PROJECT_ID> > policy-backup.yaml
    ```

2.  Import the production policy:

    ```bash
    gcloud container binauthz policy import policy.yaml \
      --project=<PROD_PROJECT_ID>
    ```

3.  Enable runtime enforcement on the production target. Under
    `REQUIRE_ATTESTATION`, **both Cloud Run and GKE deployments must reference
    immutable `@sha256:<HEX>` image digests** (mutable tags such as
    `:$SHORT_SHA` or `:latest` fail Binary Authorization evaluation). Propagate
    the exact `sha256:<HEX>` digest emitted by the build stage (for example,
    from Cloud Build's `results.images[].digest` output or a Cloud Deploy
    release—avoid resolving a mutable tag at deploy time unless immutable tags
    are enforced on the Artifact Registry repository) and validate the digest
    format before deploying:

    *   **Cloud Run** (validate build-emitted digest and deploy `prod`):

        ```bash
        # IMAGE_DIGEST must come from the build stage (already prefixed with
        # sha256:, e.g. from Cloud Build results.images[].digest):
        [[ "${IMAGE_DIGEST}" =~ ^sha256:[0-9a-f]{64}$ ]] || exit 1

        gcloud run deploy <SERVICE_NAME> \
          --image="<IMAGE_URI>@${IMAGE_DIGEST}" \
          --region=<REGION> \
          --project=<PROD_PROJECT_ID> \
          --binary-authorization=default
        ```

    *   **GKE** (enable on regional cluster; use `--zone=<ZONE>` for zonal
        clusters, and pin pod container images in Kubernetes manifests or Cloud
        Deploy releases to `<IMAGE_URI>@${IMAGE_DIGEST}`, i.e.
        `<IMAGE_URI>@sha256:<HEX>`):

        ```bash
        gcloud container clusters update <PROD_CLUSTER_NAME> \
          --region=<REGION> \
          --project=<PROD_PROJECT_ID> \
          --binauthz-evaluation-mode=PROJECT_SINGLETON_POLICY_ENFORCE
        ```

### Terraform Equivalents (`google-cicd-terraform`)

When the user selects Terraform in Stage 2, ensure an initial verified Cloud
Build image build has created `built-by-cloud-build` in `<BUILD_PROJECT_ID>`
before applying `google_binary_authorization_policy`, and model the policy and
runtime enforcement using these Google provider resources:

*   **Policy**: `google_binary_authorization_policy` with
    `global_policy_evaluation_mode = "ENABLE"` and `default_admission_rule`
    (`evaluation_mode = "REQUIRE_ATTESTATION"`,
    `enforcement_mode = "ENFORCED_BLOCK_AND_AUDIT_LOG"`,
    `require_attestations_by = ["projects/${var.build_project_id}/attestors/built-by-cloud-build"]`).
*   **Cross-project Note IAM**: Use
    `google_container_analysis_note_iam_member` for `"built-by-cloud-build"`
    with `role = "roles/containeranalysis.notes.occurrences.viewer"` to grant
    least-privilege note access without clobbering existing bindings.
*   **Cloud Run**: Add `binary_authorization { use_default = true }` to the
    production `google_cloud_run_v2_service` resource (referencing the container
    image by immutable `@sha256:<HEX>`).
*   **GKE**: Add a `binary_authorization` block with
    `evaluation_mode = "PROJECT_SINGLETON_POLICY_ENFORCE"` to the production
    `google_container_cluster` resource.

--------------------------------------------------------------------------------

## Optional Organization-Level Hardening

To prevent application deployers or pipelines from bypassing Binary
Authorization in production, suggest these optional platform-admin guardrails:

*   **IAM Separation of Duties**: Grant `roles/binaryauthorization.policyEditor`
    only to security or platform administrators—never to routine application
    deployment service accounts.
*   **Cloud Run Organization Policy**: Require the `default` Binary
    Authorization policy on all Cloud Run services in the production project,
    folder, or organization (requires `roles/orgpolicy.policyAdmin`):

    ```bash
    gcloud resource-manager org-policies allow \
      run.allowedBinaryAuthorizationPolicies default \
      --project=<PROD_PROJECT_ID>
    ```

*   **GKE & Policy Custom Constraints**: Use custom Organization Policy
    constraints to require Binary Authorization on GKE clusters and prevent
    weakening production policies. See
    [Custom organization policy constraints](https://docs.cloud.google.com/binary-authorization/docs/binary-authorization-custom-constraints.md).

--------------------------------------------------------------------------------

## Disabling or Resetting Enforcement

Always obtain explicit user confirmation before weakening or disabling Binary
Authorization in production:

*   **Cloud Run**:

    ```bash
    gcloud run services update <SERVICE_NAME> \
      --region=<REGION> \
      --project=<PROD_PROJECT_ID> \
      --clear-binary-authorization
    ```

*   **GKE**:

    ```bash
    gcloud container clusters update <PROD_CLUSTER_NAME> \
      --region=<REGION> \
      --project=<PROD_PROJECT_ID> \
      --binauthz-evaluation-mode=DISABLED
    ```

*   **Policy Rollback**: Re-import `policy-backup.yaml`:

    ```bash
    gcloud container binauthz policy import policy-backup.yaml \
      --project=<PROD_PROJECT_ID>
    ```

--------------------------------------------------------------------------------

## Official Documentation References

*   [Deploy only images built by Cloud Build](https://docs.cloud.google.com/binary-authorization/docs/deploy-cloud-build.md)
*   [Policy YAML reference](https://docs.cloud.google.com/binary-authorization/docs/policy-yaml-reference.md)
*   [Configure a Binary Authorization policy with Cloud Run](https://docs.cloud.google.com/binary-authorization/docs/run/configure-policy-cloud-run.md)
*   [Require Binary Authorization for Cloud Run](https://docs.cloud.google.com/binary-authorization/docs/run/requiring-binauthz-cloud-run.md)
*   [Enable enforcement on an existing GKE cluster](https://docs.cloud.google.com/binary-authorization/docs/enable-cluster.md)
*   [Enable dry-run mode](https://docs.cloud.google.com/binary-authorization/docs/enabling-dry-run.md)
*   [Custom organization policy constraints](https://docs.cloud.google.com/binary-authorization/docs/binary-authorization-custom-constraints.md)
*   [Manage Continuous Validation platform policies (Preview)](https://docs.cloud.google.com/binary-authorization/docs/manage-platform-policies.md)
*   [Disable Binary Authorization (GKE)](https://docs.cloud.google.com/binary-authorization/docs/disabling.md)
