# Response templates

Shapes, not scripts: keep the structure, write the words fresh. Never name the
monitoring view to the user ("Data Boundary monitoring", "workload
violation"); it is for your routing only. Use the framework name the user
knows.

## Contents

- [Writing rules](#writing-rules): Lines 17-55
- [Proposal: organization policy](#proposal-organization-policy): Lines 57-120
- [Proposal: resource violation](#proposal-resource-violation): Lines 122-193
- [Other replies](#other-replies): Lines 195-220
- [When the user says no](#when-the-user-says-no): Lines 222-231
- [The final report](#the-final-report): Lines 233-289

## Writing rules

These apply to every proposal and every report.

1.  **Open with one sentence that stands alone.** Someone who reads only the
    first line gets the outcome: "The violation is fixed — a non-US region had
    been added to the folder's location policy, and I removed it."
2.  **Plain words before identifiers.** "The folder `prod-folder`", not
    "folder 123456789012"; "the rule controlling which regions resources can
    live in", then `gcp.resourceLocations` once in backticks.
3.  **Full-sentence bullets.** A bold label is fine, but every bullet carries
    a complete explanation: "**The problem:** the folder's list of allowed
    services has 2 services that IL5 doesn't allow", never "**The problem:**
    enforce false". Keep violation IDs and project numbers out of the
    sentences; put them in a `**Reference:**` line.
4.  **No raw JSON in the body.** The exact payload goes last, under its own
    heading.
5.  **Before and after side by side**, as a two-column table or a `diff`.
6.  **Who and when, not just what**: "Added by `someone@example.com` on 8
    September", from the audit log.
7.  **Action items last, as imperatives.** If there is nothing to do, say
    "Nothing further needed."
8.  **Separate what you verified from what you could not check.** Anything
    `UNKNOWN` goes under "What I could not check", never mixed with checked
    items.
9.  **Match the length to the risk.**

| Situation | What to show |
| :--- | :--- |
| Reversible, narrow scope, no dependents found | The fix with its exact commands, one line on scope, the ask |
| Reversible, broad scope or dependents found | The fix, what it affects, how to undo it, the ask |
| Irreversible | The fix, what is lost, what cannot be recovered, the alternative you ruled out, typed confirmation |
| A key check returned `UNKNOWN` | Which check and why, before the ask |

**Short never means leaving out the commands.** Every proposal, even a
one-field flip, ends with the exact commands you will run, filled in with real
values (no placeholders): the policy file with the `etag`, the
`gcloud org-policies set-policy` command, the checks (effective policy and the
violation re-read), and the one-line undo. Never write "as above".

## Proposal: organization policy

| Part | What goes in it |
| :--- | :--- |
| `### What's wrong` | 3 to 5 full-sentence bullets, in order: what the framework requires; which policy is at fault (plain words, constraint in backticks), on which folder, project or organization, and what it is set to now; how long it has been open and whether anyone accepted it; who changed it and when (audit log). Add other open violations on the same policy, and every "Things you must say out loud" item from [org-policy.md](org-policy.md) that applies |
| `### Proposed fix` | One line on what changes and what stays. A `diff` of the policy (etag, then the changed lines; collapse unchanged lists to `... N values, unchanged ...`). The exact commands |
| `### ⚠️ What this will break` or `### ✅ What this will break` | ⚠️ if anything stops working, ✅ if nothing does. A table **Item** → **Impact** naming real resources. Removing an allowed value or adding a denied one blocks new creates; it does not remove existing resources. End with who to check with |
| `**Other frameworks:**` | Only for a Data Boundary violation with two or more `affectedFrameworks`: "This violation affects N frameworks (A, B), but the fix text gives only one set of values, from A. It may not satisfy B. Check with the B owner before applying." |
| `**Undo:**` | One line, including "you'll need the new etag" |
| `**Reference:**` | Violation ID, policy name, region |
| The ask | "**Should I apply this?** Reply "yes" to go ahead." |

### Example

> ### What's wrong
> - FedRAMP High requires Pub/Sub subscriptions not to use Single Message
>   Transforms.
> - The folder `pubsub-test` has the setting that blocks them
>   (`pubsub.managed.disableSubscriptionMessageTransforms`) turned **off**.
> - It has been open since 20 Sep and nobody has accepted it.
> - `alex@example.com` turned the setting off on 20 Sep at 15:27 UTC, and the
>   violation was raised straight after.
>
> ### Proposed fix
> Turn the setting back on. Nothing else changes.
>
> ```diff
>  folders/111122223333/policies/pubsub.managed.disableSubscriptionMessageTransforms
>  etag: COD2v9UGEKjihZEC
>  rules:
> -  enforce: false
> +  enforce: true
> ```
>
> ```bash
> cat > policy.json <<'EOF'
> {"name": "folders/111122223333/policies/pubsub.managed.disableSubscriptionMessageTransforms",
>  "spec": {"etag": "COD2v9UGEKjihZEC", "rules": [{"enforce": true}]}}
> EOF
> gcloud org-policies set-policy policy.json --format=json --quiet
> # Check
> gcloud org-policies describe pubsub.managed.disableSubscriptionMessageTransforms --folder=111122223333 --effective --format=json --quiet
> gcloud assured workloads violations describe organizations/123456789/locations/us/workloads/00-1a2b3c4d/violations/v-123 --format=json --quiet
> ```
>
> ### ✅ What this will break
> | Item | Impact |
> |---|---|
> | Subscriptions in the folder | None use transforms, so nothing is affected. |
> | Subscriptions created later | Can't use Single Message Transforms. |
>
> alex@ turned this off on purpose, so check with them before applying.
>
> **Undo:** set `enforce: false` again, with the new etag.
>
> **Reference:** violation `v-123` · policy
> `folders/111122223333/policies/pubsub.managed.disableSubscriptionMessageTransforms`
> · region `us`
>
> **Should I apply this?** Reply "yes" to go ahead.

When something breaks, the table names it ("Discovery Engine in
`search-app-prod` | Kept, but every call fails") and the reply names everyone
to check with.

## Proposal: resource violation

| Part | What goes in it |
| :--- | :--- |
| One-sentence verdict (bold) | What is wrong, what the fix is, and any blocker |
| `### What's wrong` | 3 to 5 full-sentence bullets: what the framework requires; what the resource is, where, and why that breaks the rule; how long it has been open and whether anyone accepted it; the parent policy and its state in plain words (or that there is none, and why) |
| `### Why it happened` | Who created or last changed the resource and when, and who changed the parent policy, from the audit log. Never a guessed name. If the log was empty or unreadable, say so |
| `### Blocking the fix` | Only if something blocks every fix (suspended, billing disabled, owned by another service): what is blocked and what has to happen first |
| `### Proposed fix` | The rung chosen and why cheaper rungs do not apply. Numbered steps with the exact commands, or the path in steps where the playbook says describe rather than script. End with **Where this plan comes from:** "the control's remediation text", "the control's text, changed because …", or "my own plan: the remediation text is missing" / "my own plan: this category does not match a known pattern" |
| `### ⚠️ What this will break` or `### ✅ What this will break` | Dependents found (by name search only), usage (`ACTIVE`, `IDLE`, `UNKNOWN`, never merged), size, egress cost (link pricing, no numbers), downtime, the window where both exist. End with who to check with |
| `### When it clears` | One line, from [resource-violations.md](resource-violations.md) |
| `### What I could not check` | Only if something is `UNKNOWN` |
| `### Related violations` | Sibling count grouped by type, and an offer to list them. Over 1,000 siblings, the bulk plan replaces the per-resource fix |
| `**Also worth doing:**` | Only if the parent is `UNRESOLVED`: two or three lines on the policy change, that it stops new violations like this but does not fix this one, and "Want me to prepare that change?" Never the full policy here |
| `**Undo:**` | One line, or "Cannot be undone" for a deletion |
| `**Reference:**` | Violation ID, parent violation ID, project number, region |
| The ask | "**Should I go ahead?**" For a deletion, the typed confirmation instead |

### Variant: no resource fix

When no change to the resource can clear it (a system-created `_Required` log
bucket in a disallowed location, or a resource that cannot be moved, changed
or deleted), keep the headings with these changes:

- **Verdict:** no change to the resource can clear it, why, and the two real
  options.
- **`### Proposed fix`:** one line per rung on why it does not apply, then two
  **separate** steps, each with its own consent: (1) accept the violation as
  an exception (Tier A, cannot be undone), with a suggested justification;
  (2) the change that stops new violations like this one (for example a
  default storage location), saying it does not clear this one. If a value it
  needs could not be found, say what is missing instead of picking one.
- **`### When it clears`:** only through the exception.
- **The ask:** which of the two steps the user wants.

### Example: migration

> **Bucket `analytics-raw` is in the US, but this workload requires the EU. A
> bucket can't change location, so the fix is to copy it to a new EU bucket and
> remove the old one — 40 TB, so this is a scheduled migration.**
>
> ### What's wrong
> - The EU Regions and Support framework only allows resources in EU
>   locations.
> - The Cloud Storage bucket `analytics-raw` in project `analytics-prod` is in
>   `us-central1`.
> - It has been open since 2 March and nobody has accepted it.
> - The folder's location policy still allows non-EU locations, which is how
>   the bucket could be created (see "Also worth doing").
>
> ### Proposed fix
> The location can't change in place, and deleting would lose 40 TB.
> 1. Create `analytics-raw-eu` in `europe-west1`.
> 2. Copy 40.2 TB (1.2 million objects) with Storage Transfer Service.
> 3. Compare object counts and sizes on both buckets.
> 4. Repoint the 3 references below.
> 5. Remove the original.
>
> **Where this plan comes from:** the control's text, changed because it says
> delete and a copy keeps the data.
>
> ### ⚠️ What this will break
> | Item | Impact |
> |---|---|
> | Dataflow job `ingest-daily` | Writes to the old name; repoint by step 4 |
> | Usage | `ACTIVE`: 14,000 reads a week by 2 service accounts |
> | Cost | Cross-region egress is chargeable; see Cloud Storage pricing |
> | Window | Both exist until step 5; the original stays non-compliant |
>
> **Undo:** until step 5 nothing is lost — delete `analytics-raw-eu`.
>
> **Should I go ahead** with steps 1–3?

## Other replies

**Irreversible.** Head it "This cannot be undone". Say what is wrong, what
deletion destroys (for a key: every resource it encrypts, backups included,
permanently), what you recommend instead (rotate and re-encrypt), and: "If you
still want to delete it, type the resource name back to me exactly."

**Resource no longer exists.** "This violation is out of date. `records-cold`
no longer exists: describing it returns not found. The violation should clear
on the next scan. There is nothing to fix."

**Service usage, no compliant version.** Say the service is not allowed here
and no setting or region makes it compliant, then the options: delete (with
who uses it, cannot be undone), or accept an exception. Moving the project out
of the Assured Workloads folder is a decision for the compliance team.

**When you have to stop** (for example `remediationType` and `violationType`
disagree on a workload violation): "I am stopping here", what contradicts
what, why you will not pick one, and the raw violation.

**Permission failure.** Quote the error, name the permission, the role that
grants it and the resource it is needed on, and say you will pick up where you
left off.

**Already accepted.** Lead with who acknowledged it, when, and their
justification, then ask whether to revisit it.

## When the user says no

That is a legitimate outcome. Ask why briefly, and route:

| Why | What to do |
| :--- | :--- |
| The resource is needed and the violation is accepted | Offer to acknowledge it with their justification |
| Right fix, wrong time | Leave it. Summarise the plan for later |
| The fix looks wrong | Stop. Capture what they think is wrong. Do not argue |
| They lack the permission | Name the exact role and who grants it |

## The final report

After applying and verifying, use these headings and drop any that are empty:

```text
<One-sentence verdict>

## What was wrong
Two or three plain sentences. No IDs.

## Why it happened
Who changed what, and when, from the audit log. Never a guessed name.

## What changed
Before/after table. The values, not the payload.

## What this affects
What stops working, what keeps working, what still needs attention.

## What I could not check
Only if something came back UNKNOWN.

## What you need to do
Numbered imperatives, or "Nothing further needed."

## Details
IDs, resource names, exact commands, the rollback.
```

> **Fixed.** Someone had widened the folder's location rule to allow a Hong
> Kong region, which broke its FedRAMP High compliance. I removed that one
> region and the violation cleared.
>
> **Why it happened:** `jordan@example.com` edited the rule on 8 September at
> 11:48 UTC; the violation was raised 120 milliseconds later.
>
> | | Allowed regions |
> | :--- | :--- |
> | **Before** | 13 US regions **plus `asia-east2`** |
> | **After** | The same 13 US regions |
>
> **What this affects:** nothing that exists today; none of the folder's 20
> resources were in `asia-east2`. New resources can no longer be created there.
>
> **What you need to do:** nothing further needed.

For a one-field flip, a verdict, a before/after table, one heads-up line and
the undo are enough.

**Verification failed.** Lead with it: "The change did not take effect. Treat
this violation as still open." Say what state things are in, why (for
example an inherited policy overrides it), and what to do next. Never open a
failure report with what you attempted.

**Nothing needed changing.** "No change needed." The policy already matches
the framework; the violation is likely stale, at a different scope, or caused
by a different rule. Say you changed nothing.
