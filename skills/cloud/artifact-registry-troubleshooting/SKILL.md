---
name: artifact-registry-troubleshooting
metadata:
  version: "1.0.0"
  publisher: google
  category: DevOps
description: >-
  Diagnoses push, pull, authentication, permission, remote/virtual repository,
  and cleanup policy failures on Google Cloud Artifact Registry. Use when Docker
  or package manager calls (`docker`, `helm`, `pip`, `npm`, `mvn`, `apt`, `yum`)
  return 401, 403 (`Unauthenticated request` or `Permission denied`), 404
  (`MANIFEST_UNKNOWN`), 429, 502, or 504; when GKE (`ImagePullBackOff`), Cloud
  Run, Cloud Build, or Compute Engine fails to pull or push artifacts; when
  remote or virtual repositories fail upstream auth, VPC Service Controls, or
  priority routing; when cleanup policies fail to delete, keep unexpected
  versions, or produce no dry-run audit logs; or when validating a cleanup
  policy JSON file. Don't use for Artifact Analysis vulnerability scanning or
  SBOMs, Cloud Build build-step or trigger failures (or trigger setup via
  `cloud-build-basics`), GKE pod runtime crashes
  (`gke-workload-troubleshooting`), or CI/CD pipeline design
  (`google-cicd-pipeline-design`).
---

# Artifact Registry Troubleshooting

Use this skill to diagnose and resolve failures on Google Cloud Artifact
Registry repositories and artifacts. Work strictly from three sources of
evidence:

1.  Public Google Cloud documentation linked from this skill.
2.  The user's own project, inspected read-only with the user's own credentials.
3.  Error outputs, client configs, or cleanup policy JSON files that the user
    provides.

## Scope

This skill covers **Core Artifact Registry** repositories (`STANDARD`, `REMOTE`,
`VIRTUAL`, and Preview `CONNECTOR` repositories), authentication, IAM, VPC
Service Controls, CMEK, cleanup policies, and integrations with GKE, Cloud Run,
Cloud Build, Compute Engine, and package managers.

Out of scope (do not run Artifact Registry triage steps; point the user to the
documented destination instead):

