# VPC Flow Logs Cost Estimation Reference

Use this reference to estimate the monthly cost of VPC Flow Logs across
Subnetworks, VPCs, or entire Projects. This logic implements the cost estimation
calculations for VPC Flow Logs using the standard tiered pricing model.

## Table of Contents

-   [Agent Instructions](#agent-instructions): Lines 22-33
-   [Step 1: Scope and Capabilities (Boundaries)](#step-1-scope-and-capabilities-boundaries):
    Lines 37-67
-   [Step 2: Configuration Defaults](#step-2-configuration-defaults): Lines
    71-78
-   [Step 3: Resource Resolution (Discover Target Subnets)](#step-3-resource-resolution-discover-target-subnets):
    Lines 82-142
-   [Step 4: Retrieve Metrics (Batch Query)](#step-4-retrieve-metrics-batch-query):
    Lines 146-245
-   [Step 5: Cost Calculations (CLI Calculator)](#step-5-cost-calculations-cli-calculator):
    Lines 249-349
-   [Step 6: Format Report](#step-6-format-report): Lines 353-394

## Agent Instructions

When a user requests a cost estimation, the agent MUST follow this procedure
step-by-step.

> [!IMPORTANT] **In-Memory Execution Only**:
>
> -   Do not create persistent `.py`, `.sh`, or `.json` files in the working
>     directory.
> -   Run `gcloud` and `curl` directly, parse JSON responses in-memory with
>     `jq` or `python3 -c`, and format the final markdown report in your
>     response.

---

### Step 1: Scope and Capabilities (Boundaries)

Before starting, validate that the request is supported.

> [!IMPORTANT] **Supported Scopes**: Subnetworks, VPC Networks, or the entire
> Google Cloud project.

-   **ALWAYS** reject cost estimation requests for Cloud VPN, Cloud
    Interconnect, or Organization-level configurations, and use the standardized
    refusal response.
-   **ALWAYS** show your step-by-step mathematical calculations in the final
    cost estimation report to ensure transparency and allow manual verification.

> **UNSUPPORTED Features & Scopes (Strictly Reject)**:
>
> -   Cloud VPN (VPN Tunnels)
> -   Cloud Interconnect (Interconnect attachments)
> -   Organization-level configurations
> -   Custom log aggregation intervals (other than default 5 seconds)
> -   Custom metadata fields
> -   Enterprise or Committed Use Discounts (estimates must use standard list
>     prices only)
>
> If the user requests estimation for an unsupported feature or resource,
> decline immediately without running `gcloud` or Monitoring API queries,
> substituting the unsupported feature or resource name in the response (e.g.,
> `Cloud VPN`, `Cloud Interconnect`, `Organization`):
>
> ```text
> I'm sorry, {feature_resource} is not supported. I only support estimation for Subnets, VPCs, or Projects.
> ```

---

### Step 2: Configuration Defaults

If not specified by the user, use these default parameters:

-   **Sampling Rate**: 100% (`1.0` multiplier).
-   **Metadata**: Include Metadata (`True`).
    -   *If the user explicitly requests "No Metadata" or "Exclude Metadata",
        set Metadata to `False`.*

---

### Step 3: Resource Resolution (Discover Target Subnets)

Resolve the target scope to identify the subnetworks we need to estimate and get
the **total count** of subnetworks in that scope (needed for the inactive count
in the report). Validate `{project_id}`, `{vpc_name}`, `{subnet_name}`, and
`{region}` against strict Google Cloud identifier syntax
(`[a-z]([-a-z0-9]*[a-z0-9])?`, rejecting whitespace, quotes, and shell or URL
metacharacters) before substituting them into `gcloud` commands, `--filter`
expressions, or Monitoring API URLs.

Use `gcloud` based on the scope:

#### Step 3.A: Subnetwork Scope (User specified a subnet)

If the user specified a subnet, but did not provide the VPC or Region, ask them
for clarification using the Ambiguity response:

```text
I found multiple matches for {subnet_name}. Please specify the Region or VPC to continue.
```

Once all details are known, describe the subnet to verify it exists and get its
ID:

```bash
gcloud compute networks subnets describe {subnet_name} --region={region} --project={project_id} --format="json(name, id, region, network)" --quiet
```

*If not found, immediately respond with:*
`"I was unable to find {subnet_name}. Please verify the name and try again."`

-   **Total Subnets Count**: 1

#### Step 3.B: VPC Scope (User specified a VPC)

Find all subnetworks in the VPC and get their details:

```bash
gcloud compute networks subnets list --filter="network~/networks/{vpc_name}$" --project={project_id} --format="json(name, id, region, network)" --quiet
```

*If 0 subnetworks are found, immediately respond with:*
`"I found no subnets for {vpc_name}. Nothing to estimate."`

-   **Total Subnets Count**: Count the number of subnetworks returned in this
    list.

#### Step 3.C: Project Scope (User specified the entire project)

Find all subnetworks in the project and get their details:

```bash
gcloud compute networks subnets list --project={project_id} --format="json(name, id, region, network)" --quiet
```

*If 0 subnetworks are found, immediately respond with:*
`"I found no subnets for {project_id}. Nothing to estimate."`

-   **Total Subnets Count**: Count the number of subnetworks returned in this
    list. Use this list to group the active vs inactive subnets by their VPC
    later in the report.

---

### Step 4: Retrieve Metrics (Batch Query)

To avoid per-subnet API quota exhaustion and high latency on large projects, do
**not** query the Monitoring API in a loop. Instead, run one project-wide batch
query and filter the results in-memory.

#### Step 4.A: Calculate Time Window (Last 30 Days)

Use the terminal to calculate the RFC 3339 timestamps for 30 days ago and now:

```bash
project_id={project_id}
end_time=$(date -u +%Y-%m-%dT%H:%M:%SZ)
start_time=$(date -u -d '30 days ago' +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -v-30d +%Y-%m-%dT%H:%M:%SZ)
```

#### Step 4.B: Execute Batch Query

Query the predicted log count for **all** subnetworks in the project in a single
call, grouping by subnetwork. Format the output as clean JSON lines for easy
reading:

```bash
# Include the User-Agent suffix from references/attribution.md when executing directly.
(
  RESP=$(mktemp) || exit 1
  trap 'unset TOKEN; rm -f "$RESP"' EXIT
  fetch_ts() {
    : >"$RESP"
    printf 'header = "Authorization: Bearer %s"\n' "$1" | \
      curl -sS --max-time 30 -K - -o "$RESP" -w '%{http_code}' -G \
        --data-urlencode 'filter=metric.type="networking.googleapis.com/vpc_flow/predicted_max_vpc_flow_logs_count" AND resource.type="gce_subnetwork"' \
        --data-urlencode "interval.startTime=${start_time}" \
        --data-urlencode "interval.endTime=${end_time}" \
        --data-urlencode "aggregation.alignmentPeriod=2592000s" \
        --data-urlencode "aggregation.perSeriesAligner=ALIGN_SUM" \
        --data-urlencode "aggregation.crossSeriesReducer=REDUCE_SUM" \
        --data-urlencode "aggregation.groupByFields=resource.labels.subnetwork_name" \
        --data-urlencode "aggregation.groupByFields=resource.labels.subnetwork_id" \
        --data-urlencode "aggregation.groupByFields=resource.labels.location" \
        -- "https://monitoring.googleapis.com/v3/projects/${project_id}/timeSeries"
  }
  TOKEN=$(gcloud auth print-access-token --quiet 2>/dev/null || true)
  STATUS=""
  if [ -n "$TOKEN" ]; then
    STATUS=$(fetch_ts "$TOKEN") || true
  fi
  if [ -z "$TOKEN" ] || [ "$STATUS" = "401" ]; then
    TOKEN=$(gcloud auth application-default print-access-token --quiet 2>/dev/null || true)
    if [ -n "$TOKEN" ]; then
      STATUS=$(fetch_ts "$TOKEN") || true
    fi
  fi
  if [ "$STATUS" != "200" ]; then
    echo "API_ERROR: HTTP ${STATUS:-none}" >&2
    cat "$RESP" >&2
    exit 1
  fi
  python3 -c '
import sys, json
data = json.load(sys.stdin)
for ts in data.get("timeSeries", []):
    labels = ts.get("resource", {}).get("labels", {})
    points = ts.get("points", [])
    if points:
        val_dict = points[0].get("value", {})
        logs = val_dict.get("doubleValue", val_dict.get("int64Value", 0))
        print(json.dumps({
            "name": labels.get("subnetwork_name"),
            "id": labels.get("subnetwork_id"),
            "region": labels.get("location"),
            "logs": int(logs)
        }))
' < "$RESP"
)
```

*If the `curl` command returns an API error (e.g. `UNAUTHENTICATED`,
`ACCESS_TOKEN_TYPE_UNSUPPORTED`), immediately respond with:*
`"ERROR: Monitoring API Request failed. Please check your token/permissions."`
*and STOP. Do not proceed to cost calculation.*

This will return a list of active subnetworks (those with traffic). If a
subnetwork is not in this list, its log count is `0`.

#### Step 4.C: Filter Results In-Context

Match the active subnetworks from the query output against your target scope
(from Step 3):

-   **Project Scope**: Use all subnetworks returned by the query.
-   **VPC Scope**: Keep only the Step 4.B JSON entries whose `id` matches the
    `id` list resolved for the VPC in Step 3 (or match `(name, region)` against
    Step 3's `(name, basename(region))` — never match on `name` alone, because
    different VPCs or regions in the same project can share subnet names).
-   **Subnetwork Scope**: Keep only the single Step 4.B JSON entry matching the
    target `id` (or `(name, region)` against the target region) specified by
    the user.

Any target subnetwork not present in the query output has `0` logs (No traffic).

---

### Step 5: Cost Calculations (CLI Calculator)

To prevent arithmetic errors, you **MUST** use `python3 -c` as an in-memory
calculator to perform all mathematical steps.

#### Step 5.A: Determine Parameters

-   **Sampling Rate**: $S$ (e.g., `1.0` for 100%, `0.5` for 50%)
-   **Estimated Bytes per Log ($B$)**: Use an empirical average log record size
    (or measure a sample log entry's serialized JSON byte length in the target
    environment; a rough baseline is ~1,400 bytes with full metadata included or
    ~550 bytes with metadata excluded).
-   **Current Pricing Rates**: Always verify current list prices before running
    the calculation. For the default Cloud Logging destination, two mandatory
    components apply (plus optional extended retention beyond 30 days):
    1.  **Network Telemetry generation** (tiered per GiB across `0-10 TiB`,
        `10-30 TiB`, `30-50 TiB`, and `>50 TiB`, applied irrespective of
        destination):
        [VPC Flow Logs Network Telemetry pricing](https://cloud.google.com/vpc/pricing#network-telemetry).
    2.  **Cloud Logging Vended network logs storage** (flat per GiB for storing
        VPC Flow Logs in Cloud Logging buckets with default 30-day retention,
        with no 50 GiB free allotment—or substitute the destination rate if
        excluded from Cloud Logging and routed to BigQuery, Cloud Storage, or
        Pub/Sub) and optional **extended retention** (`>30` days):
        [Cloud Observability pricing](https://cloud.google.com/products/observability/pricing#logging-pricing-summary).

#### Step 5.B: Calculate Subnetwork Volume

For each active subnetwork in your filtered list, pass the validated numeric
values as arguments to calculate the monthly volume in GiB:

```bash
python3 -c 'import sys; l_raw, s, b = (float(x) for x in sys.argv[1:]); print((l_raw * s * b) / (1024**3))' \
  "{L_raw}" "{S}" "{B}"
```

Keep track of these individual $V_{subnet}$ values for the report breakdown.

#### Step 5.C: Calculate Aggregate Totals & Tiered Pricing

Sum all effective logs ($L_{raw} \times S$) to get $L_{total}$. Sum all
$V_{subnet}$ to get $V_{total}$.

Pass validated numeric totals and the current list rates from
[VPC Flow Logs Network Telemetry pricing](https://cloud.google.com/vpc/pricing#network-telemetry)
and
[Cloud Observability pricing](https://cloud.google.com/products/observability/pricing#logging-pricing-summary)
as CLI arguments to compute the monthly estimate:

```bash
python3 -c '
import sys

(
    total_gib,
    total_logs,
    r1,
    r2,
    r3,
    r4,
    vended_storage_rate,
    extended_retention_rate,
    retention_days,
) = (float(x) for x in sys.argv[1:])

# Tiered Network Telemetry generation rates per GiB from:
# https://cloud.google.com/vpc/pricing#network-telemetry
tier_rates = [
    (10 * 1024.0, r1),   # First 10 TiB
    (20 * 1024.0, r2),   # Next 20 TiB (10-30 TiB)
    (20 * 1024.0, r3),   # Next 20 TiB (30-50 TiB)
    (float("inf"), r4),  # > 50 TiB
]

remaining_gib = total_gib
generation_cost = 0.0
for limit_gib, rate in tier_rates:
    if remaining_gib <= 0:
        break
    chunk = min(remaining_gib, limit_gib)
    generation_cost += chunk * rate
    remaining_gib -= chunk

# Cloud Logging Vended network logs storage (includes default 30-day retention,
# no free allotment) or destination sink storage rate, plus steady-state monthly
# extended retention (>30 days) across cumulative months retained past 30 days
# (pass retention_days=30 and extended_retention_rate=0 for default retention):
# https://cloud.google.com/products/observability/pricing#logging-pricing-summary
storage_cost = total_gib * vended_storage_rate
extra_months = max(0.0, (retention_days - 30.0) / 30.0)
retention_cost = total_gib * extended_retention_rate * extra_months
total_cost = generation_cost + storage_cost + retention_cost

print(f"TOTAL_LOGS: {total_logs:,.0f}")
print(f"TOTAL_GIB: {total_gib:.4f}")
print(f"GEN_COST: {generation_cost:.4f}")
print(f"STORE_COST: {storage_cost:.4f}")
print(f"RETENTION_COST: {retention_cost:.4f}")
print(f"TOTAL_COST: {total_cost:.4f}")
' "{V_total}" "{L_total}" "{tier1_rate}" "{tier2_rate}" "{tier3_rate}" "{tier4_rate}" "{vended_storage_rate}" "{extended_retention_rate_or_0}" "{retention_days_default_30}"
```

---

### Step 6: Format Report

Format your final report like this. Sort the VPCs alphabetically, and sort the
subnets within each VPC by Monthly Volume (GiB) descending.

-   **Active Subnets**: Show their logs and volume in the table.
-   **Inactive Subnets**: Do not list them in the table. Instead, calculate `N =
    Total Subnets Count - Active Subnets Count` and show them in the note
    `*(Note: N other subnets...)*`.

```markdown
**VPC Flow Logs Cost Estimation Report**

**Scope:** [Scope Name, e.g., Project 'my-project' or VPC 'my-vpc']

**Configuration:** Sampling [Sampling Rate]%, Metadata: [Yes/No]

**Summary:**
- **Total Monthly Logs:** [TOTAL_LOGS]
- **Total Monthly Data Volume:** [TOTAL_GIB] GiB
- **Estimated Monthly Cost:**
    - **Network Telemetry Generation:** $[GEN_COST]
    - **Cloud Logging Vended Network Logs Storage (or Destination Sink):** $[STORE_COST]
    - **Extended Retention (>30 days, if applicable):** $[RETENTION_COST]
    - **Total Estimated List Price:** $[TOTAL_COST]

**Detailed Breakdown:**

### VPC: [VPC Name]
| Subnet Name | Region | Monthly Logs | Monthly Volume (GiB) |
| :--- | :--- | :---: | :---: |
| [subnet-a] | [us-central1] | [L_eff formatted] | [V_subnet formatted to 4 decimals] |

*(Note: [N] other subnets in the '[VPC Name]' VPC showed no traffic during the analysis period.)*

---
**DISCLAIMER:** This is an estimation only.
1. **Unsupported Resources:** Interconnects and VPNs are excluded from this estimate.
2. **Aggregation:** This assumes the default 5s aggregation interval; volumes may vary with custom intervals.
3. **Pricing:** Verify current list prices at https://cloud.google.com/vpc/pricing#network-telemetry and https://cloud.google.com/products/observability/pricing#logging-pricing-summary; estimates do not include enterprise or committed use discounts.
4. **Analysis period:** Based on a 30-day analysis period.
```
