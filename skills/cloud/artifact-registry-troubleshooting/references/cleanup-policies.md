# Cleanup policies and retention troubleshooting

-   [How cleanup policies evaluate](#how-cleanup-policies-evaluate): Lines 11-30
-   [Run the pre-flight cleanup policy linter](#run-the-pre-flight-cleanup-policy-linter): Lines 32-48
-   [Diagnose why policies didn't delete or didn't log](#diagnose-why-policies-didnt-delete-or-didnt-log): Lines 50-64
-   [Inspect, dry-run, apply, and remove policies](#inspect-dry-run-apply-and-remove-policies): Lines 66-101

All mutations require explicit user approval first. Prefix every `gcloud`
command as described in [attribution.md](attribution.md).

## How cleanup policies evaluate

Cleanup policies support three rule types
([Cleanup policy overview](https://docs.cloud.google.com/artifact-registry/docs/repositories/cleanup-policy-overview.md)):

1.  **Delete (`{"type": "Delete"}` + `condition`):** Marks matching artifact
    versions for deletion.
2.  **Conditional keep (`{"type": "Keep"}` + `condition`):** Exempts matching
    artifact versions from deletion.
3.  **Keep most recent versions (`{"type": "Keep"}` + `mostRecentVersions`):**
    Retains the `keepCount` newest versions per matching package.

Evaluation and precedence rules:

-   A **Keep** policy never deletes anything on its own; at least one **Delete**
    policy must also exist for cleanup or dry-run logging to occur.
-   If an artifact version matches **both** a Keep policy and a Delete policy,
    the **Keep** policy wins.
-   If an artifact version matches multiple Delete policies, the Delete policy
    with the **shortest retention period** applies.

## Run the pre-flight cleanup policy linter

Whenever the user supplies a cleanup policy JSON file or asks you to debug or
apply one, run the bundled offline linter before running `gcloud`:

```bash
python3 scripts/lint_cleanup_policy.py {policy_path}
```

It reads only local JSON files, makes zero network calls, and prints JSON
findings linked to the public cleanup policy docs. Exit codes:

-   `0`: No `ERROR` findings (inspect any `WARNING` findings with the user).
-   `1`: One or more `ERROR` findings; fix them before applying the policy.
-   `2`: Usage, file read, or JSON parse error.

Fix all `ERROR` findings before proposing `set-cleanup-policies`.

## Diagnose why policies didn't delete or didn't log

([Configure cleanup policies](https://docs.cloud.google.com/artifact-registry/docs/repositories/cleanup-policy.md)):

| Symptom | Root cause | How to verify & fix |
| :--- | :--- | :--- |
| Zero deletions and zero dry-run audit logs | Only `Keep` policies exist (no `Delete` policy), or `DATA_WRITE` Data Access logs aren't enabled, or `< 24` hours have elapsed | Run `list-cleanup-policies` to confirm at least one `Delete` policy exists, check `cleanupPolicyDryRun` via `repositories describe`, enable `DATA_WRITE` audit logs for `artifactregistry.googleapis.com`, and wait ~1 day for the periodic background job |
| Audit logs exist (`UpdateRepository`), but no `BatchDeleteVersions` entries appear | User lacks `roles/logging.privateLogViewer`, or a log sink exclusion drops `cloudaudit.googleapis.com%2Fdata_access` / `severity=INFO` | Check Data Access audit log query in [triage-and-logs.md](triage-and-logs.md#read-bounded-cloud-audit-logs) and inspect `gcloud logging sinks list` |
| Keep policy kept **all** images instead of just tagged releases | `tagPrefixes` was set with `tagState: "any"` (or without `tagState: "tagged"`) — when `tagState` isn't `tagged`, `tagPrefixes` is ignored and the Keep policy matches everything | Set `"tagState": "tagged"` whenever `tagPrefixes` is used |
| `mostRecentVersions` didn't protect other packages, or kept unexpected ones | `packageNamePrefixes` scopes the `mostRecentVersions` rule to matching package prefixes only; omitting `packageNamePrefixes` applies `keepCount` to every package | Verify `packageNamePrefixes` in `list-cleanup-policies` and add separate rules or adjust prefixes |
| Untagged Docker images weren't deleted | The untagged image is referenced by a parent multi-architecture manifest list or is an OCI attachment (`SubjectDigest`) | Delete the parent manifest list (or wait until a delete policy removes the parent manifest); child manifests and attachments are deleted only after their parent is deleted |
| Tagged images weren't deleted | Repository has **immutable image tags** enabled (`dockerConfig.immutableTags: true`), which blocks deleting tagged versions | Check `repositories describe`; only untagged versions can be deleted while tag immutability is enabled |
| Policy rejected on `set-cleanup-policies` | Exceeded **10 cleanup policies** per repository, invalid duration (`s`/`m`/`h`/`d`), duplicate `name`, or applied to a **virtual** repository | Run `scripts/lint_cleanup_policy.py`; cleanup policies only apply to standard and remote repositories, up to 10 per repository |
| Only some old images were deleted today | Deletions hit the per-repository daily deletion cap or project delete RPM quota (`18,000` RPM) | Wait for subsequent periodic runs; check [limits-and-escalation.md](limits-and-escalation.md) |
| Recently tagged/untagged image was unexpectedly deleted | Cleanup jobs evaluate repository state periodically using asynchronous snapshots; tag edits right before a run may not be reflected immediately | Leave a buffer in `olderThan` or keep rules rather than editing tags right around cleanup runs |

## Inspect, dry-run, apply, and remove policies

Read-only inspection:

```bash
gcloud artifacts repositories list-cleanup-policies {repository} \
  --location={location} --project={project_id}
```

Test safely in dry-run mode (requires `roles/artifactregistry.admin` and
explicit user approval; logs `BatchDeleteVersions` with `validateOnly: true`
once the periodic job runs):

```bash
gcloud artifacts repositories set-cleanup-policies {repository} \
  --location={location} --project={project_id} \
  --policy={policy_file} --dry-run
```

Apply active deletions (only after reviewing dry-run audit logs and receiving
explicit user approval):

```bash
gcloud artifacts repositories set-cleanup-policies {repository} \
  --location={location} --project={project_id} \
  --policy={policy_file} --no-dry-run
```

Remove specific policies by name (undo/rollback requires re-applying the prior
JSON policy file or deleting specific policy names):

```bash
gcloud artifacts repositories delete-cleanup-policies {repository} \
  --policynames={policy_names} \
  --location={location} --project={project_id}
```
