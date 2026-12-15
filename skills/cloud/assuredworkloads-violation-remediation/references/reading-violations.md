# Reading a violation

How to read a violation, get its authoritative fix text, and route it. The
commands are in [gcloud-commands.md](gcloud-commands.md).

## Contents

- [The two views](#the-two-views): Lines 18-32
- [Violation fields](#violation-fields): Lines 34-53
- [Identify](#identify): Lines 55-63
- [Which view](#which-view): Lines 65-105
- [Ground: workload violations](#ground-workload-violations): Lines 107-122
- [Ground: Data Boundary violations](#ground-data-boundary-violations): Lines 124-190
- [Route](#route): Lines 192-216
- [Work out the scope](#work-out-the-scope): Lines 218-233
- [Read the policy](#read-the-policy): Lines 235-252

## The two views

A violation comes from one of two monitoring views of the Assured Workloads
API. They store different data, so most steps have a column for each:

| | Assured Workloads monitoring | Data Boundary monitoring |
| :--- | :--- | :--- |
| What it monitors | An Assured Workloads data boundary implemented using a folder | An Assured Workloads data boundary implemented using frameworks on a folder or project |
| Short name | Workload violation | Data Boundary violation |
| How to read it | `violation.get` | `violation.get_db` (`--view=data-boundary`, workload `-`) |
| Fix text | `remediation.instructions` | `remediationMarkdown` |
| Required values | `remediation.compliantValues` | Not returned: only in `remediationMarkdown` |
| Routing field | `remediation.remediationType` | `violationType` |
| Audit log link | Populated | Always empty |
| Frameworks affected | Not returned (one control package per folder) | `affectedFrameworks` (many frameworks can share a scope) |

## Violation fields

| Field | Workload | Data Boundary | Use |
| :--- | :-: | :-: | :--- |
| `state` | yes | yes | `RESOLVED` means stop |
| `violationType` | yes | yes | `ORG_POLICY` or `RESOURCE`. The routing field for Data Boundary |
| `remediation.instructions` | yes | no | The authored fix |
| `remediation.compliantValues` | yes | no | The required values. Build the fix from these |
| `remediation.remediationType` | yes | no | The routing field for workload violations |
| `remediationMarkdown` | no | yes, on `violation.get_db` only | The authored fix, with the real parameter values already filled in |
| `affectedFrameworks` | no | yes | Which frameworks this breaks |
| `exceptionContexts[]` | yes | yes | Someone already accepted this. Lead with it |
| `associatedOrgPolicyViolationId` | yes | yes | Links a resource violation to its parent policy violation |
| `childResourceViolationCount` | yes | yes | Resource violations under this policy violation, **resolved ones included**. Left out when 0. Count open ones from the list |
| `nonCompliantOrgPolicy` | yes | yes | The policy and its scope. See [Work out the scope](#work-out-the-scope) |
| `resourceName`, `resourceType`, `category` | yes | yes | The resource on a resource violation, and the routing field for the resource branch |
| `auditLogLink` | yes | always empty | A starting query, scoped to the violation only |
| `beginTime` / `updateTime` | yes | yes | Staleness |
| `resolveTime` | yes | yes | Can be set on an `UNRESOLVED` violation that resolved and reopened. `state` is the truth |

## Identify

Read the violation, then check three things before going further:

1. **Already resolved?** `state: RESOLVED`: say so and stop.
2. **Already accepted?** If `exceptionContexts[]` is populated, lead with who
   accepted it, when and why, and ask whether they want to revisit that
   before proposing anything.
3. **Which view?** Below.

## Which view

You can usually tell before calling anything:

- A Data Boundary violation name has a literal `-` for the workload:
  `organizations/{org}/locations/{region}/workloads/-/violations/{id}`.
- A Cloud Console link carries the IDs. Assured Workloads monitoring:
  `.../compliance/monitoring/details/{workload_id}/{location}/{violation_id}?...organizationId={org_id}`.
  Data Boundary monitoring:
  `.../compliance/monitoring/preview/violation-details/{location}/{violation_id}?...organizationId={org_id}`
  (no workload in the path). The location in the path counts as the user
  giving it. If a link fits neither shape, ask for the IDs.
- `affectedFrameworks` populated means Data Boundary.

Do not decide on wording alone: some Assured Workloads control packages have
"Data Boundary" in their name (for example "Data Boundary for Impact Level
5"). A name with a real workload ID is a workload violation, whatever the text
says. If you cannot tell, read it as a workload violation first; if that
returns not-found and the region is right, read it with `violation.get_db`.
This is for your own routing: do not explain views to the user.

**Workload ID.** Every workload-violation call names the workload; `-` is
rejected (`Workload: - not found`). If the user has no workload ID but you
have the location, run `workloads.list` and try `violation.get` with each
workload until one returns it (more than 10 workloads: ask instead).

**No violation ID, but a known resource.** Match on `resourceName`:

- **Data Boundary:** if the user knows the region, run `violation.list_db`
  for it and keep the violations whose `resourceName` is the resource. Start
  here when you do not know the view.
- **Workload:** if the user knows the workload, list that workload's
  violations (`violation.list`) and match the same way.

Ask for the violation ID only if the user has neither a workload nor a
region. Never search the whole organization.

**Location.** Violations are stored per region; there is no `global`. If the
location is missing, run `violation.find` (`scripts/find_violation.py`)
across every applicable region. Never guess a default: a single guessed
region that returns not-found reads exactly like "no such violation".

## Ground: workload violations

Everything is on the violation; no second call:

- `remediation.instructions.gcloudInstructions` and `consoleInstructions`
- `remediation.compliantValues` — the values that resolve it
- `remediation.remediationType` — the shape of the fix

**Never tell the user that the product's `remediation.instructions` are wrong,
broken, or disagree with the evaluator.** `gcloudInstructions` sometimes uses a
generic "add the required values to the existing policy" template that appends
values without removing non-compliant ones. Build the proposal from
`compliantValues` and the live policy, and explain why the fix removes values
(every live `allowedValues` entry must sit inside `compliantValues`), without
calling the built-in instructions wrong.

## Ground: Data Boundary violations

`remediationMarkdown` is on the violation when you read it with
`violation.get_db`. It already has the deployed control's real parameter
values, so it is specific to this violation. `compliantValues` and
`remediationType` are empty. A required value comes from `remediationMarkdown`
or the live policy, never from you.

### On an organization policy violation

| You see | What it means |
| :--- | :--- |
| Two parts: "Remediation for organization policy violation" and "Remediation for resource violation" | Use **only the first part**. The second ("Delete the resource ...") is for resource violations |
| `Allowed ...: []` or `Denied ...: []` | That side is **not used** by this control. It does **not** mean "allow nothing". Never write an empty list or `denyAll` because of it |
| `Set the ... constraint to` `true` | Boolean. Set `enforce: true` |
| Value groups such as `in:us-locations` | To decide whether the live policy complies, match location values by meaning (`us-central1` is inside `in:us-locations`). **When you write, use every value exactly as the fix text shows it** — `us-central1` stays `us-central1`, `nam4` stays `nam4`; the checker compares the text. Copy other constraints' values exactly too, prefixes such as `under:` included |
| A `$...$` placeholder such as `under:$TARGET_RESOURCE$` | Not filled in. Never write it literally. `$TARGET_RESOURCE$` means the scope the control is deployed on — take it from `nonCompliantOrgPolicy` (for example `under:folders/123`), say so, and ask the user to confirm. For any other placeholder, ask |

Do not look anywhere else for the values or the control name. Do not call
`deployments.list` on an organization policy violation, and do not name a
cloud control the violation does not show — it only gives framework names, in
`affectedFrameworks`.

**Empty `remediationMarkdown`:** say the fix text is missing and do not
propose values. Show the live policy, explain what the violation is about, and
point the user to the Compliance Manager page in the Cloud Console or to the
framework owner for the required values.

**More than one framework.** If `affectedFrameworks` lists more than one, the
fix text gives only one set of values (from the first matching framework).
Name every framework, say the fix text gives one set of values, and ask before
writing.

**Other Data Boundary violations on the same policy.** Several controls can
check the same policy. Before proposing, run `violation.list_db` and keep every
open violation whose `nonCompliantOrgPolicy` is the same policy
(`scripts/violations.py same-policy`). Read each with `violation.get_db`. The
change must satisfy **all** their fix texts at once: "deny Asia" plus "deny
US" means deny both. If one gives the allow side and another the deny side
(for example allow only US locations, and deny `asia-east2` and `is:global`),
put both in **one rule**:
`{"values": {"allowedValues": [...], "deniedValues": [...]}}`. Check that no
value is on both lists, and say one change clears both. If no value satisfies
all of them (EU only versus US only), **stop**: name both frameworks, explain
the clash, write nothing, and do not offer `denyAll` without saying it blocks
new resources everywhere.

### On a resource violation

- Use only the "Remediation for resource violation" part. The policy part, if
  any, goes in "Also worth doing".
- Its advice is written for every resource type the control checks, so it
  usually says "delete the resource". Treat that as the last rung of the
  ladder, never the first step.
- If the resource part is missing or empty, say so, then build the fix from
  the category, the resource read and the service docs, and label it as your
  own plan. A resource fix needs no values from the text, so missing text
  never stops you.
- `nonCompliantOrgPolicy` on a Data Boundary resource violation is not a
  policy: it is the parent's `{policy}/policies/{control}` or
  `{resourceName}/policies/{control}`. Take the constraint from the parent
  violation, if there is one.

The fix text only knows about the one control that fired. It can say what to
move away from, never where to move to. Whenever a resource fix has a
destination, use "Pick a destination that works" in
[resource-violations.md](resource-violations.md).

## Route

### Workload violations: route on `remediationType`

| `remediation.remediationType` | Branch |
| :--- | :--- |
| `REMEDIATION_BOOLEAN_ORG_POLICY_VIOLATION` | Policy |
| `REMEDIATION_LIST_ALLOWED_VALUES_ORG_POLICY_VIOLATION` | Policy |
| `REMEDIATION_LIST_DENIED_VALUES_ORG_POLICY_VIOLATION` | Policy |
| `REMEDIATION_RESTRICT_CMEK_CRYPTO_KEY_PROJECTS_ORG_POLICY_VIOLATION` | Policy |
| `REMEDIATION_RESOURCE_VIOLATION` | Resource |
| `REMEDIATION_RESOURCE_VIOLATION_NON_CMEK_SERVICES` | Resource (`category` is `Encryption`) |

If `remediationType` is unset, fall back to `violationType`. If both are
unset, a violation with `resourceName` is a resource violation and one without
it is a policy violation; say you inferred it. If both are set and
**disagree**, stop and report it: something upstream is broken, and picking one
hides it.

### Data Boundary violations: route on `violationType`

`ORG_POLICY` goes to the policy branch, `RESOURCE` to the resource branch.
`remediationType` is never populated here; its absence is not an error. Read
the constraint from `nonCompliantOrgPolicy` and the live policy to work out
whether it is boolean, allow-list or deny-list.

## Work out the scope

`nonCompliantOrgPolicy` says exactly where the policy is. Read and write at
that scope, never at the organization from the request:

| `nonCompliantOrgPolicy` starts with | Scope to read and write |
| :--- | :--- |
| `organizations/123/policies/...` | `organizations/123` |
| `folders/456/policies/...` | `folders/456` |
| `projects/my-proj/policies/...` | `projects/my-proj` |
| `//orgpolicy.googleapis.com/folders/456/policies/C/policies/organizations/.../cloudControls/...` (Data Boundary) | `folders/456`, constraint `C`. Drop the prefix and everything after the constraint |

The organization in "fix violation v-123 in organization 123456789" owns the
workload; the policy may be on a folder or project underneath. Reading at the
wrong scope returns not-found, or worse, reads and then modifies a different
policy.

## Read the policy

Read it twice, for two reasons:

- `policy.get` — the direct policy, with the `etag`. This is what you modify.
- `policy.get_effective` — what is in force after inheritance. Reason and
  verify against it. It also **expands value groups**: a direct
  `in:us-central1-locations` comes back as every region and zone it covers,
  so the strings do not match the direct read. Use it to answer "is this
  location permitted", never to build the new policy.

A policy write replaces the whole policy rather than merging. Keep the `etag`
from the direct read and send it back; if someone changed the policy in
between, the write is refused — start over rather than overwriting their
change. Never strip the `etag` to force a write.

`constraint.get` tells you whether a constraint is boolean or list, and
whether it accepts allow-lists, deny-lists, or both.
