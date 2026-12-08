---
name: bigtable-basics
metadata:
  version: "1.1.0"
  publisher: google
  category: Databases
description: >-
  Assists in provisioning instances/tables, designing performant schemas,
  querying data, and analyzing workload access patterns in Bigtable. Use when
  designing Bigtable row keys, configuring column families, writing SQL queries
  or client library code (Java, Go, Python) for Bigtable, diagnosing
  performance, latency, or hotspotting issues, analyzing Data API access
  patterns (`query_type` metrics, sparse reads, reverse scans, read efficiency),
  or qualifying workloads for the in-memory tier or Data Boost. Also use when
  provisioning Bigtable clusters using gcloud or cbt CLIs. Don't use for generic
  Cloud SQL administration.
---

# Bigtable Basics

This skill provides core workflows and guidance for administering and developing
with Google Bigtable.

## Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read [Usage Attribution](references/attribution.md). For commands executed
directly in the terminal (never in generated scripts, Terraform, or user code),
prefix `gcloud` with
`CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:bigtable-basics)"`
and append `agent-skills/1.0 (skill:bigtable-basics)` to `User-Agent` headers.

## Core Principles

-   **Control Plane vs. Data Plane:**
    -   Use **`gcloud`** for Control Plane operations: Manage Instances,
        Clusters, App Profiles, Backups and IAM. Create Tables, Logical Views,
        Materialized Views and Authorized Views.
    -   Use **`cbt`** for Data Plane operations: Update Tables, Column Families,
        and reading/writing data.
-   **Performance First:** Bigtable is a NoSQL database. Efficiency is tied to
    Row Key design. Always warn about Full Table Scans.
-   **Client Selection:** For production use cases, prefer **Java** or **Go**
    for their superior performance and feature coverage compared to other
    languages.
-   **Observability:** Choose diagnostic tools by failure mode because each
    surfaces a distinct layer of workload behavior:
    -   **Hotspotting:** **Always** mention **Key Visualizer** (via the Google
        Cloud console) as the primary diagnostic tool for hotspotting because it
        provides the most granular view of access patterns across row keys.
        Follow with the `hot-tablets` tool and table stats in `gcloud` CLI and
        `include-stats=full` under `cbt read` to diagnose slow queries.
    -   **Workload & Latency Triage (Access Patterns):** Use **Bigtable Access
        Patterns** (**Observability > Access patterns** in the Google Cloud
        console and `bigtable.googleapis.com/query_type/*` in Cloud Monitoring)
        to classify Data API traffic into 10 query types by cluster, table, or
        app profile, correlate P50/P95/P99 latency spikes to specific query
        shapes (such as `QUERY_TYPE_SPARSE_READ` or `QUERY_TYPE_REVERSE_SCAN`),
        measure read efficiency (`sent_cells_count / cells_seen_count`), and
        qualify workloads for the **in-memory tier** or **Data Boost**. See
        [access_patterns.md](references/access_patterns.md).

> [!IMPORTANT] **Safety Rule:** You MUST obtain explicit user confirmation before
> making non-emulator database changes. You MUST mention this safety requirement
> when providing commands or instructions that modify the database structure or
> data.

## Quick Recipes

### 1. Querying Data

Use SQL for complex transforms or aggregations and key-value APIs for simpler
query patterns. *Note: Use exact match, prefix (`_key LIKE 'myprefix%'`), or
range predicates on `_key` to avoid expensive unbounded scans. Recommend
explicit row ranges (`_key BETWEEN 'start' AND 'end'`) as a more performant
alternative to prefix matches where possible.*

If expensive scans (either unbounded or prefix or range queries scanning a large
range) are unavoidable due to multiple access patterns that can’t all be
accommodated in a single schema, consider one of these two options:

-   If the query will be used in user facing and/or latency sensitive
    applications, use continuous materialized views with keys optimized for the
    additional access patterns.
