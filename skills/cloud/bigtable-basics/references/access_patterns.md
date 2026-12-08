# Bigtable Access Patterns Analysis Guide for Agents

Use this guide to inspect, query, and troubleshoot Bigtable Data API traffic
using **Bigtable access patterns**. Bigtable automatically classifies incoming
Data API requests into 10 query types across Enterprise and Enterprise Plus
editions at no extra cost and with no opt-in required.

Use **Access patterns** for query-type, `app_profile`, and `table` latency
triage, read efficiency analysis, and in-memory tier or Data Boost
qualification; keep **Key Visualizer** primary for row-key hotspotting. For the
complete query-type taxonomy, filter lists, IAM permissions, and console
walkthrough, see
[Analyze Access Patterns](https://docs.cloud.google.com/bigtable/docs/access-patterns.md.txt).

> [!NOTE] **GoogleSQL Limitation:** Bigtable does not classify GoogleSQL for
> Bigtable queries as access patterns and excludes them from row, cell, and byte
> access pattern metrics. SQL queries and other unclassified requests appear as
> `QUERY_TYPE_UNKNOWN` in QPS and latency charts. Inspect SQL execution paths
> and full-scan warnings in **Bigtable Studio** instead.

## Table of Contents

*   [Prerequisites and Required Roles](#prerequisites-and-required-roles)
*   [Classification Gotchas and Slicing Heuristics](#classification-gotchas-and-slicing-heuristics)
*   [Cloud Monitoring Metrics and PromQL Queries](#cloud-monitoring-metrics-and-promql-queries)
    *   [Metric Reference](#metric-reference)
    *   [PromQL Query Templates](#promql-query-templates)
    *   [Programmatic REST API Query](#programmatic-rest-api-query)
*   [Diagnostic and Optimization Playbook](#diagnostic-and-optimization-playbook)
*   [Agent Triage and Remediation Checklist](#agent-triage-and-remediation-checklist)
*   [External Resources](#external-resources)

## Prerequisites and Required Roles

Before querying access pattern metrics via CLI or API, ensure the
[gcloud CLI](https://docs.cloud.google.com/sdk/docs/install-sdk.md.txt) is
installed (do not install tools on the host without explicit user approval) and
verify project, API, authentication, and IAM configuration:

1.  **Select the project** (with an active billing account attached):

    ```bash
    gcloud config set project {project_id}
    ```

2.  **Enable required APIs** (if not already enabled):

    ```bash
    gcloud services enable bigtableadmin.googleapis.com monitoring.googleapis.com
    ```

3.  **Authenticate**:
    -   Interactive CLI: `gcloud auth login`
    -   Application Default Credentials (ADC) for SDKs/REST:
        `gcloud auth application-default login`
    -   Service account: export `GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json`

4.  **Verify least-privilege IAM roles**: Grant `roles/bigtable.viewer` (or
    `roles/bigtable.reader`) and `roles/monitoring.viewer` rather than broad
    Admin roles (see
    [Analyze Access Patterns](https://docs.cloud.google.com/bigtable/docs/access-patterns.md.txt)
    for exact permissions).

## Classification Gotchas and Slicing Heuristics

Bigtable classifies Data API requests **on the server after execution
completes** using both request parameters and actual scan/return statistics
rather than client method names alone. Keep these non-obvious rules in mind
during triage (refer to
[Analyze Access Patterns](https://docs.cloud.google.com/bigtable/docs/access-patterns.md.txt)
for the full 10-query-type definitions table and complete filter lists):

-   **Precedence favors anomaly detection**: Reverse reads
    (`QUERY_TYPE_REVERSE_SHORT_SCAN` / `QUERY_TYPE_REVERSE_SCAN`) are matched
    before forward-read checks, and `QUERY_TYPE_SPARSE_READ` is evaluated
    **before** `QUERY_TYPE_BULK_READ`. Multi-key reads or scans discarding many
    rows or cells due to selective filters or uncollected garbage collection
    versions surface as sparse reads rather than bulk reads.
-   **Complex filters disqualify point reads**: Only requests with no filter or
    simple filters (such as `cells_per_column_limit_filter`, column/family
    filters, or `timestamp_range_filter`) qualify for `QUERY_TYPE_POINT_READ`,
    `QUERY_TYPE_SHORT_SCAN`, and `QUERY_TYPE_BULK_READ`. Complex filters (such
    as `value_regex_filter`, `value_range_filter`, `row_key_regex_filter`,
    `interleave`, or `condition`) disqualify a request from point-read
    classification, routing it to `QUERY_TYPE_REVERSE_SCAN`,
    `QUERY_TYPE_SPARSE_READ`, or `QUERY_TYPE_OTHER_READ`. Note that **in-memory
    tier** eligibility is checked separately from query type: it only serves
    single-row reads that request just the latest version (for example,
    `cells_per_column_limit_filter` set to `1`). A `readRow` with no filter, or
    with a `timestamp_range_filter` before the version limit, can still be
    `QUERY_TYPE_POINT_READ` but is served from storage.
-   **`QUERY_TYPE_UNKNOWN` covers more than GoogleSQL**: Captures GoogleSQL for
    Bigtable queries, other unclassified RPCs (`PingAndWarm`, `SampleRowKeys`,
    `ReadChangeStream`, `GenerateInitialChangeStreamPartitions`, and
    `PrepareQuery`), and any Data API RPC finishing with a non-OK status
    (classification is skipped on failed requests). These appear in QPS and
    latency charts only and are omitted from row, cell, and byte metrics; group
    `query_type/request_count` by `method` and check
    `bigtable.googleapis.com/server/error_count` before attributing spikes to
    SQL scans.
-   **Slicing in the Google Cloud console**: Open **Observability > Access
    patterns** for the instance or cluster in the Google Cloud console and slice
    with **Group by**:
    -   **App profile**: Best for multi-tenant isolation and spotting batch jobs
        that should move to **Data Boost**.
    -   **Table**: Best for schema review and identifying point-read-dominant
        workloads when qualifying a cluster for the **in-memory tier** (which is
        enabled at the cluster level and routed through a dedicated
        single-cluster routing app profile).

## Cloud Monitoring Metrics and PromQL Queries

All eight access pattern metrics are emitted on the `bigtable_table` monitored
resource, sampled every **60 seconds** (visible within 120 seconds).

-   **Resource labels**: `project_id`, `instance`, `cluster`, `table`
-   **Metric labels**: `query_type`, `app_profile`, `method`

### Metric Reference

Metric Type (`bigtable.googleapis.com/...`) | Kind    | Value Type     | Unit | Description
------------------------------------------- | ------- | -------------- | ---- | -------------------------------------------------------------------------------------
`query_type/request_count`                  | `DELTA` | `INT64`        | `1`  | Server request count per table.
`query_type/latencies`                      | `DELTA` | `DISTRIBUTION` | `ms` | Server-side RPC latency distribution (from receipt to last byte sent).
`query_type/scanned_rows_count`             | `DELTA` | `DOUBLE`       | `1`  | Rows read before applying filters (read and read-write requests).
`query_type/returned_rows_count`            | `DELTA` | `DOUBLE`       | `1`  | Rows returned to the client after filtering.
`query_type/modified_rows_count`            | `DELTA` | `DOUBLE`       | `1`  | Rows modified by write and read-write requests.
`query_type/cells_seen_count`               | `DELTA` | `DOUBLE`       | `1`  | Cells inspected before filtering, including filtered-out and uncollected garbage collection cells.
`query_type/sent_cells_count`               | `DELTA` | `DOUBLE`       | `1`  | Cells returned to the client after filtering.
`query_type/sent_bytes_count`               | `DELTA` | `DOUBLE`       | `By` | Bytes of encoded row data returned.

### PromQL Query Templates

Use a `[5m]` rate window by default (at least 2x the 60s sampling period to
prevent gaps), or `[${__interval}]` in Cloud Monitoring dashboards. Always
include `monitored_resource="bigtable_table"`. Cloud Monitoring also accepts
UTF-8 metric selectors such as
`{"__name__"="bigtable.googleapis.com/query_type/sent_cells_count","monitored_resource"="bigtable_table"}`.

<!-- disableFinding(SNIPPET_INVALID_LANGUAGE) -->

-   **Read Efficiency Ratio** (`sent_cells_count / cells_seen_count`; near `1.0`
    is healthy, values well below `1.0` indicate wasteful cell scanning):

    ```promql
    sum by (app_profile, query_type) (rate(bigtable_googleapis_com:query_type_sent_cells_count{monitored_resource="bigtable_table", instance="{instance_id}", cluster="{cluster_id}"}[5m])) / (sum by (app_profile, query_type) (rate(bigtable_googleapis_com:query_type_cells_seen_count{monitored_resource="bigtable_table", instance="{instance_id}", cluster="{cluster_id}"}[5m])) > 0)
    ```

-   **P99 Server Latency by App Profile and Query Type** (swap `0.99` for `0.95`
    or `0.50` as needed):

    ```promql
    histogram_quantile(0.99, sum by (le, app_profile, query_type) (rate(bigtable_googleapis_com:query_type_latencies_bucket{monitored_resource="bigtable_table", instance="{instance_id}", cluster="{cluster_id}"}[5m])))
    ```

-   **QPS by App Profile and Query Type**:

    ```promql
    sum by (app_profile, query_type) (rate(bigtable_googleapis_com:query_type_request_count{monitored_resource="bigtable_table", instance="{instance_id}", cluster="{cluster_id}"}[5m]))
    ```

-   **Row Scan Amplification Ratio** (`scanned_rows_count /
    returned_rows_count`; ratios >> `1.0` indicate broad scans discarded by
    filters):

    ```promql
    sum by (app_profile, query_type) (rate(bigtable_googleapis_com:query_type_scanned_rows_count{monitored_resource="bigtable_table", instance="{instance_id}", cluster="{cluster_id}"}[5m])) / (sum by (app_profile, query_type) (rate(bigtable_googleapis_com:query_type_returned_rows_count{monitored_resource="bigtable_table", instance="{instance_id}", cluster="{cluster_id}"}[5m])) > 0)
    ```

### Programmatic REST API Query

Query a `query_type` metric directly from the Cloud Monitoring v3 API when
automating triage outside the Google Cloud console:

```bash
TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null || gcloud auth print-access-token)"
curl -s -G \
  -H "Authorization: Bearer ${TOKEN}" \
  --data-urlencode 'filter=metric.type="bigtable.googleapis.com/query_type/request_count" AND resource.type="bigtable_table" AND resource.labels.instance="{instance_id}"' \
  --data-urlencode 'interval.startTime={start_time_rfc3339}' \
  --data-urlencode 'interval.endTime={end_time_rfc3339}' \
  "https://monitoring.googleapis.com/v3/projects/{project_id}/timeSeries"
```

## Diagnostic and Optimization Playbook

Map observed access pattern telemetry directly to root causes and remediation:

Observed Telemetry Pattern                                                              | Likely Root Cause                                                                              | Recommended Action
--------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------
Aggregate `ReadRows` P99 spikes while `QUERY_TYPE_POINT_READ` stays flat                | Multi-tenant contention or a burst of `SPARSE_READ` / `OTHER_READ` skewing averages            | Group by `app_profile` and `table` to confirm serving SLIs are healthy and isolate the offending job before resizing nodes.
High `QUERY_TYPE_SPARSE_READ`, low read efficiency (`sent_cells / cells_seen << 1.0`), or `scanned_rows >> returned_rows` | 1. Unbounded historical cell versions read. 2. Obsolete cells awaiting garbage collection compaction. 3. Value or regex filters discarding rows after scan. | 1. Add simple `cells_per_column_limit_filter` (e.g., `1` for latest version). 2. Tighten column-family garbage collection (`maxversions` / `maxage`). 3. Move selective predicates into row-key prefixes/ranges or a continuous materialized view.
Frequent `QUERY_TYPE_REVERSE_SCAN` or `QUERY_TYPE_REVERSE_SHORT_SCAN` with high latency | Reverse traversal carries extra storage overhead vs. forward lexicographical scans             | Invert timestamps in row keys (`Long.MAX_VALUE - ts` or `math.MaxInt64 - ts`) so latency-sensitive paths use fast forward `QUERY_TYPE_SHORT_SCAN`.
High-volume `QUERY_TYPE_POINT_READ` under strict tail-latency targets                   | Hot single-row lookups hitting disk/storage latency ceiling                                    | Group by `table` and `app_profile` to confirm point-read-dominant workloads, then qualify the cluster for the **in-memory tier** (Enterprise Plus edition, enabled at the cluster level and routed via a dedicated single-cluster routing app profile). Do not recommend it for bulk reads or range scans, which are ineligible; check [Bigtable In-Memory Tier](https://docs.cloud.google.com/bigtable/docs/in-memory-overview.md.txt) for current limitations and client requirements before enabling.
Periodic `QUERY_TYPE_BULK_READ` or `QUERY_TYPE_OTHER_READ` bursts raising serving latency | Batch analytics, feature hydration, or export scans competing for serving node CPU             | Group by `app_profile` to identify the batch job and route it through a dedicated app profile configured for **Data Boost** serverless compute.
Elevated `QUERY_TYPE_READ_WRITE` latency or CPU usage                                   | Heavy `CheckAndMutateRow` / `ReadModifyWriteRow` read-before-write overhead                    | Confirm single-cluster routing app profile; replace high-frequency counters with Bigtable aggregate column families.
High `QUERY_TYPE_UNKNOWN` QPS or latency share                                          | GoogleSQL for Bigtable queries, other unclassified RPCs (`PingAndWarm`, `SampleRowKeys`, `ReadChangeStream`, `GenerateInitialChangeStreamPartitions`, `PrepareQuery`), or failed Data API RPCs with non-OK status | Group `query_type/request_count` by `method` and check `bigtable.googleapis.com/server/error_count` first to rule out error spikes or non-SQL RPCs; if traffic is GoogleSQL, inspect the query in **Bigtable Studio** to detect full table scans and tighten `WHERE` clauses onto row-key prefixes or ranges.

> [!IMPORTANT] **Cost and Edition Awareness:** The Access patterns dashboard and
> `query_type/*` metrics are included at no extra cost in Enterprise and
> Enterprise Plus editions across all Bigtable regions. Before recommending paid
> optimizations (such as upgrading to Enterprise Plus for the in-memory tier or
> enabling Data Boost), refer users to
> [Bigtable Pricing](https://cloud.google.com/bigtable/pricing) and
> [Bigtable Locations](https://docs.cloud.google.com/bigtable/docs/locations.md.txt).

## Agent Triage and Remediation Checklist

Follow this validate-diagnose-fix-verify loop when investigating Bigtable
performance regressions with an agent:

-   [ ] **Segment latency and QPS**: Query `query_type/latencies` (P99, P95,
    P50) and `query_type/request_count` grouped by `app_profile`, `table`, and
    `query_type` to confirm whether core serving traffic is affected.
-   [ ] **Measure read efficiency**: Compute `sent_cells_count /
    cells_seen_count` and `scanned_rows_count / returned_rows_count`. Flag any
    app profile with efficiency significantly below `1.0` or rising
    `QUERY_TYPE_SPARSE_READ`.
-   [ ] **Rule out row-key hotspotting**: If write or point-read latency spikes
    without scan amplification, inspect **Key Visualizer** in the Google Cloud
    console and run `gcloud bigtable hot-tablets list {cluster_id}
    --instance={instance_id}`.
-   [ ] **Trace to application code**: Search the repository for the offending
    `app_profile` and `table` to locate the matching Bigtable client read/write
    call or filter chain.
-   [ ] **Propose and confirm remediation**: Present the targeted change (filter
    limit, garbage collection policy update, row-key redesign, Data Boost app
    profile, or in-memory tier enablement) and obtain explicit user confirmation
    before modifying any non-emulator Bigtable resource or configuration.
-   [ ] **Verify recovery**: Re-query `query_type/latencies` and read efficiency
    after deployment to confirm read efficiency trends toward `1.0` and tail
    latency stabilizes.

## External Resources

*   [Analyze Access Patterns](https://docs.cloud.google.com/bigtable/docs/access-patterns.md.txt)
*   [Bigtable Metrics](https://docs.cloud.google.com/bigtable/docs/metrics.md.txt)
*   [Bigtable In-Memory Tier](https://docs.cloud.google.com/bigtable/docs/in-memory-overview.md.txt)
*   [Bigtable Data Boost](https://docs.cloud.google.com/bigtable/docs/data-boost-overview.md.txt)
*   [Using Filters](https://docs.cloud.google.com/bigtable/docs/using-filters.md.txt)
*   [Garbage Collection Overview](https://docs.cloud.google.com/bigtable/docs/garbage-collection.md.txt)
*   [Bigtable Pricing](https://cloud.google.com/bigtable/pricing)
*   [Bigtable Locations](https://docs.cloud.google.com/bigtable/docs/locations.md.txt)
