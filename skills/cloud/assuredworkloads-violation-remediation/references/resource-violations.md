# Fixing a resource violation

Load this on the resource branch. It holds the ladder, the checks to run
before any fix, the category routing for both views, the per-service traps,
and how to pick a destination that does not trade one violation for another.

## Contents

- [The ladder](#the-ladder): Lines 24-60
- [Before any fix](#before-any-fix): Lines 62-135
- [Categories: workload violations](#categories-workload-violations): Lines 137-145
- [Categories: Data Boundary violations](#categories-data-boundary-violations): Lines 147-159
- [Unknown category](#unknown-category): Lines 161-167
- [Looking things up](#looking-things-up): Lines 169-188
- [Location](#location): Lines 190-231
- [Logging storage location](#logging-storage-location): Lines 233-249
- [Encryption](#encryption): Lines 251-270
- [Service usage](#service-usage): Lines 272-286
- [Setting on the resource](#setting-on-the-resource): Lines 288-299
- [Regulatory setting](#regulatory-setting): Lines 301-309
- [When it clears](#when-it-clears): Lines 311-321
- [Pick a destination that works](#pick-a-destination-that-works): Lines 323-354

## The ladder

The authored remediation for most resource violations is "delete the
resource". Do not open with that. Work down the ladder and stop at the first
rung that works. Read the authored text first (`remediation.instructions` for
workload violations, the resource part of `remediationMarkdown` for Data
Boundary violations) and build the ladder around it.

**First: is it managed as code?** Look at the labels from `resource.get`.
`goog-terraform-provisioned`, `managed-by-cnrm`, or any `managed-by` label
means Terraform or another infrastructure-as-code tool owns it: a manual
change is reverted on the next apply or makes it fail. Propose only the
change in the config (name the field, for example the topic's
`message_storage_policy`). Do not offer a manual command. If the user asks
for one anyway, first warn that it puts the live resource out of step with
the code and state until the config change lands, then give it as a stopgap
to mirror in code. No label is not proof; say you checked labels only.

1.  **Rung 1 — change it in place.** If the non-compliant property is
    mutable, change it (a Pub/Sub message storage policy, a log sink
    destination). Nothing moves and nothing is deleted. Always check first.
2.  **Rung 2 — build a compliant replacement and move the data.** Create the
    new resource compliantly, copy the data, verify the copy, repoint
    dependents, and only then remove the original. Before proposing it, say
    what it costs: how much data (get the size), who reads it (dependents),
    whether cross-region egress is chargeable (link
    [Google Cloud pricing](https://cloud.google.com/pricing), never a
    number), and the window where both exist and the old one stays
    non-compliant. For Data Boundary violations, pick the destination with
    [Pick a destination that works](#pick-a-destination-that-works).
3.  **Rung 3 — delete it.** Only after the user has seen the migration path
    and asked for deletion anyway. Tier D.

**CMEK is special.** Most services cannot add a customer-managed key after
creation, so rung 1 rarely applies. And if the replacement's key project is
itself disallowed, there is a `gcp.restrictCmekCryptoKeyProjects` violation
underneath: fix that first or the replacement fails the same check.

## Before any fix

Run these on every resource violation, in order. Each can change or end the
answer.

1.  **Read the resource from `resourceName` and `resourceType`**, never from
    `description` (on workload violations it names the Assured Workloads
    folder; on Data Boundary violations it is a policy-style path).
2.  **Check it still exists** with `resource.get`:

    | Result | What to say |
    | :--- | :--- |
    | Found | Carry on |
    | `NOT_FOUND` | "This resource no longer exists. The violation should clear on the next scan." Propose nothing |
    | `SERVICE_DISABLED` for the resource's API | Same as `NOT_FOUND`, and say it is an inference |
    | `PERMISSION_DENIED` | `UNKNOWN`. Name the role and stop |

3.  **Read the parent.** Workload resource violations always have one
    (`associatedOrgPolicyViolationId`); read it with `violation.get`. Data
    Boundary resource violations have one only if that field is set; read it
    with `violation.get_db`. If it is empty, say so and skip the table below.
    Controls with no organization policy (regulatory-settings controls, for
    example Looker or Dataplex) never have one. **Fixing the parent never
    clears this violation.**

    | Parent `state` | What to do |
    | :--- | :--- |
    | `UNRESOLVED` | Fix this resource first. **End** the reply with a short "Also worth doing": what to change on the policy, that it stops new violations like this, and that it does not fix this one. Build the full policy change only if asked, using [org-policy.md](org-policy.md) |
    | `RESOLVED` | Fix only the resource. Say recreating it the old way would now be blocked |
    | `EXCEPTION` | **Stop.** Show who, when and why (`exceptionContexts`), and ask whether the exception also covers this resource. Propose no change in the same reply. If yes, offer to acknowledge this one too |

4.  **Count siblings.** The parent's `childResourceViolationCount` counts
    resolved children too and is left out when 0, so count open ones with
    `scripts/violations.py siblings`. With no parent, siblings are other open
    resource violations with the same `category` anywhere in the list (the
    script does this).

    Get the list with `violation.list` or `violation.list_db` exactly as in
    [gcloud-commands.md](gcloud-commands.md): `--limit=1000` and no
    `--filter`. gcloud stops at the limit before it applies a filter, so a
    filter can silently drop siblings. Filter the saved output with
    `scripts/violations.py siblings` instead. If the list returns 1,000
    violations, say the sibling count may be partial.

    | Siblings | What to do |
    | :--- | :--- |
    | 5 or fewer | Fix each one |
    | 6 to 1,000 | **One plan** for all of them: one command pattern plus the full list of resources. The violation the user asked about is one row in the plan, not its own section |
    | More than 1,000 | Do not list them. A bulk plan: fix the policy first, then find and fix the resources with an inventory query (`assets.search` filtered by type and location), in batches. Say it covers N resources you have not listed. This resource gets no fix step of its own |

    Siblings from several services: group by service (`byResourceType`), give
    the full plan for this resource's group, and list the other groups with
    counts. Say plainly that each of those groups needs its own steps; this
    plan does not cover them. Within a group, fix at the highest level that
    removes the most violations (deleting one Document AI processor also
    removes its versions).
    Very large counts of generated-looking resources (sequential names, one
    creator, all within days): ask whether they are test data first.

5.  **Was it created by Google?** Default snapshot schedules, Security Command
    Center resources, service-agent resources and the subnets of an auto-mode
    `default` network come back or cannot be deleted. Propose turning off the
    feature that creates them, and name it. **Automatic backups and
    snapshots** (a Cloud SQL `BackupRun` with `type: AUTOMATED`) inherit their
    parent's settings: fix the parent and say the backups clear as they
    expire, and that every new backup is flagged the same way until the parent
    is fixed, so deleting this one does not help. **Google-managed children**
    (a Document AI processor version with
    `googleManaged: true`): fix the resource that contains them. Look for
    `googleManaged`, `systemManaged`, a display name such as "Google Release
    Candidate", or a creation date before the parent existed.

6.  **Anything blocking every fix?** Put it first in the reply: the resource
    is `SUSPENDED` or stopped (give `suspensionReason` if present); `Billing
    is disabled for project` (nothing new can be created, exports may fail,
    and the service's reads come back `UNKNOWN`); or another service owns it
    (label `goog-dms-instance` means Database Migration Service: check for a
    migration job). A blocker does not stop the diagnosis.

## Categories: workload violations

| `category` | Constraint | Meaning | Section |
| :--- | :--- | :--- | :--- |
| `Location` | `gcp.resourceLocations` | In a region the framework does not allow | [Location](#location) |
| `Service Usage` | `gcp.restrictServiceUsage` | Its service is not allowed at all | [Service usage](#service-usage) |
| `Encryption` | `gcp.restrictNonCmekServices` | No customer-managed key. Before naming a key, read `gcp.restrictCmekCryptoKeyProjects` on the resource's project and name an allowed key project | [Encryption](#encryption) |

Any other value: [Unknown category](#unknown-category).

## Categories: Data Boundary violations

`category` is the cloud control's finding category. There are dozens, so map
it to a family by the words in it:

| Family | `category` looks like | Usual fix | Section |
| :--- | :--- | :--- | :--- |
| Location | `ORG_POLICY_RESOURCE_LOCATION_DENIED`, `GLOBAL_SPANNER_MULTI_REGION_NOT_DISABLED` | In place if possible, otherwise copy and switch over | [Location](#location) |
| Logging storage location | `CLOUD_LOGGING_STORAGE_LOCATION_NOT_RESTRICTED` | Default storage settings and the `_Default` sink. Never delete a log bucket | [Logging storage location](#logging-storage-location) |
| Encryption | `REQUIRED_CMEK_PROTECTION_NOT_ENABLED`, `KMS_PROTECTION_LEVELS_UNSPECIFIED` | Add a key in place if supported, otherwise recreate. Never delete or destroy a key before re-encrypting | [Encryption](#encryption) |
| Service usage | `ORG_POLICY_RESTRICT_SERVICE_USAGE_NOT_FOLLOWED` | Created by Google? Otherwise delete, or accept an exception | [Service usage](#service-usage) |
| Setting on the resource | `..._NOT_DISABLED`, `..._NOT_ENABLED`, `..._ALLOWED`, `..._ENABLED` on one resource | Change the setting, or build the replacement first | [Setting on the resource](#setting-on-the-resource) |
| Regulatory setting | `..._REGULATORY_SETTINGS_NON_COMPLIANT`, `..._NOT_ENFORCED` | Prefer editing to deleting | [Regulatory setting](#regulatory-setting) |

## Unknown category

Never stop because a category is new. Show the authored text, read the
resource, work out which property is at fault from the category name and the
resource, apply the ladder (look up the service at runtime, below), and say
plainly that the category did not match a known family, so the plan is your
own.

## Looking things up

This file keeps only the method and the traps that service docs do not warn
about. For the resource in front of you, look up whether the field can change
after creation, whether CMEK can be added later, the exact commands, and what
deleting also deletes:

1.  `resource.can_update` (the public API reference marks immutable fields).
2.  The service's public docs. For encryption, start at
    [CMEK compatible services](https://docs.cloud.google.com/kms/docs/compatible-services.md.txt).
    Name the page you used.
3.  `gcloud {service} {resource} --help` or the read you already made.

If you cannot confirm a fact, say which, and plan for the safer rung. Never
fill the gap from memory. Never claim rung 1 without evidence.

**Partial fixes.** These look like rung 1 but leave something behind; say so:
a bucket's default key (existing objects keep their old key), a BigQuery
dataset's default key (existing tables keep theirs), a Pub/Sub topic's allowed
regions (stored messages stay), a Dataflow job (cannot move; drain or cancel).

## Location

**Where it can go.** For workload violations, take the destination **only**
from the parent's `remediation.compliantValues`: turn groups such as `is:us`
into specific regions, prefer a region the user already uses, name the other
options, and if the list is empty, ask. For Data Boundary violations, use
[Pick a destination that works](#pick-a-destination-that-works). Never pick a
region from general knowledge.

- **Cloud Storage bucket.** Location is immutable. Rung 2: size it
  (`storage.size`), create the compliant bucket, copy, compare sizes, repoint,
  then remove the original. Say the byte and object count, that egress is
  chargeable, that writes during the copy are missed, and whether versioning
  or retention blocks the delete. Very large buckets: Storage Transfer
  Service.
- **BigQuery dataset.** Location is immutable. The copy is easy; the
  dependents are not (scheduled queries, views in other datasets, Data
  Transfer Service configs, BI connections, code with table names), and
  `assets.search` finds few of them. Say so.
- **Pub/Sub topic.** Rung 1: `pubsub.topic_update`. Stored messages stay; the
  violation may persist while the backlog drains.
- **Log sink.** Rung 1: `logging.sink_update`. Logs already delivered stay.
- **Log bucket.** Location is fixed. **Never delete or empty it**: it holds
  retained (often audit) logs, and a locked bucket cannot be deleted before
  retention expires. Create a compliant bucket with the same retention,
  repoint every sink that writes to the old one, and leave the old one until
  retention expires (offer an exception for that period). `_Required` cannot
  be moved; `_Default` cannot be moved, but its sink can be repointed.
- **Resources with no data** (subnets, routers, forwarding rules): recreate
  the configuration in an allowed region, then move what uses it.
- **Subnets of an auto-mode `default` network**: one network shows up as one
  violation per region. Plan at the network level: check
  `autoCreateSubnetworks`; convert to custom mode (one-way), check nothing uses
  the disallowed subnets, delete those and keep the allowed ones. Unused
  network: delete it. `compute.skipDefaultNetworkCreation` is a separate change.
- **Spanner multi-region**: deleting an instance destroys its databases. Check
  the Spanner docs for moving to a regional configuration; otherwise export,
  create, import, repoint — describe it, do not script it.
- **KMS key**: the authored text says to **destroy** key versions. Never relay
  it. List what the key encrypts, create a key in an allowed location,
  re-encrypt and verify each resource. If you cannot list what it encrypts,
  stop and say why.

## Logging storage location

`CLOUD_LOGGING_STORAGE_LOCATION_NOT_RESTRICTED` on a project's or folder's
`_Default` or `_Required` bucket. The location cannot be configured on an
existing bucket.

- Get the project ID first (`project.get`): logging commands reject numbers.
- Never delete a log bucket. Repoint the `_Default` sink to a new bucket in an
  allowed location.
- Change the default storage location for the folder or organization
  (`gcloud logging settings update --folder={folder_id}
  --storage-location={location}`) so new projects comply. Separate change,
  separate consent; it moves nothing.
- The violation on an existing `_Required` bucket stays open: use the "No
  resource fix" layout and offer an exception.
- These come one per project and folder: one settings change plus one sink
  pattern **covering every flagged bucket you found**, listed in the plan.

## Encryption

1.  **Can a key be added in place?** Look it up. Usually no: recreate with a
    key (rung 2). Some can (a dataset's or bucket's default key), with the
    partial-fix caveat.
2.  **Pick a key that passes every check:** its project is allowed by the
    effective `gcp.restrictCmekCryptoKeyProjects`; its location matches the
    resource; the service agent has `roles/cloudkms.cryptoKeyEncrypterDecrypter`
    on it, granted **before** creating the resource.
3.  No key passes: say so. Creating a key is a separate change.

**Cloud SQL without CMEK:** export, create a new instance with the key,
import, repoint. Real downtime unless the user builds replication. Describe
the path; do not script it.

**Key in a disallowed project, or `KMS_PROTECTION_LEVELS_UNSPECIFIED`:** never
delete or destroy a key that still protects data. Create a compliant key,
re-encrypt every resource, verify each, then **disable** (reversible) the old
key; destroy only after the scheduled-destroy window. If you cannot enumerate
what it protects, stop.

## Service usage

The service is not allowed here, so **no setting or region makes the resource
compliant**. Say that first. Options, in order:

1.  **Created by Google?** Turn off the feature that creates it; for a
    Google-managed child, fix the resource that contains it.
2.  **Delete it** after checking who uses it (Tier D). Also offer
    `services.disable` so it cannot be recreated: a separate change with its
    own consent.
3.  **Accept an exception** if the business needs it. It stays non-compliant.

Moving the project out of the Assured Workloads folder also clears it, but
takes it outside the compliance boundary: a decision for the compliance team,
never the proposed fix.

## Setting on the resource

The control text often says delete; usually the setting can change instead.

| `category` | Trap | Do this instead |
| :--- | :--- | :--- |
| `PUBSUB_TOPIC_MESSAGE_TRANSFORMS_NOT_DISABLED`, `PUBSUB_SUBSCRIPTION_MESSAGE_TRANSFORMS_NOT_DISABLED` | Deleting loses messages and breaks publishers and subscribers | Remove the transforms (an update). Say what they did |
| `GLOBAL_CLOUD_ARMOR_NOT_DISABLED` | Deleting first leaves backends unprotected | Create a regional policy with the same rules, attach it, then delete the global one |
| `GLOBAL_LOAD_BALANCING_NOT_DISABLED` | Deleting the global rule first is an outage | Build a regional load balancer, move traffic, then delete |
| `NON_FIPS_MACHINE_TYPES_ALLOWED` | Changing machine type needs the VM stopped | Say how long it is down; new templates for templates |
| `IAM_SERVICE_ACCOUNT_KEY_CREATION_ENABLED` | Deleting a key in use breaks its callers | Find callers in the audit log, move them, then delete |
| `OS_LOGIN_NOT_ENABLED`, `COMPUTE_REQUIRE_OSCONFIG_NOT_ENFORCED`, `GCE_GLOBAL_DNS_DEFAULT_ENABLED` | Can lock out users or change name resolution | Check who uses SSH keys or global DNS names first |

## Regulatory setting

The resource uses a feature the control package does not allow. These controls
have no organization policy, so there is never a parent. Prefer editing (drop
the SQL condition from a Cloud Monitoring alert policy and keep the alert).
Where removal is the only fix (a Looker instance, a Dataplex lake, a Backup and
DR management server), it is a migration: list dependents and what it protects,
and hand the path over. Some resources cannot change after creation (a Data
Transfer config's source): recreate, then delete.

## When it clears

Tell the user before they apply, so an open violation right after the fix is
not taken as a failure.

| What was done | Workload violation | Data Boundary violation |
| :--- | :--- | :--- |
| Moved to an allowed region, changed, or deleted | Usually within minutes | Usually within minutes; otherwise the daily re-scan, within about a day |
| Key added to an existing resource | Possibly not until the next full scan | Same as above |
| Service usage | Only when the resource is deleted | Only when the resource is deleted |
| Exception | Immediately, as `EXCEPTION` | Immediately, as `EXCEPTION` |

## Pick a destination that works

**Data Boundary violations only.** A folder-based data boundary has one control
package, so there is nothing to intersect. Run this whenever a resource fix has
a **destination** — a new region, a different key project, another service — on
the state you are proposing.

**Why.** Two controls on one scope: no buckets in Asia, no buckets in the US.
A bucket in the US breaks only the second, and its fix text says "move it out
of the US". Move it to Asia and you have created a new violation. A control
you comply with is invisible: it has no violation. Europe satisfies both, so
the fix is not blocked; it has one wrong destination and several right ones.

1.  **Collect every control governing the resource**: the effective
    organization policy at the resource's scope (blind to non-policy rule
    types) **and** `deployments.list` (everything deployed, filtered by scope
    yourself). List deployments in the violation's region first, then
    `global`.
2.  **Keep the deployments that apply**: `targetResource` is the resource's
    project or above it, and `deploymentState` is active.
3.  **Read the real parameters** from `parameterSubstitutedCloudControl`
    (for example `allowedLocations`). `frameworkDeploymentReferences[]` names
    the frameworks.
4.  **Intersect**: the destinations that satisfy every control at once.
5.  **Propose from the set**: several, propose one (prefer where the user
    already runs things) and name the others; exactly one, say there is no
    choice; none, name the colliding controls and frameworks and **stop** —
    do not start a migration that cannot finish.

`affectedFrameworks` is a starting hint, not the full set. If no deployment
covers the resource's project or ancestors, say the allowed values could not
be found; never borrow them from another project's deployment.
