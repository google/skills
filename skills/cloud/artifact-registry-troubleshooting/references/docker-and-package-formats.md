# Docker, container images, and package format errors

-   [Docker image paths and gcr.io repositories](#docker-image-paths-and-gcrio-repositories): Lines 11-37
-   [Image push, pull, tag, and delete failures](#image-push-pull-tag-and-delete-failures): Lines 39-67
-   [Rate limits (429) and 10,000-item listing cap](#rate-limits-429-and-10000-item-listing-cap): Lines 69-84
-   [Language and OS package formats](#language-and-os-package-formats): Lines 86-160

All mutations require explicit user approval first. Prefix every `gcloud`
command as described in [attribution.md](attribution.md).

## Docker image paths and gcr.io repositories

Verify the URI structure before debugging auth or IAM
([Repository and image names](https://docs.cloud.google.com/artifact-registry/docs/docker/names.md)):

```text
{location}-docker.pkg.dev/{project_id}/{repository}/{image}:{tag}
{location}-docker.pkg.dev/{project_id}/{repository}/{image}@sha256:{digest}
```

Common path mistakes
([Troubleshoot container images](https://docs.cloud.google.com/artifact-registry/docs/docker/troubleshoot.md)):

-   **Missing `{repository}` segment:** Unlike legacy Container Registry,
    Artifact Registry requires a repository name
    (`{project_id}/{repository}/{image}`) and requires creating the repository
    before pushing to a `pkg.dev` URL.
-   **Domain-scoped project IDs (`:` in project ID):** Docker treats `:` as a
    tag separator. Replace `:` with `/` in Docker commands and URIs (for
    example `example.com/my-project/my-repo/my-image:v1`).
-   **Legacy `gcr.io` URLs on Artifact Registry:** Multi-regional `gcr.io`
    repositories (`gcr.io`, `us.gcr.io`, `eu.gcr.io`, `asia.gcr.io`) are hosted
    on Artifact Registry and map to multi-regional locations (`us`, `europe`,
    `asia`)
    ([gcr.io repositories](https://docs.cloud.google.com/artifact-registry/docs/transition/gcr-repositories.md)).
    Check `gcloud artifacts settings describe --project={project_id}` to verify
    redirection status.

## Image push, pull, tag, and delete failures

| Symptom / error | Cause | Verified fix |
| :--- | :--- | :--- |
| `MANIFEST_UNKNOWN: Manifest has media type "application/vnd.oci.image.manifest.v1+json" but client accepts ["application/vnd.docker.distribution.manifest.v2+json"]` | Artifact Registry returned `404` because the stored OCI/Docker manifest media type does not match the client's `Accept` header | Inspect the manifest media type or convert the image format with `skopeo copy -f v2s2` (or rebuild in Docker v2 schema 2 format) |
| `MANIFEST_INVALID: cannot delete tag ...` or `cannot update tag ... The repository has enabled tag immutability` | Repository has `immutableTags` enabled; existing tags cannot be reassigned or deleted, and tagged versions cannot be deleted | Push with a new unique tag (for example git SHA or semver), or ask the user whether they intentionally want to disable tag immutability (deleting untagged digests remains allowed) |
| `Precondition check failed` when deleting an image digest | The digest is a child image referenced by a multi-architecture manifest list or OCI image index | List tags/manifests in the repository (`gcloud artifacts docker images list ... --include-tags`), delete the parent manifest list first (after approval), then delete the child digest |
| Digest (`sha256:...`) changed after re-pushing or re-tagging with `docker push` | `docker push` can re-serialize image manifests or compression metadata | Use `gcloud artifacts docker tags add` for same-repository re-tagging, or `gcrane` / `skopeo` for cross-region copies so digests stay identical ([Manage images](https://docs.cloud.google.com/artifact-registry/docs/docker/manage-images.md), [Copy images](https://docs.cloud.google.com/artifact-registry/docs/docker/copy-images.md)) |
| Need to export images or artifacts to Cloud Storage | Direct copy to a GCS bucket uses the AR Service Agent | Grant `roles/storage.objectAdmin` (or narrow bucket write access) to `service-{project_number}@gcp-sa-artifactregistry.iam.gserviceaccount.com` and run `gcloud artifacts versions export` or `tags export` ([AR Service Agent](https://docs.cloud.google.com/artifact-registry/docs/ar-service-account.md#export)) |

To inspect stored tags and manifest media type safely (read-only):

```bash
gcloud artifacts docker images describe \
  {location}-docker.pkg.dev/{project_id}/{repository}/{image}:{tag}

curl -s -D - -o /dev/null \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://{location}-docker.pkg.dev/v2/{project_id}/{repository}/{image}/manifests/{tag}"
```

Delete a specific image or tag only after explicit user approval (use
`--delete-tags` when deleting a digest that still has tags):

```bash
gcloud artifacts docker images delete \
  {location}-docker.pkg.dev/{project_id}/{repository}/{image}@sha256:{digest} \
  --delete-tags
```

## Rate limits (429) and 10,000-item listing cap

-   **HTTP `429 Too Many Requests` on `/v2/_catalog`:** The Docker Registry API
    `/v2/_catalog` endpoint is computationally expensive and protected by
    platform-level rate limiting independent of project quotas. Replace
    `/v2/_catalog` calls with `gcloud artifacts repositories list` or `gcloud
    artifacts docker images list`, which use the Artifact Registry API instead
    ([Troubleshoot container images](https://docs.cloud.google.com/artifact-registry/docs/docker/troubleshoot.md#429)).
-   **Incomplete tag or package list (> 10,000 versions):** Format-specific API
    endpoints (Docker Registry API tag listing, Python Simple API `/simple/`)
    return incomplete results once a repository or package exceeds 10,000 items
    ([Quotas and limits](https://docs.cloud.google.com/artifact-registry/quotas.md#limit-list-repo)).
    Use `gcloud artifacts docker images list` or `gcloud artifacts versions
    list` (which query the Artifact Registry API directly without that cap), and
    use cleanup policies to prune old versions so package managers can resolve
    new uploads.

## Language and OS package formats

### Python (`pip` and `twine`)

([Troubleshoot Python packages](https://docs.cloud.google.com/artifact-registry/docs/python/troubleshoot.md)):

-   Verify the index URL includes `/simple/` for `pip`
    (`https://{location}-python.pkg.dev/{project_id}/{repository}/simple/`) and
    uses the repository root (without `/simple/`) for `twine upload`.
-   Diagnose `403` (missing IAM or `keyrings.google-artifactregistry-auth` /
    `.pypirc` / ADC) vs `404` (wrong package name or version) using verbose
    client flags:

    ```bash
    pip install -vv --index-url https://{location}-python.pkg.dev/{project_id}/{repository}/simple/ {package}
    twine upload --repository-url https://{location}-python.pkg.dev/{project_id}/{repository}/ --verbose dist/*
    ```

-   If `pip` cannot see newly uploaded versions on a package with thousands of
    versions, verify full version count with `gcloud artifacts versions list`
    and prune old versions with a cleanup policy.

### Node.js (`npm` / `yarn`)

([Troubleshoot Node.js packages](https://docs.cloud.google.com/artifact-registry/docs/nodejs/troubleshoot.md)):

-   **Cannot overwrite or delete-and-republish the same version:** `npm`
    publishing enforces immutable package versions. Even after deleting a
    package version from the repository, you cannot republish the same version
    number. Bump the package version or use npm dist-tags.

### Java (`mvn` / Gradle)

([Troubleshoot Java packages](https://docs.cloud.google.com/artifact-registry/docs/java/troubleshoot.md)):

-   **Cannot resolve `<parent>` POM or Maven plugins:** Maven resolves parent
    POMs and plugins before loading wagons declared inside `pom.xml`. Add
    `artifactregistry-maven-wagon` to `${maven.projectBasedir}/.mvn/extensions.xml`
    as a core extension.
-   **Cannot overwrite non-unique snapshots:** Check `mavenConfig.versionPolicy`
    (`RELEASE` / `SNAPSHOT`) and `mavenConfig.allowSnapshotOverwrites` using
    `gcloud artifacts repositories describe`. Maven `versionPolicy` is set at
    repository creation and cannot be changed afterward.

### Helm

([Troubleshoot Helm charts](https://docs.cloud.google.com/artifact-registry/docs/helm/troubleshoot.md)):

-   **OCI commands fail on older Helm clients:** Helm 3.7.0 introduced breaking
    OCI changes; upgrade to **Helm 3.8.0 or later**.
-   If `401` errors start after 60 minutes, clear cached token logins with
    `helm registry logout https://{location}-docker.pkg.dev` (see
    [auth-iam-and-integrations.md](auth-iam-and-integrations.md#docker-and-helm-credential-helpers)).

### OS packages (`apt` and `yum`/`dnf`)

([Troubleshoot OS packages](https://docs.cloud.google.com/artifact-registry/docs/os-packages/troubleshoot.md)):

-   **`401` / `403` from GCE VMs:** Confirm the VM service account has
    `roles/artifactregistry.reader` **and** the VM has the `cloud-platform`
    access scope (`storage-ro` is not enough for Apt/Yum). For Apt standard
    repositories, verify the `ar+https://` URL prefix.
-   **`E: Unable to locate package apt-transport-artifact-registry`:** Install
    the repository signing key (`repo-signing-key.gpg`) first, then retry VM
    setup.
-   **`Plugin "artifact-registry" can't be imported` (Yum/DNF):** Run the plugin
    directly with `python` / `python3` (`rpm -ql dnf-plugin-artifact-registry |
    grep artifact-registry.py`) to expose Python dependency errors.
-   **Recently uploaded `.deb` / `.rpm` missing in `apt`/`yum`:** Apt and Yum
    repositories regenerate metadata indexes asynchronously (seconds for small
    repos, several minutes for large ones). Confirm the file landed using
    `gcloud artifacts files list --package={package} --repository={repository}
    --location={location} --project={project_id}`.
-   **Partial batch import failures (`code: 16` after ~60 minutes):** OAuth
    tokens expire after 60 minutes; split large imports into smaller batches.
