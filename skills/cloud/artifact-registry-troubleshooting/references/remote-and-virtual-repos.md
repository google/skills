# Remote repositories, virtual repositories, and VPC Service Controls

-   [Remote repository upstream errors](#remote-repository-upstream-errors): Lines 12-38
-   [Upstream authentication and third-party blocking](#upstream-authentication-and-third-party-blocking): Lines 40-72
-   [OS package remote repos and Connector repos](#os-package-remote-repos-and-connector-repos): Lines 74-91
-   [Virtual repository routing and permissions](#virtual-repository-routing-and-permissions): Lines 93-130
-   [VPC Service Controls and private connectivity](#vpc-service-controls-and-private-connectivity): Lines 132-172

All mutations require explicit user approval first. Prefix every `gcloud`
command as described in [attribution.md](attribution.md).

## Remote repository upstream errors

Remote repositories cache artifacts on first pull from an external upstream or
a standard Artifact Registry repository
([Remote repositories overview](https://docs.cloud.google.com/artifact-registry/docs/repositories/remote-overview.md),
[Troubleshoot remote repositories](https://docs.cloud.google.com/artifact-registry/docs/troubleshoot-remote.md)):

| Error / status | Cause | Verified fix |
| :--- | :--- | :--- |
| `404` (`Received invalid response from external repository; url=...`) | Requested artifact or version does not exist in the upstream source, or the caller hit the direct file download API before caching it via the format endpoint | Verify package name/version upstream; pull once through the format endpoint (such as `docker pull`) to cache it |
| `429` (`Resource has been exhausted` or Docker Hub `toomanyrequests`) | Organization-wide public upstream host read limit reached (unauthenticated), or upstream Docker Hub rate limit reached | Configure authenticated upstream credentials (for example Docker Hub PAT in Secret Manager) or reduce uncached request rate |
| `502` (`Received invalid http status code ...` / `invalid redirect URL` / `unexpected EOF` / `denied by external repository's robots.txt`) | Upstream returned an HTTP error, invalid redirect, EOF, or `robots.txt` block, or custom upstream URI is misconfigured | Inspect the exact upstream `url=` in the error; verify custom upstream uses HTTPS and valid path; fix `robots.txt` or upstream response |
| `504` (`Timeout while calling external repository` / `Timeout before connecting to external repository`) | Upstream is offline, unreachable from the internet, or timing out | Confirm upstream service health and verify the upstream has a public IP (private VPC/on-prem upstreams without a public IP are unsupported) |

Documented remote repository constraints:

-   Custom remote repository upstream URIs must use **HTTPS** (plain HTTP is not
    supported for custom URLs) and must be internet-accessible.
-   Maximum data retrieval from an upstream per request is **9.9 GB**
    ([Quotas and limits](https://docs.cloud.google.com/artifact-registry/quotas.md#limits)).
-   Maven remote repositories do not allow setting a `SNAPSHOT` or `RELEASE`
    version policy.
-   Mutable index/metadata files refresh from upstream only after their default
    cache age expires: Maven `maven-metadata.xml` (**5 minutes**,
    `archetype-catalog.xml` **1 hour**), npm manifests (**5 minutes**), Python
    index files (**1 hour**), Docker list/tags (**1 hour**), Apt/Yum index files
    (**2 minutes**) and packages (**72 hours**).

## Upstream authentication and third-party blocking

For private upstreams or higher Docker Hub limits, store a personal access
token in Secret Manager and attach it to the remote repository
([Authenticate remote repositories](https://docs.cloud.google.com/artifact-registry/docs/repositories/configure-remote-authentication.md),
[Docker Hub remote auth](https://docs.cloud.google.com/artifact-registry/docs/docker/configure-remote-auth-docker-hub.md)):

1.  Verify the Artifact Registry Service Agent
    (`service-{project_number}@gcp-sa-artifactregistry.iam.gserviceaccount.com`)
    has `roles/secretmanager.secretAccessor` on the Secret Manager secret (and
    `roles/cloudkms.cryptoKeyDecrypter` if the secret is CMEK-encrypted).
2.  Confirm the secret version path in `gcloud artifacts repositories describe`
    and update only after user approval:

    ```bash
    gcloud artifacts repositories update {repository} \
      --project={project_id} --location={location} \
      --remote-username={username} \
      --remote-password-secret-version=projects/{secret_project_id}/secrets/{secret_id}/versions/{secret_version}
    ```

3.  **Upstream `403 Forbidden` during remote validation (`Failed to validate
    remote upstream`):** Some third-party registries block requests carrying
    `User-Agent: Google-Artifact-Registry`. Isolate with two read-only `curl`
    checks (standard user agent vs `Google-Artifact-Registry`):

    ```bash
    curl -s -o /dev/null -w "%{http_code}\n" -I "https://{upstream_host}/"
    curl -s -o /dev/null -w "%{http_code}\n" -I -H "User-Agent: Google-Artifact-Registry" "https://{upstream_host}/"
    ```

    If the first returns `401` and the second returns `403`, ask the upstream
    provider to allowlist `User-Agent: Google-Artifact-Registry`.

## OS package remote repos and Connector repos

-   **Apt/Yum remote repositories (Preview):**
    -   Client repository URLs for remote OS repos use `/remote/` in the path
        (`https://{location}-yum.pkg.dev/remote/{project_id}/{repository}`),
        not `/projects/`.
    -   **`Can not load RPM file: ...`:** Install by package name only (for
        example `nano`), not the full versioned RPM filename
        ([Troubleshoot remote repositories](https://docs.cloud.google.com/artifact-registry/docs/troubleshoot-remote.md#os-pkgs)).
    -   **Wrong Yum repo chosen:** Yum prioritizes repositories alphabetically
        by repo ID (`[base]` / `[baseos]` vs your remote repo name); adjust the
        repo name or `yum.conf` priorities.
-   **Connector repositories (Preview):** Docker-only pass-through proxy mode
    that forwards pulls directly to upstream without caching blobs in Artifact
    Registry
    ([Connector repositories overview](https://docs.cloud.google.com/artifact-registry/docs/repositories/connector-overview.md)).
    Diagnose upstream `401`/`403`/`429`/`502`/`504` errors with the same remote
    checks above.

## Virtual repository routing and permissions

Virtual repositories expose multiple standard or remote upstreams behind one
endpoint
([Virtual repositories overview](https://docs.cloud.google.com/artifact-registry/docs/repositories/virtual-overview.md),
[Create virtual repositories](https://docs.cloud.google.com/artifact-registry/docs/repositories/virtual-repo.md)):

1.  **Priority weights (`priority` integer):** Higher numeric values win (for
    example `100` beats `20`). If two upstreams share the same `priority`,
    Artifact Registry can serve from either. Always pin explicit package
    versions when requesting artifacts; omitting a version lets the package
    manager pick the newest version across upstreams. Configure clients to query
    **only** the virtual repository (never mix PyPI/npm and virtual repos in the
    same client config) to avoid dependency confusion.
2.  **Cross-project upstream permissions:** The virtual repository's **Artifact
    Registry Service Agent**
    (`service-{virtual_project_number}@gcp-sa-artifactregistry.iam.gserviceaccount.com`)
    must have `roles/artifactregistry.reader` (or a custom role with
    `artifactregistry.repositories.readViaVirtualRepository`) on every upstream
    project or repository.
3.  **Location, format, and empty listing:** Every upstream repository must be
    in the **same region or multi-region** and have the **same format** as the
    virtual repository (Apt/Yum virtual upstreams must be Artifact Registry
    standard repositories). Because virtual repositories store no data
    themselves, `gcloud artifacts docker images list` and the Console show them
    as empty; inspect the upstream repositories instead.
4.  **Virtual repository limits:** Up to **30** upstream policies per virtual
    repository, **250** total upstream resolutions per request, and **30**
    remote upstream resolutions per request. Maven virtual repositories cannot
    enforce a `SNAPSHOT`/`RELEASE` version policy.

To update upstream priorities after user approval:

```bash
gcloud artifacts repositories update {repository} \
  --location={location} --project={project_id} \
  --upstream-policy-file={policy_file}
```

## VPC Service Controls and private connectivity

([Securing with VPC Service Controls](https://docs.cloud.google.com/artifact-registry/docs/securing-with-vpc-sc.md),
[Remote repositories in VPC-SC](https://docs.cloud.google.com/artifact-registry/docs/repositories/remote-repo.md#vpc)):

1.  **Remote repositories inside a perimeter default to `DENY`:** Even with
    valid IAM and Secret Manager roles, remote repositories inside a VPC-SC
    perimeter block external upstream fetches unless explicitly allowed for that
    project and location. Check current state first:

    ```bash
    gcloud artifacts vpcsc-config describe --project={project_id} --location={location}
    ```

    Allowing external upstream access (`gcloud artifacts vpcsc-config allow
    --project={project_id} --location={location}`, after approval) requires
    **both** `roles/artifactregistry.admin` on the project **and**
    `roles/accesscontextmanager.policyEditor` on the organization/access policy
    (IAM resource conditions are not supported on `vpcsc-config`).
2.  **Private Google Access / `pkg.dev` DNS:** Workloads inside a private VPC
    or VPC-SC perimeter must configure Private Google Access and DNS for
    `*.pkg.dev` pointing to `restricted.googleapis.com` (`199.36.153.4/30`) or
    `private.googleapis.com` (`199.36.153.8/30`).
3.  **Cross-perimeter pulls (Cloud Run / GKE / Cloud Build):** Keep the Artifact
    Registry project and workload project in the same perimeter, or configure a
    perimeter bridge or matching egress + ingress rules for
    `artifactregistry.googleapis.com` (and check VPC-SC violation audit logs in
    [triage-and-logs.md](triage-and-logs.md#read-bounded-cloud-audit-logs)).
4.  **`gcr.io` and `mirror.gcr.io` rules:** Ingress/egress policies targeting
    `gcr.io` repositories must use `identityType: ANY_IDENTITY` (not
    `ANY_SERVICE_ACCOUNT` or `ANY_USER_ACCOUNT`). Pulling cached Docker Hub
    images from `mirror.gcr.io` requires an explicit egress rule to
    `projects/342927644502` for `artifactregistry.googleapis.com/DockerRead`.
5.  **Benign `A stale file was returned` Data Access error logs on virtual
    repos:** When a virtual repository queries multiple upstreams in parallel
    and cancels a slower authenticated remote upstream after a higher-priority
    upstream succeeds, an `ERROR` Data Access log entry (`status.code=7`, `"A
    stale file was returned"`) can appear even though client pulls return `200`.
    Confirm that client pulls and direct uncached remote pulls succeed; only
    change Secret Manager/KMS IAM if logs explicitly show `AccessSecretVersion`
    `403` permission denied.
