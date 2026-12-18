# Triage, logs, and inspection commands

-   [Inspect repositories and artifacts](#inspect-repositories-and-artifacts): Lines 11-50
-   [Check IAM, VPC-SC, and cleanup policies](#check-iam-vpc-sc-and-cleanup-policies): Lines 52-75
-   [Read bounded Cloud Audit Logs](#read-bounded-cloud-audit-logs): Lines 77-113
-   [When logs are empty](#when-logs-are-empty): Lines 115-139

All commands in this file are read-only. Prefix every `gcloud` command as
described in [attribution.md](attribution.md).

## Inspect repositories and artifacts

List every repository in a project across all locations to confirm the exact
`REPOSITORY`, `FORMAT`, `MODE`, `LOCATION`, and `ENCRYPTION`
([General troubleshooting](https://docs.cloud.google.com/artifact-registry/docs/troubleshooting.md)):

```bash
gcloud artifacts repositories list --project={project_id} --location=all \
  --format="table(name.basename():label=REPOSITORY,format,mode,name.segment(3):label=LOCATION,createTime)"
```

Describe a single repository to see its mode (`STANDARD_REPOSITORY`,
`REMOTE_REPOSITORY`, or `VIRTUAL_REPOSITORY`), `dockerConfig.immutableTags`,
`mavenConfig`, `remoteRepositoryConfig`, `virtualRepositoryConfig`,
`cleanupPolicies`, `cleanupPolicyDryRun`, and `kmsKeyName`:

```bash
gcloud artifacts repositories describe {repository} \
  --location={location} --project={project_id}
```

Inspect project-level Artifact Registry settings (such as `gcr.io` redirection
status) and supported locations:

```bash
gcloud artifacts settings describe --project={project_id}
gcloud artifacts locations list
```

List container images, tags, packages, versions, and files directly through the
Artifact Registry API (not subject to the 10,000-item format-API listing limit):

```bash
gcloud artifacts docker images list {location}-docker.pkg.dev/{project_id}/{repository} \
  --include-tags --limit=50
gcloud artifacts docker images describe {location}-docker.pkg.dev/{project_id}/{repository}/{image}:{tag}
gcloud artifacts packages list --repository={repository} --location={location} --project={project_id} --limit=50
gcloud artifacts versions list --package={package} --repository={repository} --location={location} --project={project_id} --limit=50
gcloud artifacts files list --package={package} --repository={repository} --location={location} --project={project_id} --limit=50
```

## Check IAM, VPC-SC, and cleanup policies

Inspect repository-level and project-level IAM policies, remote VPC-SC
settings, and configured cleanup policies before proposing any changes:

```bash
gcloud artifacts repositories get-iam-policy {repository} \
  --location={location} --project={project_id}

gcloud projects get-iam-policy {project_id} \
  --flatten="bindings[].members" \
  --filter="bindings.role:artifactregistry" \
  --format="table(bindings.role,bindings.members)"

gcloud artifacts vpcsc-config describe \
  --location={location} --project={project_id}

gcloud artifacts repositories list-cleanup-policies {repository} \
  --location={location} --project={project_id}
```

For cross-project access, also check the project IAM policy and service agent
bindings in the caller project (for example GKE, Cloud Run, or Cloud Build) and
any upstream project for virtual repositories.

## Read bounded Cloud Audit Logs

Artifact Registry records two categories of Cloud Audit Logs
([Artifact Registry audit logging](https://docs.cloud.google.com/artifact-registry/docs/audit-logging.md)):

| Log | Enabled by default | Use it for |
| :--- | :--- | :--- |
| `cloudaudit.googleapis.com%2Factivity` | Yes (Admin Activity) | Repository creation/deletion, IAM updates, cleanup policy updates (`UpdateRepository`) |
| `cloudaudit.googleapis.com%2Fdata_access` | No (`DATA_READ` and `DATA_WRITE` must be enabled explicitly) | Image push/pull (`Docker-PutManifest`, `Docker-GetManifest`, `Docker-ServeBlob`), package install/upload, cleanup policy dry-run and delete runs (`BatchDeleteVersions`) |

Always bound `gcloud logging read` with `--freshness` or a UTC timestamp window
and `--limit`, and select only needed fields:

```bash
# Admin Activity and Data Access audit logs for Artifact Registry
gcloud logging read 'protoPayload.serviceName="artifactregistry.googleapis.com" AND timestamp>="{start_utc}" AND timestamp<="{end_utc}"' \
  --project={project_id} --limit=20 \
  --format="json(timestamp,logName,protoPayload.methodName,protoPayload.status,protoPayload.authenticationInfo.principalEmail,protoPayload.resourceName)"

# Permission denials (401/403) recorded in audit logs
gcloud logging read 'protoPayload.serviceName="artifactregistry.googleapis.com" AND (protoPayload.status.code=7 OR protoPayload.status.code=16)' \
  --project={project_id} --freshness=2h --limit=20 \
  --format="json(timestamp,protoPayload.methodName,protoPayload.status,protoPayload.authenticationInfo.principalEmail,protoPayload.resourceName)"

# Cleanup policy dry-run audit logs (requires DATA_WRITE Data Access logs enabled)
gcloud logging read 'protoPayload.serviceName="artifactregistry.googleapis.com" AND protoPayload.request.parent="projects/{project_id}/locations/{location}/repositories/{repository}/packages/-" AND protoPayload.request.validateOnly=true' \
  --resource-names="projects/{project_id}" \
  --project={project_id} --freshness=48h --limit=20

# VPC Service Controls violation logs
gcloud logging read 'severity=ERROR AND protoPayload.metadata."@type"="type.googleapis.com/google.cloud.audit.VpcServiceControlAuditMetadata"' \
  --project={project_id} --freshness=2h --limit=20 \
  --format="json(timestamp,protoPayload.status,protoPayload.metadata)"
```

On `BatchDeleteVersions` cleanup audit logs, `protoPayload.request.validateOnly:
true` indicates a dry run and `false` (or omitted) indicates an active deletion.

## When logs are empty

-   **Data Access logs not enabled:** `DATA_READ` and `DATA_WRITE` audit logs
    are not recorded unless configured in Cloud Logging
    ([Configure Data Access audit logs](https://docs.cloud.google.com/logging/docs/audit/configure-data-access.md)).
-   **Cleanup dry run hasn't run yet:** Cleanup policies execute periodically
    and take up to about 1 day to emit `BatchDeleteVersions` entries, and only
    when at least one `Delete` policy is configured
    ([Configure cleanup policies](https://docs.cloud.google.com/artifact-registry/docs/repositories/cleanup-policy.md)).
-   **Missing log viewer role for Data Access logs:** Viewing Data Access audit
    logs requires `roles/logging.privateLogViewer` in addition to basic log
    viewer permissions
    ([Logging access control](https://docs.cloud.google.com/logging/docs/access-control.md)).
-   **Public repository (`allUsers` / `allAuthenticatedUsers`):** Data Access
    logs can be omitted when a repository grants public access
    ([Cloud Audit Logs overview](https://docs.cloud.google.com/logging/docs/audit.md)).
-   **Unauthenticated token failures:** Missing or invalid credentials rejected
    before authorization checks may not appear in Data Access logs; test
    directly with `curl` or credential helpers.
-   **Log sink exclusions:** Check `gcloud logging sinks list
    --project={project_id}` to confirm an exclusion filter is not dropping
    `cloudaudit.googleapis.com%2Fdata_access` or `severity=INFO` entries.
-   **Wrong project or API disabled:** Verify the repository's host project ID
    and confirm `artifactregistry.googleapis.com` is enabled with
    `gcloud services list --enabled --project={project_id}`.
