# MCP Server Usage Reference

This document describes the Model Context Protocol (MCP) servers used for Google
Cloud networking observability.

## BigQuery MCP

BigQuery is supported by a remote MCP server that provides tools for automated
data management and analysis.

### Key Tools

-   **list_dataset_ids**: List BigQuery dataset IDs in a project.
-   **list_table_ids**: List table IDs in a BigQuery dataset.
-   **get_table_info**: Get schema and metadata for a specific table.
-   **execute_sql_readonly**: Run `SELECT` queries to analyze logs (such as, VPC Flow,
    Firewall) stored in BigQuery. This is the preferred tool for high-volume
    aggregations and trend analysis.

-   **get_query_results / cancel_job**: Poll asynchronous queries when
    `execute_sql_readonly` exceeds its 20-second `timeoutMs` and returns
    `jobComplete: false` with `jobId` and `location`, or abort a slow query.

### Usage Pattern

1.  Use `list_dataset_ids` to find the linked logging dataset name.
2.  Use `list_table_ids` on that dataset to find the relevant log view/table
    (for example, `_AllLogs` or `_Default`).
3.  Use `get_table_info` to verify field names (for example, `jsonPayload`
    versus `json_payload`).
4.  Run `execute_sql_readonly` with `dryRun: true` and a tight `timestamp`
    filter first to verify `totalBytesProcessed` before executing (confirming
    with the user before scanning large volumes); if the query returns
    `jobComplete: false` or a `pageToken`, poll with `get_query_results` rather
    than treating the partial response as empty.

## Cloud Logging MCP

The Cloud Logging MCP server provides access to log entries across various
Google Cloud resources.

### Key Tools

-   **list_log_entries**: Search and retrieve log entries using advanced
    filters.
-   **list_log_names**: Discover available logs in a project.

### Usage Pattern

-   Use for quick, real-time identification of recent events or exploratory
    analysis where BigQuery datasets are not linked.
-   Pass a single project in `resourceNames`, an explicit `timestamp` filter,
    `orderBy: "timestamp desc"` (the default is `"timestamp asc"`, which returns
    the oldest logs first), and specific `resource.type` / `logName` filters.
-   Never treat `entries: []` as zero matching logs while `nextPageToken` is
    present—retry with `pageToken` or narrow the time window and filter.

## NetworkManagement MCP

The Network Management MCP server allows for reachability analysis and path
diagnostics.

### Key Tools

-   **create_connectivity_test**: Start a simulated packet path analysis between
    two endpoints.
-   **get_connectivity_test**: Poll for the results of a running test.
-   **delete_connectivity_test**: Cleanup the test resource after analysis is
    complete.

### Usage Pattern

-   Use when static path analysis is needed to identify firewall or routing
    blocks.
-   **Confirmation & Collision-Safe Cleanup**: Disclose billing
    (non-`UNDETERMINED` test runs are billable past the monthly free tier) and
    get explicit user confirmation before calling `create_connectivity_test`.
    Use a unique randomized `testId` (`diag-<8-hex>`, <= 40 chars), and call
    `delete_connectivity_test` **only** if `create_connectivity_test` succeeded
    (never delete on `ALREADY_EXISTS` failure).

## Cloud Monitoring MCP

The Cloud Monitoring MCP server provides access to Cloud Monitoring metrics and
time-series data.

### Key Tools

-   **list_metric_descriptors**: Discover available metrics using filters.
-   **list_timeseries**: Retrieve aggregated data points for performance
    analysis (such as RTT or throughput).

### Usage Pattern

-   Use for analyzing performance trends, packet loss, and latency.
-   Use `ALIGN_PERCENTILE_50` (or `ALIGN_PERCENTILE_95`/`99`) for `DISTRIBUTION`
    metrics like RTT (`ALIGN_MEAN` is valid only for numeric `INT64`/`DOUBLE`
    metrics and fails with `400 INVALID_ARGUMENT` on `DISTRIBUTION` metrics).
