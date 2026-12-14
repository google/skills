# `AI.SEARCH` on AI-indexed tables

In BigQuery, `AI.SEARCH` returns the rows closest in meaning to a
natural-language query. On a table with an AI index, it searches across all
indexed columns, but only the rows that the index has already processed. Before
you rely on search results, check the index status
([AI index status and coverage](ai_index_status.md)).

For the full function signature, arguments, and output schema, see the
[`AI.SEARCH` reference](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/bigqueryml-syntax-ai-search.md).

## Syntax and usage rules

```sql
AI.SEARCH(
  TABLE `{project_id}.{dataset_id}.{table_name}`,  -- or (SELECT ... FROM ... WHERE ...)
  '{query_string}'
  [, top_k => {n}]
  [, options => '{options_json}']
)
```

-   **Two-argument form**: pass `TABLE {project_id}.{dataset_id}.{table_name}`
    (or a pre-filter subquery) first and the `STRING` query value second to
    search across all indexed columns. Omit the `column_to_search` argument on
    AI-indexed tables (for tables with an `AI.EMBED` generated column, use the
    three-argument form with the `bigquery-ai-ml` skill).
-   **`top_k` and `distance_type`**: set `top_k => {n}` (default `10`) to
    control the maximum rows returned. Omit the `distance_type` argument so
    `AI.SEARCH` uses the distance metric that matches the AI index.
-   **`options` JSON**: pass a named JSON-formatted `STRING`, such as
    `options => '{"fraction_lists_to_search": 0.2}'` (greater than `0` and up to
    `1.0`) or `options => '{"use_brute_force": true}'` (runs an exact search
    over already-indexed rows; unindexed rows are still skipped). Don't combine
    `fraction_lists_to_search` with `use_brute_force` set to `true`.
-   **Output columns**: `base` (`STRUCT` of the table or subquery columns) and
    `distance` (`FLOAT64`, smaller is closer).

## Subquery rules

-   Use only `SELECT` and `WHERE` on the base table (no joins or aggregation).
    In the `SELECT` list, select base table columns under their original names:
    BigQuery rejects functions, nested field expressions, and column aliases in
    `SELECT`, but allows functions in `WHERE`.
-   Query the table directly; BigQuery doesn't support logical views here.
-   Select every indexed column (`SELECT *` is simplest).
-   Put structured or numeric conditions, such as dates, prices, or categories,
    in the `WHERE` clause because the query string alone can't enforce them.
    Because an AI index doesn't store base table columns (including indexed
    columns), selective `WHERE` filters still post-filter retrieved candidates
    and can return fewer than `top_k` rows. If needed, increase the `top_k`
    argument.
-   Include every column you need in the subquery; the `base` output column
    contains only the columns that the subquery selects.

## Distance ranking and limits

-   Sort with `ORDER BY distance`, smallest first; don't rely on output order.
-   Use the `distance` column only to rank rows within one result. Don't compare
    it across queries, tables, or time, and don't use a fixed cutoff as a
    relevance threshold.

## Examples

Filter rows with a subquery (`SELECT *` keeps every indexed column):

```sql
SELECT base.listing_id, base.title, base.nightly_rate, distance
FROM AI.SEARCH(
  (SELECT * FROM mydataset.listings
   WHERE region = 'pacific' AND nightly_rate < 200),
  'quiet cabin near hiking trails',
  top_k => 25)
ORDER BY distance;
```

Join the results to another table outside `AI.SEARCH`:

```sql
SELECT s.base.note_id, a.author_name, s.distance
FROM AI.SEARCH(
  TABLE mydataset.research_notes, 'battery thermal management', top_k => 15) AS s
JOIN mydataset.authors AS a
  ON a.author_id = s.base.author_id
ORDER BY s.distance;
```