-   If secondary access patterns are infrequent, batch patterns like ETL, ML
    model training or analytical read-only tasks, use Bigtable Data Boost
    instead.

### 2. Manipulating Data

Use key-value APIs for insert, update, increment and delete operations. SQL API
is read-only.

### 3. Data Model Definition (DDL)

SQL API doesn't support DDL operations. Table creation, deletion, updates should
be made using gcloud CLI. Logical Views and Continuous Materialized Views are
defined as SQL queries but they must be created using gcloud CLI.

## Reference Guides

-   **CLI Operations**:
    -   [infrastructure_management.md](references/infrastructure_management.md):
        Provisioning instances, clusters, and table schemas.
    -   [cli_data_access.md](references/cli_data_access.md): Reading and writing
        data via the `cbt` CLI.
-   **Design & Discovery**:
    -   [schema_design.md](references/schema_design.md): Best practices for row
        keys and performance with tables and continuous materialized views.
    -   [dataplex.md](references/dataplex.md): Data catalog search for Bigtable
        assets.
-   **Observability & Troubleshooting**:
    -   [access_patterns.md](references/access_patterns.md): Analyzing Data API
        traffic by `query_type`, Cloud Monitoring metrics and PromQL queries,
        read efficiency triage, and qualifying workloads for the in-memory tier
        or Data Boost.
-   **Querying & Code**:
    -   [sql_guide.md](references/sql_guide.md): Querying structured row keys
        via SQL and CLI.
    -   [client_libraries.md](references/client_libraries.md): Patterns for
        high-performance Go/Java/Python code.

## Common Workflows

### Schema Evolution (DevOps)

1.  **Prefer Terraform** for production schema changes to prevent accidental
    data loss.
2.  For manual `cbt` changes, first check the existing state by listing the table's column families and GC policies before proposing any modifications:

    ```bash
    cbt ls {table}
    ```

    If modifications are needed, create the family or update the GC policy:

    ```bash
    cbt createfamily {table} {family}
    cbt setgcpolicy {table} {family} "maxversions=5 AND maxage=30d"
    ```

3.  Reference
    [infrastructure_management.md](references/infrastructure_management.md) for
    full syntax.

### Workload & Latency Triage (Access Patterns)

1.  Inspect **Observability > Access patterns** in the Google Cloud console (or
    query `bigtable.googleapis.com/query_type/*` in Cloud Monitoring) grouped by
    `app_profile` and `table` to isolate whether tail-latency spikes affect core
    `QUERY_TYPE_POINT_READ` serving traffic or stem from
    `QUERY_TYPE_SPARSE_READ`, `QUERY_TYPE_REVERSE_SCAN`, `QUERY_TYPE_BULK_READ`,
    or `QUERY_TYPE_OTHER_READ`.
2.  Compute read efficiency (`sent_cells_count / cells_seen_count`) and compare
    `scanned_rows_count` against `returned_rows_count` to detect filter overhead
    or uncollected garbage collection versions.
3.  Map the offending `app_profile` and `table` to targeted fixes (adding
    `cells_per_column_limit_filter`, tightening garbage collection policies,
    inverting row-key timestamps for forward scans, routing batch scans to Data
    Boost, or qualifying point-read workloads for a cluster's Enterprise Plus
    in-memory tier routed via a dedicated single-cluster routing app profile).
4.  Reference [access_patterns.md](references/access_patterns.md) for query-type
    decision heuristics, PromQL queries, and the optimization playbook.

## External Resources

*   [Cloud Bigtable Documentation](https://cloud.google.com/bigtable/docs)
*   [Analyze Access Patterns](https://docs.cloud.google.com/bigtable/docs/access-patterns.md.txt)
*   [Bigtable SQL Reference](https://cloud.google.com/bigtable/docs/googlesql-overview)
*   [cbt CLI Reference](https://cloud.google.com/bigtable/docs/cbt-reference)
*   [gcloud bigtable Reference](https://cloud.google.com/sdk/gcloud/reference/bigtable)
