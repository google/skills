# Authentication, IAM, service agents, and GCP integrations

-   [Distinguish 401 vs 403 and unauthenticated requests](#distinguish-401-vs-403-and-unauthenticated-requests): Lines 13-33
-   [Docker and Helm credential helpers](#docker-and-helm-credential-helpers): Lines 35-86
-   [Least-privilege IAM roles](#least-privilege-iam-roles): Lines 88-103
-   [Artifact Registry Service Agent issues](#artifact-registry-service-agent-issues): Lines 105-136
-   [GKE, Cloud Run, Cloud Build, and Compute Engine integrations](#gke-cloud-run-cloud-build-and-compute-engine-integrations): Lines 138-188
-   [CMEK encryption errors](#cmek-encryption-errors): Lines 190-204

All mutations require explicit user approval first. Prefix every `gcloud`
command as described in [attribution.md](attribution.md).

## Distinguish 401 vs 403 and unauthenticated requests

Read the exact error message before changing IAM bindings:

| Error signature | Meaning | First check |
| :--- | :--- | :--- |
| `401 Unauthorized` | Credentials were sent, but the token is expired (60-minute limit), malformed, or invalid | Check credential helper output, token expiry, or Helm token precedence |
| `403` with `denied: Unauthenticated request. Unauthenticated requests do not have permission "..." on resource "..." (or it may not exist)` | **No credentials reached Artifact Registry**; AR evaluated the caller as anonymous | Fix client credential helper, `~/.docker/config.json`, or `sudo` config — **do not** grant `allUsers` or change IAM first |
| `403` with `denied: Permission "..." denied on resource "..." (or it may not exist)` | Caller authenticated, but lacks IAM permission or was blocked by VPC-SC | Verify principal identity (`gcloud auth list`), repo/project IAM policy, cross-project bindings, and VPC-SC logs |

To isolate client credential helper issues from IAM permissions, run a read-only
manifest check with a fresh access token (never print or log the token itself):

```bash
curl -s -o /dev/null -w "%{http_code}\n" \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://{location}-docker.pkg.dev/v2/{project_id}/{repository}/{image}/manifests/{tag}"
```

If that returns `200` while `docker pull` fails, the IAM permissions are valid
and the problem is in the local Docker or Helm credential configuration.

## Docker and Helm credential helpers

Common causes of Docker and Helm authentication failures
([Authenticate Docker](https://docs.cloud.google.com/artifact-registry/docs/docker/authentication.md)):

1.  **`credHelpers` overrides `auths` in `~/.docker/config.json`:** Docker
    checks `credHelpers` for the registry hostname before `auths`. If stale
    entries exist in `credHelpers`, `docker login` credentials in `auths` are
    ignored.
2.  **`sudo docker` reads `/root/.docker/config.json`:** On Linux, running
    `sudo docker ...` looks in `/root/.docker/config.json` instead of
    `$HOME/.docker/config.json`. Either add the user to the `docker` group
    (with user approval) or configure root's helper explicitly.
3.  **`gcloud` not on `PATH` or wrong hostname configured:** Docker requires
    `docker-credential-gcloud` (and `gcloud`) on the system `PATH`, and
    `credHelpers` must list the exact regional or multi-regional hostname
    (for example `us-central1-docker.pkg.dev`).
4.  **Slow or high-volume CI/CD environments:** The `gcloud` helper can be
    slower than the standalone `docker-credential-gcr` helper, which uses
    Application Default Credentials directly.
5.  **Helm token precedence (`401` after 60 minutes):** If a user ran
    `helm registry login` with an OAuth token earlier, Helm uses that expiring
    token ahead of `$HOME/.docker/config.json`. Clear it with
    `helm registry logout https://{location}-docker.pkg.dev` (after approval) so
    Helm falls back to the credential helper
    ([Authenticate Helm](https://docs.cloud.google.com/artifact-registry/docs/helm/authentication.md)).

Verify the local Docker config and test helper lookup without printing the
token value:

```bash
# Inspect credential helpers and auth hostnames without printing secrets in auths
python3 -c "import json,pathlib; d=json.loads(pathlib.Path('~/.docker/config.json').expanduser().read_text()); print(json.dumps({'credsStore': d.get('credsStore'), 'credHelpers': d.get('credHelpers') or {}, 'auths_hosts': sorted((d.get('auths') or {}).keys())}, indent=2))"

# Verify docker-credential-gcloud returns a Secret field without echoing the token
echo "https://{location}-docker.pkg.dev" | docker-credential-gcloud get | python3 -c "import json,sys; d=json.load(sys.stdin); print('keys:', sorted(d.keys()), 'has_secret:', bool(d.get('Secret')))"
```

After user approval, configure the Docker credential helper for the exact
hostname:

```bash
gcloud auth configure-docker {location}-docker.pkg.dev
```

For service account impersonation with short-lived access tokens (60-minute
lifetime, requiring `roles/iam.serviceAccountTokenCreator`), use:

```bash
gcloud auth print-access-token --impersonate-service-account={service_account_email} \
  | docker login -u oauth2accesstoken --password-stdin https://{location}-docker.pkg.dev
```

## Least-privilege IAM roles

Always propose the narrowest predefined role on the repository (or project if
uniform across all repositories)
([Access control](https://docs.cloud.google.com/artifact-registry/docs/access-control.md)):

| Role | Scope | Use when |
| :--- | :--- | :--- |
| `roles/artifactregistry.reader` | Read/download artifacts and metadata | GKE, Cloud Run, Compute Engine VMs, and virtual repo service agents pulling artifacts |
| `roles/artifactregistry.writer` | Read and push/upload artifacts | CI/CD pipelines (Cloud Build, GitHub Actions, GitLab) pushing images/packages |
| `roles/artifactregistry.repoAdmin` | Read, write, and delete artifacts (`writer` + delete) | Automation or admins that need to delete artifacts/tags (prefer `roles/artifactregistry.writer` unless deletion is needed) |
| `roles/artifactregistry.admin` | Create/manage repositories, cleanup policies, VPC-SC | Infrastructure admins managing repositories |
| `roles/artifactregistry.createOnPushWriter` | Read, write, and create `gcr.io` repos on push | Legacy `gcr.io` repositories hosted on Artifact Registry |

Never grant `allUsers`, `allAuthenticatedUsers`, `roles/editor`, or
`roles/owner` to resolve a `401` or `403`.

## Artifact Registry Service Agent issues

Artifact Registry uses a Google-managed service agent
(`service-{project_number}@gcp-sa-artifactregistry.iam.gserviceaccount.com`)
with `roles/artifactregistry.serviceAgent`
([Artifact Registry Service Agent](https://docs.cloud.google.com/artifact-registry/docs/ar-service-account.md)):

-   **Just-in-time creation:** Enabling `artifactregistry.googleapis.com` alone
    does **not** create the service agent. It is provisioned automatically when
    the first repository in the project is created.
-   **Manual creation does not grant default roles:** Running `gcloud beta
    services identity create --service=artifactregistry.googleapis.com
    --project={project_id}` creates the identity without granting
    `roles/artifactregistry.serviceAgent`. If authoritative Terraform
    (`google_project_iam_policy`) or a provisioning race removed the binding,
    operations like CMEK, cleanup deletions, Pub/Sub notifications, or
    virtual/remote upstream access fail.
-   **Console visibility:** Service agents appear under **IAM & Admin > IAM**
    only when **Include Google-provided role grants** is checked.

Fix (after approval):

```bash
# 1. Create the service identity if no repository exists yet
gcloud beta services identity create \
  --service=artifactregistry.googleapis.com --project={project_id}

# 2. Restore the default Service Agent role
gcloud projects add-iam-policy-binding {project_id} \
  --member="serviceAccount:service-{project_number}@gcp-sa-artifactregistry.iam.gserviceaccount.com" \
  --role="roles/artifactregistry.serviceAgent"
```

## GKE, Cloud Run, Cloud Build, and Compute Engine integrations

Default same-project permissions work unless using cross-project repositories,
custom service accounts, or an org policy disabling default service account
grants (`constraints/iam.automaticIamGrantsForDefaultServiceAccounts`)
([Access control](https://docs.cloud.google.com/artifact-registry/docs/access-control.md#integration)):

-   **GKE (`ImagePullBackOff` / `ErrImagePull`):**
    -   **Kubelet uses the node service account, NOT Workload Identity:** Pod
        Kubernetes Service Accounts configured with Workload Identity Federation
        for GKE do **not** pull container images. Kubelet uses the node pool's
        Compute Engine service account (default:
        `{project_number}-compute@developer.gserviceaccount.com`) and requires
        both `roles/artifactregistry.reader` on the repository/host project and
        read-only storage OAuth access scope on the node pool (access scopes
        cannot be changed on existing nodes; create a new node pool if missing).
    -   **Expected `401` probe from `containerd`:** On `cos_containerd` nodes,
        `containerd` sends an initial unauthenticated request that logs a `401`
        (`permission denied by IAM` with empty user) before immediately retrying
        with node credentials and succeeding. Do not treat an isolated probe
        followed by `200` as an outage.
    -   **Debugging on nodes (`crictl`, not `docker`):** On `cos_containerd`
        (GKE 1.19+), debug node-level image pulls with `crictl` (for example,
        testing credentials/pulls via `crictl pull`) rather than `docker`
        ([Deploy to GKE](https://docs.cloud.google.com/artifact-registry/docs/integrate-gke.md)).
-   **Cloud Run:**
    -   Same-project deploys use the Cloud Run Service Agent or runtime
        configuration; **cross-project pulls** require granting
        `roles/artifactregistry.reader` on the Artifact Registry repository (or
        host project) to the **deploying project's** Cloud Run Service Agent:
        `service-{deploying_project_number}@serverless-robot-prod.iam.gserviceaccount.com`
        ([Deploy to Cloud Run](https://docs.cloud.google.com/artifact-registry/docs/integrate-cloud-run.md)).
    -   Deploying from source creates and uses the `cloud-run-source-deploy`
        repository in the deployment region.
-   **Cloud Build:**
    -   Builds pushing or pulling images require `roles/artifactregistry.writer`
        (to push) or `roles/artifactregistry.reader` (to pull) for the **build's
        active service account**—either a user-specified service account, the
        Compute Engine default service account
        (`{project_number}-compute@developer.gserviceaccount.com`), or the legacy
        Cloud Build service account
        (`{project_number}@cloudbuild.gserviceaccount.com`), especially for
        cross-project pushes
        ([Cloud Build service account](https://docs.cloud.google.com/build/docs/cloud-build-service-account.md)).
-   **Compute Engine VMs:**
    -   VMs require **both** IAM roles on the attached service account **and**
        sufficient instance OAuth access scopes: `storage-ro` (pull Docker),
        `storage-rw` (push/pull Docker), or `cloud-platform` (required for all
        non-Docker formats such as Apt, Yum, Python, Maven, and `gcloud`
        metadata commands). Changing access scopes requires stopping the VM
        first.

## CMEK encryption errors

Customer-managed encryption keys (CMEK) have strict creation-time constraints
([CMEK setup](https://docs.cloud.google.com/artifact-registry/docs/cmek.md)):

-   **Immutable after creation:** You cannot switch a repository between
    Google-managed encryption and CMEK, or rotate to a different KMS key name,
    after repository creation.
-   **Matching location:** The Cloud KMS key ring location must match the
    Artifact Registry repository location (for example `us-central1` or `us`).
-   **Required KMS binding:** The Artifact Registry Service Agent
    (`service-{project_number}@gcp-sa-artifactregistry.iam.gserviceaccount.com`)
    must hold `roles/cloudkms.cryptoKeyEncrypterDecrypter` on the KMS key.
-   **KMS quotas:** Uploads and downloads on CMEK-encrypted repositories consume
    Cloud KMS cryptographic operation quotas.
