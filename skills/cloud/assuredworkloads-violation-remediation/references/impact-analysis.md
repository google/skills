# Impact analysis

Work out what a change will affect before asking for consent. Scale the effort
to the risk: a boolean flip at project scope does not need a full survey; a
key destruction does. Commands are in [gcloud-commands.md](gcloud-commands.md).
If one read does not return within about 3 minutes, stop it and mark that
signal `UNKNOWN`.

## Contents

- [The three answers](#the-three-answers): Lines 20-32
- [How much to do](#how-much-to-do): Lines 34-42
- [Related violations](#related-violations): Lines 44-80
- [Audit history on the resource](#audit-history-on-the-resource): Lines 82-115
- [Who changed the policy](#who-changed-the-policy): Lines 117-171
- [Other signals](#other-signals): Lines 173-185
- [Two checks that stop a proposal](#two-checks-that-stop-a-proposal): Lines 187-201
- [Contradictory controls](#contradictory-controls): Lines 203-209

## The three answers

Every signal returns one of these. **`IDLE` and `UNKNOWN` must never be
merged**: that is how someone is told a bucket is unused when nobody could
see.

| Answer | Means |
| :--- | :--- |
| `ACTIVE` | In use. We saw it |
| `IDLE` | Not in use, and we could see clearly enough to say so |
| `UNKNOWN` | We could not look: missing permission, logging off, or result truncated |

Any `UNKNOWN` on a signal that matters goes in the proposal, before the ask.

## How much to do

| Situation | Signals to run |
| :--- | :--- |
| Reversible policy change, project scope | Related violations, who changed the policy |
| Reversible policy change, folder or organization scope | Add dependents (resources in a region being removed) and compensating controls |
| Resource change in place | Dependents, usage |
| Resource replacement and migration | All of them; size matters most. For Data Boundary violations, the destination check in [resource-violations.md](resource-violations.md) is mandatory |
| Anything irreversible | All of them, and refuse if the key ones come back `UNKNOWN` |

## Related violations

Never look at a violation alone. Save every page of the list to a file
(`violation.list` or `violation.list_db`), then let the script filter it:

```bash
python3 scripts/violations.py children --parent {violation_id} page1.json [page2.json ...]
python3 scripts/violations.py siblings --violation {violation_id} page1.json ...
python3 scripts/violations.py same-policy --constraint {constraint} --exclude {violation_id} page1.json ...
```

It merges pages, adds the `workloads/-/` that Data Boundary list names leave
out, skips resolved and accepted violations, and counts by resource type. It
prints JSON and exits 1 on unreadable input. If you cannot run Python, filter
the list by hand the same way.

**Policy violation → its children.** `childResourceViolationCount` gives the
headline number (resolved children included; 0 means none). The `children`
command names the open ones. Say precisely: fixing the policy stops new
breakage; it does not fix the resources already broken.

**Overrides below this scope.** If the policy is on a folder or the
organization, a folder or project underneath can set its own policy for the
same constraint, and fixing the parent does not reach it. Run `same-policy`,
then keep only results whose scope is **inside** this one (`project.ancestors`
for a project; `folder.get` up the chain for a folder). Name each as **not
covered by this fix**, with its child count. Each needs its own proposal and
consent.

**Resource violation → parent and siblings.** Read the parent, then run
`siblings`. What it changes:

| What you find | What it changes |
| :--- | :--- |
| Parent still unresolved | Fixing this resource is temporary; new ones will keep appearing. Recommend the policy fix |
| Many siblings | Systemic. One plan for all, not forty fixes |
| No parent, no siblings | A genuine one-off. Fix it |

## Audit history on the resource

Ordinary Cloud Audit Logs on the resource, answering: **when was it last used,
how often, and by whom.** That is what makes a delete or a migration safe to
recommend. Data Boundary violations have no `auditLogLink`, so always build
the queries; on workload violations the link is scoped to the violation only,
so run these too.

**Check Data Access logging first** with `project.audit_config`. No
`auditConfigs` entry for the service means Data Access logging is off: every
Data Access signal is then `UNKNOWN`, not `IDLE`. If the read fails, that is
`UNKNOWN` too.

**Admin Activity** (always on): `logs.read`, last 90 days, at most 50 entries:

```text
logName="projects/{project_id}/logs/cloudaudit.googleapis.com%2Factivity"
AND protoPayload.resourceName:"{resource_name}"
```

**Data Access** (only if enabled): same, last 30 days, with
`cloudaudit.googleapis.com%2Fdata_access`.

Blind spots, where an empty result is not evidence:

- **Creates are logged on the parent** (`.../locations/us`). If no create is
  found, search by `protoPayload.serviceName` and
  `protoPayload.methodName:"Create"`.
- **A folder's logs do not include its projects' logs.** Read the project.
- **Quoted timestamps** often fail to parse; use `--freshness`.

Report, with dates and counts: **last touched**, **how often** (per week),
**how many distinct callers**, and **human or service account** (service
accounts mean automation to find and update first).

## Who changed the policy

For policy violations, find **who** changed the policy and **what** each person
changed, so the user can check with them before undoing their work. **Never
guess an owner from a folder, project or resource name.**

1.  **Scope** from `nonCompliantOrgPolicy`: `folders/123`, `projects/my-proj`,
    or `organizations/456`. A project **number** must be turned into an ID
    with `project.get` first.
2.  **Read the Admin Activity log** at that scope, at most 20 entries. Search
    from one day before the violation's `beginTime` to one hour after first;
    widen to 90 days, then 400 days, only if that finds nothing (a 400-day
    search can take minutes). The filter matches both the Organization Policy
    API and the older Resource Manager API, and `CreatePolicy` (which logs the
    parent scope):

    ```text
    logName:"cloudaudit.googleapis.com%2Factivity"
    AND ((protoPayload.serviceName="orgpolicy.googleapis.com"
          AND (protoPayload.resourceName:"/policies/{constraint}"
            OR protoPayload.request.policy.name:"/policies/{constraint}"))
      OR (protoPayload.serviceName="cloudresourcemanager.googleapis.com"
          AND protoPayload.methodName:"SetOrgPolicy"
          AND protoPayload.request.policy.constraint:"{constraint}"))
    ```

3.  **Let the script read the entries.** Save them to a file and run:

    ```bash
    python3 scripts/policy_history.py --scope {scope} --constraint {constraint} entries.json [--previous earlier.json]
    ```

    Pass `--scope` twice for a project (`projects/{project_id}` and
    `projects/{project_number}`). It keeps only entries for exactly this
    policy, reads both log formats, and lists each change oldest first with
    values added and removed. If the oldest change shows
    `"previous": "unknown"`, run the query once more ending where the first
    window starts (at most 1 entry, last 90 days first) and pass it as
    `--previous`. `"no earlier change in the searched window"` is a finding;
    `"none: the policy was created here"` needs no extra query. Without the
    script, compare each entry's `protoPayload.request.policy.spec.rules` (or
    `listPolicy` / `booleanPolicy` on `SetOrgPolicy`; `"allValues": "ALLOW"`
    is the older `allowAll`) with the one before it.
4.  **The entry closest to `beginTime` is usually the cause**; say so.
5.  **Nothing on this scope?** If the effective policy differs from the
    direct one, the change was on a parent: run the same query there.

| Result | What to say |
| :--- | :--- |
| Entries found | Each person, the date, the values they added or removed |
| None in 400 days, logs readable | "No policy changes on this scope in the last 400 days." Then check the parent |
| Change older than 400 days | Admin Activity logs are kept for 400 days |
| `PERMISSION_DENIED` | `UNKNOWN`, not "nobody". Name `roles/logging.viewer` |

Next to every value you propose to remove, name who added it and when.

## Other signals

| Signal | How | Notes |
| :--- | :--- | :--- |
| Usage | Cloud Monitoring metrics (requests, operations, connections) | Usually the best liveness signal; on by default |
| Dependents | `assets.search` with the resource name, project first; `assets.who_has_access` | The weakest signal: it finds things that **mention** the name, not a dependency graph. Say so |
| Recoverability | Versioning, soft delete and retention (Cloud Storage); time travel and snapshots (BigQuery); backups and point-in-time recovery (Cloud SQL, Spanner); scheduled destroy duration (Cloud KMS); snapshots and machine images (Compute Engine) | Deterministic. Weight it highest |
| Size | Object count and bytes | Decides whether a migration is a command or a project |
| Compensating controls | Effective policy, VPC Service Controls perimeter, IAP, Cloud Armor, CMEK | Lowers real risk; helps the user judge urgency |

Cap asset searches at 1,000 rows. If you hit the cap, say the result is
partial and mark the signal `UNKNOWN`. Start narrow: project, then folder,
then organization.

## Two checks that stop a proposal

These are the only places where an `UNKNOWN` stops the proposal instead of
becoming a caveat.

**Key destruction.** Destroying a Cloud KMS key makes everything encrypted
with it, backups included, permanently unreadable. Enumerate what the key
protects first. **If you cannot, refuse and say why.** Mention the scheduled
destroy window: inside it, a destroy is still recoverable.

**Locking someone out.** Before revoking access or enforcing a policy such as
`compute.requireOsLogin` or `iam.disableServiceAccountKeyCreation`, confirm
another way in survives (OS Login access, an alternative identity, a
break-glass account). This matters more under Assured Workloads, where support
access is already restricted.

## Contradictory controls

A scope can have several frameworks that require opposite things (data in the
EU versus data in the US). Only one control fires, so acting on it alone moves
the data into a breach of the other. If the combined rules leave no compliant
option, **report the conflict and stop**: it is a framework-level
configuration problem that no remediation on this violation can fix.
