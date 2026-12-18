# Filters, quick-filter dimensions & regions

## 1. Quick-filter dimensions

For each queried scorecard, [`scripts/summarize_violations.py`](../scripts/summarize_violations.py)
computes the **top 5 values with counts** (`quickFiltersTop5`) across the
dimensions below (`project` is included for Assured Workloads scorecards and
omitted for Data Boundary scorecards):

| Dimension key | Label | Derived from | Script flag |
| :--- | :--- | :--- | :--- |
| `state` | Status | `state` (`EXCEPTED`/`ACKNOWLEDGED` normalized to `EXCEPTION`) | `--state` |
| `orgPolicyConstraint` | Violation type | constraint segment of `nonCompliantOrgPolicy` (handling Data Boundary `/policies/{constraint}/policies/{cloudControl}` paths), else `orgPolicyConstraint` without `constraints/` | `--org-policy-constraint` |
| `category` | Category | `category` | `--category` |
| `complianceType` | Control package / framework | `affectedFrameworks` (Data Boundary), or `complianceRegime` enriched from `gcloud assured workloads list` | `--compliance-type` |
| `workloadDisplayName` | Workload | `displayName` enriched from `gcloud assured workloads list`, else workload ID from `name` | `--workload-display-name` |
| `resourceType` | Resource type | `resourceType` | `--resource-type` |
| `project` | Project | `parentProjectNumber`, else project in `nonCompliantOrgPolicy` / `resourceName` | `--project-number` |

Additional filter-only dimensions: `violationType` (`--violation-type`) and
`resourceName` (`--resource-name`).

### Local matching rules (both views)

| Dimension | Matching |
| :--- | :--- |
| `category`, `complianceType` | Loose: case-insensitive, separators ignored, prefix/substring — `Location` matches `LOCATION_RESTRICTION`, `Encryption` matches `ENCRYPTION_AT_REST`, `Access` matches `PUBLIC_ACCESS` / `IAM_POLICY`, `IL5` matches `builtin-il5`. |
| `orgPolicyConstraint`, `workloadDisplayName`, `resourceType` | Case-insensitive exact match; the `constraints/` prefix is optional. |
| `state` | Exact after normalization; `ACTIVE` expands to `UNRESOLVED` or `EXCEPTION`; unknown values fail with exit code 2. |
| `violationType` | Exact (`ORG_POLICY` or `RESOURCE`). |
| `resourceName`, `project` | Exact match (optional `projects/` prefix is stripped for `--project-number`, so `111` never matches `1112`). |

Several values for one flag (repeated flag or comma-separated) are OR-ed;
different flags are AND-ed.

## 2. Related-violation extraction

`scripts/summarize_violations.py related --violation-id={id}` resolves related
violations offline from the listed violation JSON:

| Inspecting | Related set | Match rule |
| :--- | :--- | :--- |
| `ORG_POLICY` violation | `childResourceViolations` | `violationType == RESOURCE` and exact `associatedOrgPolicyViolationId == {id}` (also reports `childResourceViolationCount`). |
| `RESOURCE` violation | `parentOrgPolicyViolation` | Violation whose short ID equals `associatedOrgPolicyViolationId`. |
| `RESOURCE` violation | `otherViolationsOnSameResource` | `violationType == RESOURCE` and exact `resourceName` match, excluding `{id}`. |

## 3. Regional coverage

Assured Workloads monitoring is regional (there is no `global` endpoint;
multi-region aggregate locations such as `us`, `europe`, and `ca` are valid
regions).

* **Assured Workloads view**: **45** supported regions (`AW_REGIONS`).
* **Data Boundary view**: **39** supported regions (`DB_REGIONS`, a strict
  subset of `AW_REGIONS` — 6 Assured Workloads regions do not have Data
  Boundary monitoring: `australia-southeast1`, `europe-west8`, `europe-west9`,
  `us-central1`, `us-east7`, `us-west1`).

The canonical region tuples live in a single place:
[`scripts/fetch_violations.py`](../scripts/fetch_violations.py). See
[Assured Workloads locations](https://docs.cloud.google.com/assured-workloads/docs/locations.md)
for the published list; when it and the API disagree, the API wins.
