# BigQuery AI index syntax and limits

Agent rules and limits for creating and deleting BigQuery AI indexes. For full
reference documentation, see
[Create and manage AI indexes](https://docs.cloud.google.com/bigquery/docs/ai-index.md),
[AI indexes overview](https://docs.cloud.google.com/bigquery/docs/ai-index-overview.md),
and the
[BigQuery DDL reference](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language.md#create_ai_index).

Show `CREATE AI INDEX` and `DROP AI INDEX` statements to the user; run them only
if the user explicitly asks.

## Create an AI index

```sql
CREATE AI INDEX [IF NOT EXISTS] {index_name}
ON `{project_id}.{dataset_id}.{table_name}` ({column_name} [, ...]);

-- Or let BigQuery select all eligible columns:
CREATE AI INDEX [IF NOT EXISTS] {index_name}
ON `{project_id}.{dataset_id}.{table_name}` (AUTO COLUMNS);
```

-   **`{index_name}`**: unqualified name only (no project or dataset prefix,
    because BigQuery always creates the index in the same project and dataset as
    the table); must be unique among all indexes on the table.
-   **Explicit columns** (recommended): indexes only the listed columns. If the
    user hasn't chosen columns or the `AUTO COLUMNS` option, inspect the table
    schema (sample a few rows if column names are unclear) to recommend columns
    to index for the user's task. List columns explicitly to exclude columns
    that don't describe the row (such as opaque IDs, UUIDs, hashes, codes, URLs,
    and raw logs) or when the table has more than 50 eligible columns. Place the
    most informative columns, such as a title, name, or summary, first.
-   **`AUTO COLUMNS`**: scans the table schema when the statement runs and
    selects all eligible top-level, non-repeated `STRING` columns. It doesn't
    cap the selection at 50: it fails if there are 0 eligible columns or more
    than 50 (requiring an explicit column list), and it can't be combined with
    named columns.
-   **`IF NOT EXISTS`**: skips creation only when an AI index with the same name
    already exists on the table. A differently named AI index on the table still
    causes an error.

## Delete an AI index

Deleting an indexed table also deletes its AI index. To delete an AI index
without deleting the table, propose `DROP AI INDEX [IF EXISTS]` (see the
[Clean up](../SKILL.md#clean-up) section in `SKILL.md` for syntax). With
`IF EXISTS`, the statement has no effect if no AI index with that name exists on
the table. Dropping an index removes it, so creating a new AI index on the table
later reindexes the table from scratch.

## Limits and gotchas

-   **Table and columns**: standard tables only (not views, materialized views,
    external, BigLake, or Apache Iceberg tables, or table snapshots). An index
    covers 1 to 50 top-level, non-repeated `STRING` columns; `ARRAY<STRING>`,
    `STRUCT`, `JSON`, `ObjectRef`, nested fields, other types, and pseudocolumns
    aren't supported.
-   **Table size**: at most 1,000,000 rows in an on-demand project when
    `CREATE AI INDEX` runs. To index up to 100,000,000 rows, create a
    reservation in the table's location (region or multi-region) and assign the
    table's project to it with `job_type` set to `BACKGROUND`.
-   **One index per table**: a table can have at most one AI index and can't
    also have a vector index or an `AI.EMBED` generated column.
-   **Cross-region replication**: datasets with cross-region replicas aren't
    supported.
-   **While indexed**: `CREATE OR REPLACE AI INDEX` and `ALTER AI INDEX` aren't
    supported, and you can't drop, rename, or change the type of an indexed
    column. To change indexed columns, drop the index and create a new one (the
    new index indexes the table again from scratch, leaving `AI.SEARCH` results
    incomplete until `coverage_percentage` reaches 100). Non-indexed columns can
    still be added, changed, or dropped, though newly added columns aren't
    indexed automatically. Drop the AI index before running
    `CREATE TABLE ... LIKE`, copying the table or copying data into it (`bq cp`
    or `CREATE TABLE ... COPY`), creating clones or snapshots, renaming the
    table (`ALTER TABLE ... RENAME TO`), or restoring from a snapshot
    (`CREATE [OR REPLACE] TABLE ... CLONE` or `bq cp`).
