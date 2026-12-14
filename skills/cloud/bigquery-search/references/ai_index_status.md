# AI index status and coverage

In BigQuery, use the `INFORMATION_SCHEMA.AI_INDEXES` view for index status and
coverage, the `INFORMATION_SCHEMA.AI_INDEX_COLUMNS` view for indexed columns,
and the regional `INFORMATION_SCHEMA.JOBS` view for background indexing job
costs. Qualify the index metadata views with the dataset, as in
``FROM `{project_id}.{dataset_id}`.INFORMATION_SCHEMA.AI_INDEXES``.

For full column schemas, see the
[`INFORMATION_SCHEMA.AI_INDEXES`](https://docs.cloud.google.com/bigquery/docs/information-schema-ai-indexes.md)
and
[`INFORMATION_SCHEMA.AI_INDEX_COLUMNS`](https://docs.cloud.google.com/bigquery/docs/information-schema-ai-index-columns.md)
documentation.

## Index status and column queries

Check whether the table has an AI index and whether it's ready:

```sql
SELECT index_name, index_status.index_state, index_status.message,
  disable_time, coverage_percentage, unindexed_row_count
FROM `{project_id}.{dataset_id}`.INFORMATION_SCHEMA.AI_INDEXES
WHERE table_name = '{table_name}';
```

Check which columns the index covers (for `AUTO COLUMNS`, this view lists every
column that BigQuery selected):

```sql
SELECT index_name, index_column_name
FROM `{project_id}.{dataset_id}`.INFORMATION_SCHEMA.AI_INDEX_COLUMNS
WHERE table_name = '{table_name}';
```

Replace `{project_id}` and `{dataset_id}` with your project and dataset IDs, and
replace `{table_name}` with the unqualified table name.

## Background job costs

Background indexing jobs have a `job_id` value prefixed with `gc_`. They use
on-demand slots billed like on-demand data manipulation language (DML) by
default, or the project's `BACKGROUND` reservation if assigned. Query the
regional `INFORMATION_SCHEMA.JOBS` view:

```sql
SELECT total_slot_ms, total_bytes_billed
FROM `{project_id}`.`region-{region}`.INFORMATION_SCHEMA.JOBS j
WHERE STARTS_WITH(job_id, 'gc_') AND j.project_id = '{project_id}'
  AND EXISTS (SELECT 1 FROM UNNEST(j.referenced_tables) t
    WHERE t.dataset_id = '{dataset_id}' AND t.table_id = '{table_name}');
```

Replace `{region}` with the dataset's BigQuery location (for example, `us` or
`us-central1`). You can also select `job_id`, `creation_time`, `reservation_id`,
or `total_bytes_processed`, or add `ORDER BY j.creation_time DESC` if needed.

## Reading the results

-   **No row**: no AI index exists, so two-argument `AI.SEARCH` fails. Check the
    `INFORMATION_SCHEMA.COLUMNS` view (`generation_expression` column) and the
    `INFORMATION_SCHEMA.VECTOR_INDEXES` view first. If an `AI.EMBED` column or
    vector index exists, `CREATE AI INDEX` fails, so use the `bigquery-ai-ml`
    skill instead.
-   **`disable_time` is not `NULL`**: the index is disabled and `AI.SEARCH`
    rejects queries on it, even if the `index_state` column is `ACTIVE` and the
    `coverage_percentage` column is 100. Report the `disable_time` value and
    propose a `DROP AI INDEX` statement before recreating the index (`CREATE AI
    INDEX` fails or skips while the disabled index still exists).
-   **`index_state` is `ERROR`**: indexing is blocked. Show the
    `index_status.message` value and don't promise complete results until the
    error is fixed.
-   **`coverage_percentage` is less than 100**: background indexing is still
    running. `AI.SEARCH` searches only already-indexed rows.
-   **`coverage_percentage` is 100**: indexing is up to date.
-   **`NULL` metrics**: the `coverage_percentage`, `unindexed_row_count`, and
    `total_logical_bytes` columns have a `NULL` value until statistics populate.
    Treat a `NULL` value as unknown, not ready, and check again later.