-   **Artifact Analysis (vulnerability scanning, On-Demand Scanning, SBOM
    generation):** See
    [Artifact Analysis overview](https://docs.cloud.google.com/artifact-analysis/docs/artifact-analysis.md),
    [Automatic scanning](https://docs.cloud.google.com/artifact-analysis/docs/enable-automatic-scanning.md),
    and
    [On-Demand Scanning](https://docs.cloud.google.com/artifact-analysis/docs/enable-ods.md).
-   **Cloud Build build steps, triggers, or worker pools** unrelated to
    Artifact Registry push/pull: see
    [Cloud Build troubleshooting](https://docs.cloud.google.com/build/docs/troubleshooting.md)
    (or use `cloud-build-basics` for basic trigger setup).
-   **GKE Pod runtime crashes (`CrashLoopBackOff`, `OOMKilled`)** after an
    image pull succeeds: use `gke-workload-troubleshooting`.
-   **End-to-end CI/CD pipeline design:** use `google-cicd-pipeline-design`.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Ground rules

| Rule | Why |
| :--- | :--- |
| Stay read-only until the user approves a change. Run only `list`, `describe`, `get-iam-policy`, `list-cleanup-policies`, `vpcsc-config describe`, bounded `logging read`, and read-only `curl -I` / `Secret`-redacted `docker-credential-gcloud get` checks (always pipe `docker-credential-gcloud get` through the `Secret`-redacting filter in [auth-iam-and-integrations.md](references/auth-iam-and-integrations.md#docker-and-helm-credential-helpers) so the OAuth2 access token is never printed). | Repositories serve production workloads and CI/CD pipelines; unintended IAM or cleanup changes can expose artifacts or delete images. |
| Before any change, show the exact command, the resource it changes, its impact, and how to undo it, then wait for explicit user confirmation. | The user owns the project and production state. |
| Never fix `401` or `403` by granting `allUsers`, `allAuthenticatedUsers`, `roles/editor`, or `roles/owner`. | Grant the narrowest predefined role (`roles/artifactregistry.reader` or `writer`) to the exact principal instead. |
| Keep every `gcloud logging read` bounded with `--freshness` or a UTC timestamp window and `--limit`. | Unbounded log reads are slow and pull excessive data. |
| Redact access tokens, Docker credentials, Secret Manager values, and service account keys before showing outputs or commands. | Logs, `docker login` commands, and credential helpers can expose live secrets. |
| Never auto-install software or modify host files (`~/.docker/config.json`, `.mvn/extensions.xml`) without explicit user approval. | Host and credential config changes must be approved by the user. |
| Base every limit, quota, and error meaning on a linked public doc or verified project output. | Guessing undocumented behavior leads to wrong fixes. |
| For Preview features (Connector repositories, Apt/Yum remote and virtual repositories), check [Artifact Registry release notes](https://docs.cloud.google.com/artifact-registry/docs/release-notes.md) before answering. | Preview capabilities and flags change between releases. |

## Prerequisites

1.  **Google Cloud CLI (`gcloud`).** Verified with version `595.0.0`; see
    [Install the gcloud CLI](https://docs.cloud.google.com/sdk/docs/install-sdk.md).
    If `gcloud` is not installed or the user prefers not to execute commands,
    work in *evidence mode*: give the user the exact read-only commands to run
    and diagnose from the pasted output.
2.  **Authentication.** For local CLI use, authenticate via `gcloud auth login`
    (and `gcloud auth application-default login` for SDKs or the standalone
    `docker-credential-gcr` helper, or set `GOOGLE_APPLICATION_CREDENTIALS` for
    a service account key); never ask the user to paste secrets or key files.
3.  **Project selection & billing.** Ask for the repository's `{project_id}` and
    pass `--project={project_id}` on every command (do not run
    `gcloud config set` on the user's workstation). Verify an active **billing
    account** is attached to the project (even within the free tier); see
    [Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing).
4.  **API enablement.** Artifact Registry requires
    `artifactregistry.googleapis.com`. Check with
    `gcloud services list --enabled --project={project_id}` (enabling an API via
    `gcloud services enable artifactregistry.googleapis.com` requires user
    approval).
5.  **IAM roles for diagnosis (read-only):** `roles/artifactregistry.reader`,
    `roles/logging.viewer` (plus `roles/logging.privateLogViewer` to read Data
    Access audit logs), `roles/serviceusage.serviceUsageViewer`, and
    `roles/accesscontextmanager.policyReader` (for `vpcsc-config describe`).
6.  **IAM roles for fixes (only after approval):**
    `roles/artifactregistry.writer` (read and push/upload artifacts; prefer
    this over `repoAdmin` unless deletion is needed),
    `roles/artifactregistry.repoAdmin` (`writer` plus ability to delete
    artifacts/tags; use only when deletion is needed),
    `roles/artifactregistry.admin` (repositories, cleanup policies, VPC-SC),
    `roles/resourcemanager.projectIamAdmin` (project IAM bindings),
    `roles/secretmanager.admin` (remote upstream Secret Manager access),
    `roles/accesscontextmanager.policyEditor` (remote `vpcsc-config`
    allow/deny), and `roles/cloudkms.admin` (CMEK KMS bindings).
7.  **Locations.** Repositories are regional or multi-regional (`us`, `europe`,
    `asia`). Always target the repository's actual location—or, when creating
    examples or when no repository exists yet, prefer the user's local or
    configured region (for example via `gcloud config get-value
    artifacts/location` or `compute/region`, falling back to `us-central1`
    only if no local region is known). Verify available locations with
    `gcloud artifacts locations list`; see
    [Repository locations](https://docs.cloud.google.com/artifact-registry/docs/repositories/repo-locations.md)
    and [Cloud locations](https://cloud.google.com/about/locations).

## Workflow

Copy this checklist into your notes and tick it off as you go:

```text
- [ ] 1. Context collected (project, location, repo, exact error, caller identity)
- [ ] 2. Repository format, mode, and project settings inspected
- [ ] 3. Expected or transient states ruled out
- [ ] 4. Bounded Cloud Audit Logs inspected
- [ ] 5. One branch chosen from the classification table
- [ ] 6. Root cause stated with redacted evidence and a public doc link
- [ ] 7. Fix proposed, approved, and applied (or handed to the user)
- [ ] 8. Fix verified
- [ ] 9. Escalated to Cloud Customer Care, if needed
```

### 1. Collect context

Extract these facts from the user's prompt first, and ask only for what is
missing:

| Needed | Why |
| :--- | :--- |
| `{project_id}`, `{location}`, `{repository}` | Scopes every `gcloud` and audit log query; never guess `{project_id}` |
| Full failing URI, command, or cleanup policy JSON | Catches missing `{repository}` segments, wrong paths, or JSON schema errors |
| Verbatim HTTP status and error string (redacted) | Separates missing credentials (`Unauthenticated request`) from IAM/VPC-SC (`Permission denied`) or format errors |
| Caller identity & environment (local Docker, `sudo`, GKE, Cloud Run, Cloud Build, GCE VM, third-party CI) | Identifies which service account, access scope, or credential config applies |
| Approximate UTC failure window and recent changes | Bounds audit log queries and surfaces recent IAM, policy, or perimeter edits |

If `{project_id}` is unknown and no offline file (such as a cleanup policy JSON)
was provided, ask for `{project_id}` before running `gcloud` commands.

### 2. Inspect repository and project settings

Before running any `gcloud` command (including prerequisite checks), read and
follow [Usage Attribution](references/attribution.md).

Run read-only inspection commands to verify the repository actually exists in
the expected project, location, format, and mode:

```bash
gcloud artifacts repositories list --project={project_id} --location=all \
  --format="table(name.basename():label=REPOSITORY,format,mode,name.segment(3):label=LOCATION,createTime)"

gcloud artifacts repositories describe {repository} \
  --location={location} --project={project_id}

gcloud artifacts settings describe --project={project_id}
```

Confirm whether the repository is `STANDARD_REPOSITORY`, `REMOTE_REPOSITORY`,
`VIRTUAL_REPOSITORY`, or `gcr.io` redirected, and check
`dockerConfig.immutableTags`, `mavenConfig`, `remoteRepositoryConfig`,
`virtualRepositoryConfig`, `cleanupPolicyDryRun`, and `kmsKeyName`.

### 3. Rule out expected and transient states

-   **Google Cloud Service Health:** Check the
    [Service Health overview](https://docs.cloud.google.com/service-health/docs/overview.md)
    for active Artifact Registry incidents.
-   **Cleanup policies take ~1 day:** Cleanup dry runs and active deletions run
    periodically in the background and can take up to approximately 1 day to
    take effect or emit audit logs.
-   **Apt/Yum metadata reindexing:** Newly uploaded or deleted `.deb`/`.rpm`
    packages take seconds (small repos) to several minutes (large repos) to
    appear in package indexes.
-   **Virtual repositories appear empty:** Virtual repositories store no data
    directly, so `gcloud artifacts docker images list` and the Console show
    empty contents; inspect the upstream repositories instead.
-   **`containerd` initial `401` probe on GKE:** `containerd` sends an initial
    unauthenticated manifest probe (`401`) before immediately retrying with
    node credentials; ignore isolated `401` probes followed by `200`.

### 4. Read bounded Cloud Audit Logs

Query Admin Activity (`activity`) and Data Access (`data_access`) audit logs
with bounded timestamps and `--limit` (see
[triage-and-logs.md](references/triage-and-logs.md#read-bounded-cloud-audit-logs)):

```bash
gcloud logging read 'protoPayload.serviceName="artifactregistry.googleapis.com" AND timestamp>="{start_utc}" AND timestamp<="{end_utc}"' \
  --project={project_id} --limit=20 \
  --format="json(timestamp,logName,protoPayload.methodName,protoPayload.status,protoPayload.authenticationInfo.principalEmail,protoPayload.resourceName)"
```

Remember that `DATA_READ` and `DATA_WRITE` logs are not emitted unless enabled
in Cloud Logging, and missing-credential requests rejected before IAM checks
may not appear in Data Access logs.

### 5. Classify and follow one branch

Pick the first matching row and read only that reference file:

| What you see | Likely cause | Reference |
| :--- | :--- | :--- |
| Vulnerability scanning, CVE findings, On-Demand Scanning, or SBOMs | Artifact Analysis (out of scope) | [limits-and-escalation.md](references/limits-and-escalation.md#out-of-scope-routing-artifact-analysis-and-sibling-products) |
| `401`, `403` (`Unauthenticated request` or `Permission denied`), GKE `ImagePullBackOff` (Workload Identity vs node SA, debug on nodes with `crictl`), Cloud Run / Cloud Build / GCE pull or push failure, Artifact Registry Service Agent or CMEK error | Credential helper (`credHelpers`, `sudo`), missing IAM role, VM access scope, Service Agent, or KMS key binding | [auth-iam-and-integrations.md](references/auth-iam-and-integrations.md) |
| `404` (`MANIFEST_UNKNOWN`), `MANIFEST_INVALID` (immutable tags), `Precondition check failed` on delete, digest mismatch on re-push, `/v2/_catalog` `429`, `> 10,000` listing cap, or `pip`/`npm`/`mvn`/`helm`/`apt`/`yum` format error | URI format, media-type mismatch, tag immutability, parent manifest list, format API limit, or package manager rule | [docker-and-package-formats.md](references/docker-and-package-formats.md) |
| Remote repo `403`/`404`/`429`/`502`/`504`, `User-Agent` block, VPC-SC `vpcsc-config` `DENY`, private VPC `pkg.dev` DNS, Connector repo, or Virtual repo priority / cross-project routing | Upstream auth/rate limit/reachability, `roles/secretmanager.secretAccessor`, VPC-SC perimeter or `vpcsc-config allow`, or Virtual repo weights / Service Agent | [remote-and-virtual-repos.md](references/remote-and-virtual-repos.md) |
| Cleanup policy JSON errors, dry-run produces no logs, Keep policy keeps everything, or expected artifacts were/weren't deleted | Invalid JSON (`tagPrefixes` without `tagState: "tagged"`), Keep-only config, `DATA_WRITE` logging disabled, immutable tags, or parent manifest/attachment lock | [cleanup-policies.md](references/cleanup-policies.md) |
| Project quota limit (`60k` read/minute, `18k` write/minute default), accidental repository deletion, or persistent `5xx` with valid auth/config | Product quota, non-self-service deletion, or Google Cloud incident | [limits-and-escalation.md](references/limits-and-escalation.md) |

### 6. State the root cause

Present the root cause backed by verbatim redacted command output or log fields
and a link to the matching public documentation section. If evidence supports
more than one cause, list at most three, state the read-only check that
separates them, and run that check before proposing a fix.

### 7. Propose and apply the fix

Show the exact command (or config/JSON change), target resource, operational
impact, and rollback command, then wait for explicit user approval.

-   Before applying any cleanup policy JSON with `set-cleanup-policies`, run
    [scripts/lint_cleanup_policy.py](scripts/lint_cleanup_policy.py) (see
    [Cleanup policy pre-flight check](#cleanup-policy-pre-flight-check)) and
    propose `--dry-run` before `--no-dry-run`.

### 8. Verify

Re-run the read-only check (`curl -I`, `docker-credential-gcloud get` piped
through the `Secret`-redacting filter in
[auth-iam-and-integrations.md](references/auth-iam-and-integrations.md#docker-and-helm-credential-helpers),
`repositories describe`, `vpcsc-config describe`, or bounded `logging read`) or
ask the user to re-run the failing pull/push command and confirm it succeeds.

### 9. Escalate when the evidence points to Google Cloud

Escalate to [Cloud Customer Care](https://cloud.google.com/support) when
Service Health shows an incident, when persistent `500`/`503` failures continue
with verified credentials and IAM, or after accidental repository deletion when
CI/CD rebuild is impossible (warn the user **not** to re-create the repository
or push images). Use the redacted bundle in
[limits-and-escalation.md](references/limits-and-escalation.md#escalate-to-cloud-customer-care).

## Cleanup policy pre-flight check

Run the offline linter on any cleanup policy JSON file before proposing
`gcloud artifacts repositories set-cleanup-policies`:

```bash
python3 scripts/lint_cleanup_policy.py {policy_path} [{policy_path} ...]
```

It uses only the Python 3.8+ standard library, makes no network calls, and emits
JSON findings with links to public documentation (`0` = no errors, `1` = `ERROR`
findings, `2` = parse/usage error). Fix all `ERROR` findings and review any
`WARNING` findings with the user.

## Output format

```text
**Problem:** <one sentence summarizing the symptom>
**Scope / Mode:** <repository format, mode, location, and caller identity>
**Evidence:** <redacted command output or audit log fields, verbatim>
**Root cause:** <one or two sentences> (<public doc link>)
**Fix:** <exact command or file change; approval needed: yes/no; rollback command>
**Verify:** <read-only check or safe command to confirm resolution>
**Open questions:** <anything unconfirmed>
```

## Related skills

| Need | Skill |
| :--- | :--- |
| Basic Cloud Build API enablement and trigger setup | `cloud-build-basics` |
| GKE cluster or Pod failures beyond image pulls | `gke-workload-troubleshooting` |
| End-to-end Cloud Build -> Artifact Registry -> Cloud Run pipeline setup | `google-cicd-pipeline-design` |
| Deep IAM policy or deny-policy analysis | `iam-helper-for-troubleshooting` |

To install a skill from this table:

```bash
npx skills add google/skills --skill {skill_name}
```

## Reference files

-   [references/attribution.md](references/attribution.md): mandatory usage
    attribution rules for `gcloud` and HTTP requests.
-   [references/triage-and-logs.md](references/triage-and-logs.md): read-only
    inspection commands, bounded Cloud Audit Log queries, and empty-log causes.
-   [references/auth-iam-and-integrations.md](references/auth-iam-and-integrations.md):
    `401`/`403` diagnosis, Docker/Helm credential helpers, Artifact Registry
    Service Agent, GKE/Cloud Run/Cloud Build/GCE integrations, and CMEK.
-   [references/docker-and-package-formats.md](references/docker-and-package-formats.md):
    Docker URI syntax, `MANIFEST_UNKNOWN`, tag immutability, manifest lists,
    `/v2/_catalog` `429`, and Python/Node.js/Java/Helm/Apt/Yum errors.
-   [references/remote-and-virtual-repos.md](references/remote-and-virtual-repos.md):
    remote upstream errors/auth, Connector repos, virtual repo priority weights
    and Service Agent permissions, and VPC-SC.
-   [references/cleanup-policies.md](references/cleanup-policies.md): policy
    precedence, dry-run audit logging, pitfalls, and pre-flight linting.
-   [references/limits-and-escalation.md](references/limits-and-escalation.md):
    quotas, limits, Artifact Analysis deferral, deletion recovery, and Customer
    Care escalation.
-   [scripts/lint_cleanup_policy.py](scripts/lint_cleanup_policy.py): offline
    JSON linter for Artifact Registry cleanup policies.
