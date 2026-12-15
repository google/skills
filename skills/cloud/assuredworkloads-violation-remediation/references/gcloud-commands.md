# gcloud commands

Every operation this skill uses, written once. Run each one with the user's
own Google Cloud CLI and credentials. What the response fields mean is in
[reading-violations.md](reading-violations.md).

## Contents

- [How to run a command](#how-to-run-a-command): Lines 19-43
- [Setup](#setup): Lines 45-72
- [Violations](#violations): Lines 74-188
- [Organization policy](#organization-policy): Lines 190-239
- [Compliance Manager](#compliance-manager): Lines 241-252
- [Impact analysis](#impact-analysis): Lines 254-319
- [Resources](#resources): Lines 321-364
- [REST calls](#rest-calls): Lines 366-396
- [Errors](#errors): Lines 398-411

## How to run a command

Every entry below shows only the `gcloud` command. When you run it, always add
these flags:

Flag            | Why
--------------- | ---------------------------------------------------------
`--format=json` | Machine-readable output. The scripts in `scripts/` read it
`--quiet`       | gcloud never stops to ask a question. Without it, gcloud can offer to enable an API, which is a write nobody agreed to

Rules for every command:

- **No write before the user's yes.** Every entry marked **(write)** is gated
  by the Mandatory Consent Gate in SKILL.md. Sending a write "to see whether
  it works" is a write.
- Write every long flag with `=` (`--organization=123`, never
  `--organization 123`).
- **Do not wait more than about 3 minutes for one read.** If it has not
  returned, stop it, mark that signal `UNKNOWN`, say why in the report, and
  carry on. Do not retry the same read in a loop.
- Do not run `--help`, `gcloud info` or `gcloud config list` to explore. The
  entries below are enough. Run `gcloud auth list` once only when a call
  fails with an authentication error.
- `{project_id}` in `--project` must be a project ID, not a number. Turn a
  number into an ID with `project.get` first.

## Setup

### `auth.check`

```bash
gcloud auth list --filter=status:ACTIVE --format="value(account)"
```

Empty output, or `ERROR: (gcloud...) You do not currently have an active
account selected`, means the user is not signed in. Ask them to run
`gcloud auth login` and `gcloud auth application-default login` themselves
(both open a browser), then retry the read.

### `services.list_enabled`

```bash
gcloud services list --enabled --project={project_id}
```

### `services.enable`, `services.disable` (Tier M, write)

```bash
gcloud services enable {service} --project={project_id}
gcloud services disable {service} --project={project_id}
```

Enabling an API is a change to the user's project. Ask first, naming the
project, the API and the undo (`services.disable`).

## Violations

There are two views of the same Assured Workloads API, chosen with `--view`:

View | `--view` value | Workload in the name
:--- | :--- | :---
Assured Workloads monitoring (workload violations) | `assured-workloads` (the default when `--view` is left out) | The real workload ID
Data Boundary monitoring (Data Boundary violations) | `data-boundary` | A literal `-`

Without `--view=data-boundary` a Data Boundary violation reads as not-found
(`Workload: - not found`). That does not mean it does not exist.

If gcloud answers `unrecognized arguments: --view`, the installed Google Cloud
CLI is too old for Data Boundary monitoring. Ask the user to run
`gcloud components update` (or update through their package manager) and try
again. Do not fall back to other tools or endpoints.

### `violation.get` (workload violation)

```bash
gcloud assured workloads violations describe organizations/{org_id}/locations/{location}/workloads/{workload_id}/violations/{violation_id}
```

Takes the full resource name, not separate flags.

### `violation.get_db` (Data Boundary violation)

```bash
gcloud assured workloads violations describe organizations/{org_id}/locations/{location}/workloads/-/violations/{violation_id} --view=data-boundary
```

This is the only read that returns `remediationMarkdown`.

### `violation.list` (workload violations)

```bash
gcloud assured workloads violations list --organization={org_id} --location={location} --workload={workload_id} --limit=1000
```

gcloud applies `--filter` after the results come back, so keep `--limit` set
and filter the saved output with `scripts/violations.py`.

### `violation.list_db` (Data Boundary violations)

```bash
gcloud assured workloads violations list --organization={org_id} --location={location} --workload=- --view=data-boundary --limit=1000
```

The list leaves out `remediationMarkdown`, and its names leave out
`workloads/-/` (`scripts/violations.py` adds it back). Read each violation you
need with `violation.get_db` for its fix text.

### `workloads.list`

```bash
gcloud assured workloads list --organization={org_id} --location={location}
```

Finds a workload ID in a known location, or as part of `violation.find`.

### `violation.find` (no location given)

Run the script; it searches every applicable region, a few at a time, and
stops at the first hit:

```bash
python3 scripts/find_violation.py --organization={org_id} --violation={violation_id}
```

Add `--workload={workload_id}` if the user gave one, or
`--view=assured-workloads` if they said it is not Data Boundary. The script
runs read-only `gcloud` commands with `--format=json --quiet`, never through
a shell, waits at most 180 seconds per read, and writes nothing to disk. It
reads Data Boundary monitoring (`--view=data-boundary`, workload `-`) in every
Data Boundary region first, then workload violations in every Assured
Workloads region; without a workload ID it lists the workloads first. It
holds the only copy of the supported region lists. The published list is
[Assured Workloads locations](https://docs.cloud.google.com/assured-workloads/docs/locations.md.txt);
let the API be the authority when they disagree.

**Reading the result** (one JSON object):

Field | Meaning | Do this
:--- | :--- | :---
`found` | The view, location, workload and full name of the hit | Use that region and view from then on. `violation` holds the violation as read
`notFound` | Regions that answered `NOT_FOUND`: clean misses | Nothing
`unchecked` | Reads that failed any other way (permission denied, timeout, connection error), with the error | **Not** a miss. List these regions as unchecked; the violation may be in one of them
`dataBoundary: "unavailable"` | The installed gcloud rejected `--view`, so Data Boundary was not read | Ask the user to run `gcloud components update`, then run the script again
`tooManyWorkloads` | More than 50 workloads; the search stopped before reading any | Ask for the workload or the location

Report "not found in any region" only when `found` is null, `unchecked` is
empty and `dataBoundary` is not `unavailable`.

Fourteen Assured Workloads regions have no Data Boundary monitoring. A Data
Boundary violation can never be found there, so a valid region can still
return not-found.

### `violation.acknowledge` (Tier A, write)

```bash
# Workload violation
gcloud assured workloads violations acknowledge organizations/{org_id}/locations/{location}/workloads/{workload_id}/violations/{violation_id} --comment="{justification}"
# Data Boundary violation
gcloud assured workloads violations acknowledge organizations/{org_id}/locations/{location}/workloads/-/violations/{violation_id} --comment="{justification}" --view=data-boundary
```

To acknowledge a policy violation **and all its current resource
violations** in one call, use **`gcloud beta`** with
`--acknowledge-type=EXISTING_CHILD_RESOURCE_VIOLATIONS`:

```bash
gcloud beta assured workloads violations acknowledge organizations/{org_id}/locations/{location}/workloads/{workload_id}/violations/{violation_id} --comment="{justification}" --acknowledge-type=EXISTING_CHILD_RESOURCE_VIOLATIONS
```

Always use `gcloud beta` when passing `--acknowledge-type`: GA `gcloud` silently
drops `--acknowledge-type` and leaves child resource violations unacknowledged.
If `gcloud beta` is unavailable, acknowledge each violation individually on GA.
It works only on a policy violation and covers the children that exist at the
moment of the call.

Never send `--view=data-boundary` on a workload violation, and never leave it
off on a Data Boundary violation: either way the call returns not-found and
nothing is acknowledged.

## Organization policy

The scope flag must match `nonCompliantOrgPolicy` on the violation:

`nonCompliantOrgPolicy` starts with | Flag
:--- | :---
`organizations/123/policies/...` | `--organization=123`
`folders/456/policies/...` | `--folder=456`
`projects/my-proj/policies/...` | `--project=my-proj`

### `policy.get`

```bash
gcloud org-policies describe {constraint} --folder={folder_id}
```

Not-found means no policy is set at that scope. Carries the `etag`.

### `policy.get_effective`

```bash
gcloud org-policies describe {constraint} --folder={folder_id} --effective
```

No `etag`. Never the write target.

### `policy.set` (Tier M, write)

Write only `name` and `spec` (including the `etag` from `policy.get`) to a file
— **omit `dryRunSpec`** — then:

```bash
gcloud org-policies set-policy policy.json
```

It creates the policy if none is set at that scope, and otherwise replaces only
its `spec`, leaving any existing `dryRunSpec` untouched on the server. Do not
include `dryRunSpec` without `--update-mask` (the server rejects it with
`INVALID_ARGUMENT`), and do not pass `--update-mask=*` (it overwrites or clears
`dryRunSpec`). The policy `name` inside the file decides the scope, so no scope
flag is needed.

### `constraint.get`

Custom constraints (`custom.*`):

```bash
gcloud org-policies describe-custom-constraint custom.{name} --organization={org_id}
```

Built-in constraints have no single `gcloud` read. Use the REST call in
[REST calls](#rest-calls).

## Compliance Manager

### `deployments.list` (Data Boundary)

```bash
gcloud compliance-manager cloud-control-deployments list --organization={org_id} --location={location}
```

`{location}` is the **violation's region** first (for example `us`): Data
Boundary controls are deployed there. If that returns none for the resource,
try `global`. Used only to pick a destination for a resource fix
([resource-violations.md](resource-violations.md)).

## Impact analysis

### `project.get` and `project.ancestors`

Violations give only the project **number** (`parentProjectNumber`). One asset
search returns the project ID, its folders and its organization:

```bash
gcloud asset search-all-resources --scope=projects/{project_number} --asset-types=cloudresourcemanager.googleapis.com/Project --format="json(name,additionalAttributes.projectId,folders,organization,parentFullResourceName)"
```

Read `additionalAttributes.projectId` for the ID, and `folders` plus
`organization` for the ancestry. If it returns nothing, fall back to:

```bash
gcloud projects describe {project_number}
gcloud projects get-ancestors {project_id}
```

If both fail, the `logName` of any audit log entry you already read
(`projects/{project_id}/logs/...`) also gives the ID. Say if you could not get
the ID or the ancestry; do not guess either from other names.

### `folder.get`

```bash
gcloud resource-manager folders describe {folder_id}
```

Read `parent`. Repeat until you reach the scope you need or the organization.

### `project.audit_config`

```bash
gcloud projects get-iam-policy {project_id}
```

Read `auditConfigs`. If it fails, Data Access logging is `UNKNOWN`; say so and
do not retry.

### `logs.read`

```bash
gcloud logging read '{filter}' --project={project_id} --freshness=90d --limit=50
```

Use `--folder={folder_id}` or `--organization={org_id}` instead of
`--project` to read at that scope. If you only have the project number, use
`--resource-names=projects/{project_number}` and match the log with
`logName:"cloudaudit.googleapis.com%2Factivity"` rather than a `logName=` that
names the project. Use `--freshness` instead of quoted `timestamp>=` clauses
where you can; quoting is a common source of filter parse errors. A 400-day
search can take minutes, so search 90 days first and widen only if that finds
nothing.

### `assets.search`

```bash
gcloud asset search-all-resources --scope=projects/{project_id} --query="{query}"
```

### `assets.who_has_access`

```bash
gcloud asset analyze-iam-policy --organization={org_id} --full-resource-name="{full_resource_name}"
```

## Resources

### `resource.get`

The service's own describe command, for example
`gcloud storage buckets describe gs://{bucket}`. For a bucket, this one read
also answers what can block a delete or a move: `retention_policy` (locked or
not), `versioning_enabled`, `soft_delete_policy`, `default_kms_key` and
`labels`. `gcloud storage` leaves a field out when it is not set, so a missing
`retention_policy` means no retention policy, not "unknown".

If the service has no `gcloud` command group (Document AI, for example), use
the REST read in [REST calls](#rest-calls).

### `resource.can_update`

Look up the service's `patch` or `update` method in its public API reference
and check whether the field you need is updatable (it is listed in
`updateMask`, or the reference does not mark it immutable or output-only).

### `storage.size`

```bash
gcloud storage du gs://{bucket} --summarize
```

### Writes on resources (Tier M, write)

```bash
# storage.bucket_create
gcloud storage buckets create gs://{new_bucket} --location={location} --project={project_id}
# storage.copy
gcloud storage rsync gs://{old_bucket} gs://{new_bucket} --recursive
# pubsub.topic_update
gcloud pubsub topics update {topic} --message-storage-policy-allowed-regions={region} --project={project_id}
# logging.sink_update
gcloud logging sinks update {sink} {destination} --project={project_id}
# logging.bucket_create
gcloud logging buckets create {bucket} --location={location} --retention-days={days} --project={project_id}
```

Copy settings from the old resource that the new one needs (storage class,
uniform access, retention, labels). For very large buckets, Storage Transfer
Service is the right tool rather than `rsync`.

## REST calls

Use REST only where `gcloud` has no command. Send the user's own token and
name the project that pays for the call:

```bash
curl -s -X {method} \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "X-Goog-User-Project: {project_id}" \
  -H "Content-Type: application/json" \
  "{url}"
```

Use case | Call
:--- | :---
Built-in `constraint.get` | `GET https://orgpolicy.googleapis.com/v2/{parent}/constraints?pageSize=1000`, then keep the entry whose `name` ends in `/constraints/{constraint}`
`resource.get` for a service with no `gcloud` group | `GET https://{location}-{service}.googleapis.com/v1/{resource_path}`, where `{resource_path}` is the resource name without the `//{service}.googleapis.com/` prefix and `{location}` comes from the resource name, not the violation (for example `https://us-documentai.googleapis.com/v1/projects/p/locations/us/processors/x`)

**Paging.** List methods return at most `pageSize` items and a
`nextPageToken`. Repeat with `pageToken=` until there is no token. For
violation lists through gcloud, `--limit=1000` pages for you. Save every list
output (and every REST page) to a file and pass the files to
`scripts/violations.py`; from a REST page read only `nextPageToken` yourself.
Never print a page into the conversation. If paging would take longer
than the read limit (a region can hold thousands of Data Boundary
violations), stop, work from what you have, and give counts as "at least N,
from the first M violations listed".

Optional: if the user's agent already has a public Google Cloud MCP server
configured, it can make the same reads. The commands above remain the
reference.

## Errors

Error in the output | Meaning | Do this
:--- | :--- | :---
`You do not currently have an active account selected`, `Reauthentication required`, or `invalid_grant` | gcloud is not signed in, or the session expired | Ask the user to run `gcloud auth login` and `gcloud auth application-default login`, then retry
`PERMISSION_DENIED` that names a permission | Missing IAM role | Name the permission and the role that grants it, then stop
`SERVICE_DISABLED`, or `API ... has not been used in project ... or it is disabled` | An API is off on the user's project | Name the API and project, offer `services.enable` and wait for a yes
`NOT_FOUND: Workload: - not found` | A Data Boundary violation read without `--view=data-boundary` | Use `violation.get_db`
`unrecognized arguments: --view` | The Google Cloud CLI is too old | Ask the user to run `gcloud components update`, then retry
`Invalid choice` | That gcloud command does not exist | Check the entry above
`Would you like to enable and retry` | A command ran without `--quiet` | Answer no, rerun with `--quiet`, report the disabled API
`--project` rejects a number | Commands need the project ID | Run `project.get`
`ABORTED` on `set-policy` | Stale `etag`: someone else changed the policy | Re-read, re-plan, ask again
DNS or connection error on a regional endpoint | Wrong location, or no network | Check the location against the lists in `scripts/find_violation.py`. Do not report the violation as missing
