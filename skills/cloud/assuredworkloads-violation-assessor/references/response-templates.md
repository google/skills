# Response templates

Use these templates so every overview and single-violation report keeps a
consistent, scannable layout. All values below are illustrative placeholders;
always substitute real data returned by `gcloud` and
`scripts/summarize_violations.py`.

## Contents

* [Template A](#template-a-4-scorecard-overview): Lines 13-88
* [Template B](#template-b-single-violation-report): Lines 90-127

## Template A: 4-scorecard overview

Render every queried scorecard using its exact unnumbered title (do not add
"Scorecard 1" / "1." prefixes). When only one view was queried (`--view=...`),
render only that view's two scorecards and label the scope accordingly.

> ### Compliance Violations — Organization `123456789012`
> * **Scope**: All workloads · **Regions**: 45 (Assured Workloads) / 39
>   (Data Boundary) · **Applied Filter**: None
> *(When a workload was given: "Assured Workloads scorecards: workload
> `my-workload-a` · Assured Workloads (new) scorecards: whole organization —
> the Data Boundary view is not per workload.")*
>
> ---
>
> #### Assured Workloads — Org Policy Violations
> * **View**: `VIOLATION_VIEW_ASSURED_WORKLOADS`
> * **Total Org Policy Violations**: **4** (`UNRESOLVED`: 3 | `EXCEPTION`: 1 |
>   `RESOLVED`: 0)
> * **Active Severity**: `UNSPECIFIED`: 4 *(standard Assured Workloads v1
>   violations do not populate severity)*
> * **Quick Filters (Top 5 Values by Category)**:
>   * **Violation type (`orgPolicyConstraint`)**: `gcp.resourceLocations` (3),
>     `gcp.restrictServiceUsage` (1)
>   * **Category (`category`)**: `Location` (3), `Service Usage` (1)
>   * **Control package (`complianceType`)**: `ASSURED_WORKLOADS_REGIME_A` (3),
>     `ASSURED_WORKLOADS_REGIME_B` (1)
>   * **Workload name (`workloadDisplayName`)**: `my-workload-a` (3),
>     `my-workload-b` (1)
>   * **Status (`state`)**: `UNRESOLVED` (3), `EXCEPTION` (1)
> * **Most Recent 10 Violations**:
>   1. `v-0001` | `gcp.resourceLocations` | Category: `Location` | Workload:
>      `my-workload-a` | State: `UNRESOLVED` | 2026-01-15
>
> #### Assured Workloads — Resource Violations
> * **View**: `VIOLATION_VIEW_ASSURED_WORKLOADS`
> * **Total Resource Violations**: **2** (`UNRESOLVED`: 2 | `EXCEPTION`: 0 |
>   `RESOLVED`: 0)
> * **Quick Filters (Top 5 Values by Category)**:
>   * **Resource type (`resourceType`)**: `storage.googleapis.com/Bucket` (2)
>   * **Project (`project`)**: `111222333444` (2)
> * **Most Recent 10 Violations**:
>   1. `v-0002` |
>      `//storage.googleapis.com/projects/111222333444/buckets/my-example-bucket`
>      | Category: `Encryption` | State: `UNRESOLVED`
>
> #### Assured Workloads (new) — Org Policy Violations
> * **View**: `VIOLATION_VIEW_DATA_BOUNDARY`
> * **Total Org Policy Violations**: **0** — `100% compliant` (no violations in
>   the queried regions).
>
> #### Assured Workloads (new) — Resource Violations
> * **View**: `VIOLATION_VIEW_DATA_BOUNDARY`
> * **Total Resource Violations**: **3** (`UNRESOLVED`: 3 | `EXCEPTION`: 0 |
>   `RESOLVED`: 0)
> * **Active Severity**: `CRITICAL`: 1 | `HIGH`: 2 | `MEDIUM`: 0 | `LOW`: 0
> * **Quick Filters (Top 5 Values by Category)**:
>   * **Framework (`complianceType`)**: `builtin-example-framework` (3)
>   * **Category (`category`)**: `ENCRYPTION_AT_REST` (3)
>
> ---
>
> *Regions not checked: none. Regions where `--limit` was reached (totals are
> lower bounds): none.*
>
> * **Next Steps — Filter or Inspect a Violation**: Would you like to apply any
>   filter (for example by Violation Type / Org Policy Constraint, Category,
>   Control Package / Framework, Workload Name, Resource Type, Project, or
>   State) to narrow down the violations, or provide a specific **Violation ID**
>   to get its full details and related violations?
> * **Remediation Next Steps (Read-Only Boundary)**: Hand off to
>   **`assuredworkloads-violation-remediation`** (if installed) to apply or
>   acknowledge fixes, or consult the monitoring docs for
>   [Assured Workloads folders](https://docs.cloud.google.com/assured-workloads/docs/monitor-folder.md)
>   and
>   [Assured Workloads frameworks](https://docs.cloud.google.com/assured-workloads/docs/monitor-frameworks.md).

## Template B: Single-violation report

> ### Violation Diagnostic Report: `v-0002`
> * **Matched View**: `VIOLATION_VIEW_ASSURED_WORKLOADS` · **Location**:
>   `us-east4` · **Workload**: `my-workload-a`
> * **Violation Type**: `RESOURCE`
> * **Status & Severity**: **EXCEPTION** | `UNSPECIFIED`
> * **Impacted Regime / Framework**: `ASSURED_WORKLOADS_REGIME_A`
> * **Violated Constraint**: `gcp.restrictNonCmekServices`
> * **First Detected (`beginTime`)**: `2026-01-15T00:00:00Z` · **Last Updated
>   (`updateTime`)**: `2026-01-16T00:00:00Z`
>
> #### 1. Root-Cause Classification & Offending Entity
> * **Offending Resource**:
>   `//storage.googleapis.com/projects/111222333444/buckets/my-example-bucket`
>   (`storage.googleapis.com/Bucket`, project `111222333444`)
> * **Category**: `Encryption`
> * **Why**: \<description from the API\>
>
> #### 2. Exception & Audit Waiver Context (`exceptionContexts`)
> * **Justification Comment**: "Approved exception ticket EX-001."
> * **Approver**: `reviewer@example.com` · **Acknowledged**:
>   `2026-01-16T00:00:00Z` ([audit log](https://console.cloud.google.com/...))
>
> #### 3. Related Violations
> * **Parent Organization Policy Violation**: `v-0001`
>   (`gcp.resourceLocations`, `UNRESOLVED`)
> * **Other Violations on Same Resource**: `v-0003` (`Access`, `UNRESOLVED`)
>
> #### 4. Recommended Next Step (Read-Only Remediation Handoff)
> * **What the fix would be (not applied)**: \<summary of remediation
>   instructions / `remediationMarkdown`\>
> * **Remediation Handoff**: Hand off to
>   **`assuredworkloads-violation-remediation`** (if installed) or consult the
>   monitoring docs for
>   [Assured Workloads folders](https://docs.cloud.google.com/assured-workloads/docs/monitor-folder.md)
>   and
>   [Assured Workloads frameworks](https://docs.cloud.google.com/assured-workloads/docs/monitor-frameworks.md).
