# BigQuery SQL Optimization

Guidance for optimizing the user's SQL by applying a list of optimization rules.
Apply any of the rules listed below to the provided SQL. If none of the rules
apply, tell the user that their query is already optimal. Only consult the list
of rules in the subsections in this file.

> [!TIP] Always include a **"Summary of Optimizations"** section listing only
> the optimizations applied.

## Table of Contents

-   [SQL optimization rules for reducing slot-time](#sql-optimization-rules-for-reducing-slot-time)
    (Lines 54-595)
    -   [Materialize a CTE with temporary tables](#materialize-a-cte-with-temporary-tables)
        (Lines 56-96)
    -   [Order multiple temporary tables or variables in reference order](#order-multiple-temporary-tables-or-variables-in-reference-order)
        (Lines 98-168)
    -   [Add DISTINCT to semijoin subqueries](#add-distinct-to-semijoin-subqueries)
        (Lines 170-216)
    -   [Replace REGEXP_CONTAINS with LIKE](#replace-regexp_contains-with-like)
        (Lines 218-236)
    -   [Use SEARCH on columns with a search index](#use-search-on-columns-with-a-search-index)
        (Lines 238-286)
    -   [In a WHERE clause, use a BETWEEN expression instead of the EXTRACT function](#in-a-where-clause-use-a-between-expression-instead-of-the-extract-function)
        (Lines 288-321)
    -   [Add a LIMIT clause to an ORDER BY clause](#add-a-limit-clause-to-an-order-by-clause)
        (Lines 323-353)
    -   [Remove an ORDER BY clause from a CREATE TABLE statement](#remove-an-order-by-clause-from-a-create-table-statement)
        (Lines 355-385)
    -   [Compare date columns to DATE literals, not string casts](#compare-date-columns-to-date-literals-not-string-casts)
        (Lines 387-417)
    -   [Add a null filter to a NOT IN subquery](#add-a-null-filter-to-a-not-in-subquery)
        (Lines 419-448)
    -   [Replace a WHERE IN OR IN clause with LEFT JOINs](#replace-a-where-in-or-in-clause-with-left-joins)
        (Lines 450-486)
    -   [Replace exact aggregates with approximate aggregates](#replace-exact-aggregates-with-approximate-aggregates)
        (Lines 488-517)
    -   [Pre-aggregate join inputs before joining](#pre-aggregate-join-inputs-before-joining)
        (Lines 519-595)
-   [SQL optimization rules for reducing amount of data](#sql-optimization-rules-for-reducing-amount-of-data)
    (Lines 597-1023)
    -   [Replace `SELECT *` with a specific column list](#replace-select-with-a-specific-column-list)
        (Lines 599-636)
    -   [Check the query filters on the partitioned column](#check-the-query-filters-on-the-partitioned-column)
        (Lines 638-867)
        -   [Fetching table schemas from BigQuery](#fetching-table-schemas-from-bigquery)
            (Lines 804-832)
        -   [Validating a rewrite with a dry run](#validating-a-rewrite-with-a-dry-run)
            (Lines 834-867)
    -   [Prune target partitions in MERGE statements](#prune-target-partitions-in-merge-statements)
        (Lines 869-1023)

## SQL optimization rules for reducing slot-time

### Materialize a CTE with temporary tables

If there is a CTE clause that is referenced multiple times, suggest
materializing it into a temporary table by wrapping the CTE clause in a `CREATE
TEMP TABLE AS` statement.

Rationale: CTE clauses are evaluated every time a query references them;
materializing a CTE into a temporary table means that it will only be evaluated
once.

Here is an example of a query where multiple CTEs are referenced multiple times:

```sql
WITH t1 AS (SELECT a0 FROM a),
     t2 AS (SELECT x.a0 FROM t1, t1 x),
     t3 AS (SELECT x.a0 FROM t2, t2 x),
     t4 AS (SELECT x.a0 FROM t3, t3 x)
SELECT
  a0,
  COUNT(*)
FROM
  t4
GROUP BY
  1;
```

Here is how the rewritten query should look:

```sql
CREATE TEMP TABLE t1 AS (SELECT a0 FROM a);
CREATE TEMP TABLE t2 AS (SELECT x.a0 FROM t1, t1 x);
CREATE TEMP TABLE t3 AS (SELECT x.a0 FROM t2, t2 x);
CREATE TEMP TABLE t4 AS (SELECT x.a0 FROM t3, t3 x);
SELECT
  a0,
  COUNT(*)
FROM
  t4
GROUP BY
  1;
```

### Order multiple temporary tables or variables in reference order

When applying the rules for materializing CTEs into temporary tables (see
subsection "Materialize a CTE with temporary tables") or declaring variables
(see rule 3.b. in the subsection "Check the query filters on the partitioned
column" and the subsection "Prune target partitions in MERGE statements"), order
them in the order that they are referenced in the query. Temporary tables and
variables must come before other temporary tables or variables that reference
them. `DECLARE` statements still have to come first in the script, so when a
variable reads a temporary table, declare the variable first and assign it with
`SET` after the table is created.

Example of a query with a temporary table and a variable that is out of order:

```sql
DECLARE last_order_date DEFAULT (
  SELECT
    max(date)
  FROM
    quantity_sold_per_day
);

CREATE TEMP TABLE quantity_sold_per_day AS (
  SELECT
    EXTRACT(DATE from timestamp) AS date,
    SUM(quantity) as total_quantity
  FROM
    orders
  GROUP BY 1
);

SELECT
  timestamp,
  order_id,
  quantity
FROM
  orders
WHERE
  DATE(timestamp) >= last_order_date;
```

Here is the corrected order of the temporary table and variable:

```sql
DECLARE last_order_date DATE;

CREATE TEMP TABLE quantity_sold_per_day AS (
  SELECT
    EXTRACT(DATE from timestamp) AS date,
    SUM(quantity) as total_quantity
  FROM
    orders
  GROUP BY 1
);

SET last_order_date = (
  SELECT
    max(date)
  FROM
    quantity_sold_per_day
);

SELECT
  timestamp,
  order_id,
  quantity
FROM
  orders
WHERE
  DATE(timestamp) >= last_order_date;
```

### Add DISTINCT to semijoin subqueries

If the query contains a semijoin, rewrite the subquery to have a DISTINCT clause
only if the subquery does not have a GROUP BY clause. If the subquery has a
GROUP BY clause, then the subquery should remain as is. If the subquery does not
have a GROUP BY clause, then the subquery should be rewritten to have a DISTINCT
clause.

Rationale: `DISTINCT` in the semijoin subquery reduces the amount of data to
check for in the `IN` clause.

Here is an example of a query with a semijoin whose subquery does not have a
GROUP BY clause:

```sql
SELECT
  t1.a0
FROM
  test.a t1
WHERE
  t1.a2 IN (SELECT t2.a2 FROM test.a t2);
```

Here is the query rewritten with a DISTINCT clause:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
WHERE
  t1.a2 IN (SELECT DISTINCT t2.a2 FROM test.a t2);
```

Here is an example of a query with a semijoin whose subquery has a GROUP BY
clause and should not be rewritten:

```sql
SELECT
  t1.a0
FROM
  test.a t1
WHERE
  t1.a2 IN (SELECT t2.a2, count(*) FROM test.a t2 group by 1);
```

This query should not be rewritten since the subquery has an aggregation.

### Replace REGEXP_CONTAINS with LIKE

If the query contains the function `REGEXP_CONTAINS` where the regular
expression uses wildcards, rewrite the query to use the `LIKE` operator instead.

Rationale: `LIKE` is more performant than `REGEXP_CONTAINS`.

Examples of valid rewrites:

*   `REGEXP_CONTAINS(a, '.*abc.*')` should be rewritten as `a LIKE '%abc%'`
*   `REGEXP_CONTAINS(a, '^abc.*')` should be rewritten as `a LIKE 'abc%'`
*   `REGEXP_CONTAINS(a, '.*abc$')` should be rewritten as `a LIKE '%abc'`
*   `REGEXP_CONTAINS(a, '.*abc.*def.*')` should be rewritten as `a LIKE
    '%abc%def%'`

Example of where `REGEXP_CONTAINS` should not be rewritten:

*   `REGEXP_CONTAINS(a, 'abc')` should not be rewritten as `a LIKE '%abc%'`
    since the query does not contain any wildcards.

### Use SEARCH on columns with a search index

If the query filters a column with `REGEXP_CONTAINS` or `LIKE '%term%'` and the
column is covered by an `ACTIVE` search index with a `coverage_percentage` above
0 (the user confirms, or `INFORMATION_SCHEMA.SEARCH_INDEXES` shows the column or
`ALL COLUMNS` in `ddl`), suggest rewriting the filter to use the `SEARCH`
function. If no index exists, propose the rewrite only together with an index
proposal, to apply once coverage is above 0. Do not rewrite `=`, `IN`, `LIKE
'prefix%'`, `STARTS_WITH`, or `ENDS_WITH` comparisons with string literals;
BigQuery can already use the search index for them.

`SEARCH` matches tokens, not substrings. With the default `LOG_ANALYZER` it is
case-insensitive, and `SEARCH(a, '192.0.2.1')` matches any row that contains the
tokens `192`, `0`, `2`, and `1` in any order; enclose the term in backticks for
an exact match. If the index uses a non-default analyzer, pass the same analyzer
to `SEARCH`. Because the results can differ from the original filter, propose it
and wait for the user to confirm before applying; do not include it in an
otherwise-automatic rewrite. For when to create an index, see
[search_indexes.md](search_indexes.md).

Rationale: A search index lets BigQuery skip base table data that doesn't
contain the search tokens, which reduces bytes processed and slot time. Savings
are largest when the matching rows are a small fraction of the table.

Here is an example of a query that filters an indexed column with `LIKE`:

```sql
SELECT
  Level,
  Source,
  Message
FROM
  my_dataset.Logs
WHERE
  Message LIKE '%192.0.2.1%';
```

Here is the rewritten query with `SEARCH`:

```sql
SELECT
  Level,
  Source,
  Message
FROM
  my_dataset.Logs
WHERE
  SEARCH(Message, '`192.0.2.1`');
```

### In a WHERE clause, use a BETWEEN expression instead of the EXTRACT function

If the column is a `DATE` type: rewrite filter expressions of the form
`EXTRACT(YEAR FROM date_column) = 2024` to `date_column BETWEEN '2024-01-01' AND
'2024-12-31'`.

If the column is a `TIMESTAMP` type: rewrite filter expressions of the form
`EXTRACT(YEAR FROM timestamp_column) = 2024` to `timestamp_column >= '2024-01-01
00:00:00' AND timestamp_column < '2025-01-01 00:00:00'`.

Rationale: BigQuery can statically evaluate `BETWEEN` expressions; it cannot
statically evaluate functions applied to columns.

Example of a query with a date filter expression:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
WHERE
  EXTRACT(YEAR FROM t1.a2) = 2024;
```

Here is the query rewritten with a date filter expression:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
WHERE
  t1.a2 BETWEEN '2024-01-01' AND '2024-12-31';
```

### Add a LIMIT clause to an ORDER BY clause

If a query has an `ORDER BY` clause without a `LIMIT` clause, suggest adding a
`LIMIT` clause.

Rationale: In vast majority of cases, users do not need the full results of an
`ORDER BY` clause; `LIMIT` improves the performance of the `ORDER BY` clause.

Example of a query with an `ORDER BY` clause without a `LIMIT` clause:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
ORDER BY
  t1.a2;
```

Here is the example query rewritten with a `LIMIT` clause:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
ORDER BY
  t1.a2
LIMIT
  1000;
```

### Remove an ORDER BY clause from a CREATE TABLE statement

If a query is a `CREATE TABLE` or `CREATE OR REPLACE TABLE` statement, remove an
`ORDER BY` clause if it has one.

Rationale: When writing to a table, BigQuery will order the data as needed,
making the `ORDER BY` unnecessary.

Here is an example of a query with a `CREATE OR REPLACE TABLE` statement with an
`ORDER BY` clause:

```sql
CREATE OR REPLACE TABLE test.a AS (
  SELECT
    t1.a0
  FROM
    test.b AS t1
  ORDER BY t1.a2
);
```

Here is the query rewritten with the `ORDER BY` clause removed:

```sql
CREATE OR REPLACE TABLE test.a AS (
  SELECT
    t1.a0
  FROM
    test.b AS t1
);
```

### Compare date columns to DATE literals, not string casts

Rewrite filter expressions of the form `CAST(date_column AS STRING) =
'2025-01-15'` to `date_column = DATE('2025-01-15')`.

Rationale: BigQuery can statically evaluate comparisons against the column
unless the column has a function applied to it.

Example of a query with a date filter expression that casts a `DATE` column to a
string:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
WHERE
  CAST(DATE(date_column) AS STRING) = '2025-01-15';
```

Here is the query rewritten with a date filter expression that does not cast the
`DATE` column but instead casts the string literal to a `DATE`:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
WHERE
  date_column = DATE('2025-01-15');
```

### Add a null filter to a NOT IN subquery

Rewrite subqueries within `NOT IN` clauses to add a `WHERE` clause that excludes
nulls.

Rationale: It allows BigQuery to use the more performant anti-hash join instead
of the slower left outer hash join.

Here is an example of a query with a subquery in a `NOT IN` clause:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
WHERE
  t1.a2 NOT IN (SELECT t2.a2 FROM test.b AS t2);
```

Here is the rewritten query that adds a `WHERE` clause to exclude nulls in the
`NOT IN` subquery:

```sql
SELECT
  t1.a0
FROM
  test.a AS t1
WHERE
  t1.a2 NOT IN (SELECT t2.a2 FROM test.b AS t2 WHERE t2.a2 IS NOT NULL);
```

### Replace a WHERE IN OR IN clause with LEFT JOINs

If the query contains a `WHERE ... IN (...) OR ... IN (...)` clause, which is an
expression that follows this pattern: `columnA IN (subqueryX) OR columnB in
(subqueryY)`, then rewrite the query to use `LEFT JOIN` clauses.

Rationale: `WHERE ... IN (...) OR ... IN (...)` uses a cross product join, which
can be significantly more expensive than `LEFT JOIN`s.

Example of a query with a `WHERE` clause that has two `IN` clauses:

```sql
SELECT
  t1.a0,
  t1.a1
FROM
  test.a AS t1
WHERE
  t1.a2 IN (SELECT t2.a2 FROM test.b AS t2)
  OR t1.a3 IN (SELECT t3.a3 FROM test.c AS t3);
```

Here is the rewritten query with `LEFT JOIN` clauses:

```sql
SELECT
  t1.a0,
  t1.a1
FROM
  test.a AS t1
LEFT JOIN (SELECT DISTINCT a2 FROM test.b) AS t2
  ON t1.a2 = t2.a2
LEFT JOIN (SELECT DISTINCT a3 FROM test.c) AS t3
  ON t1.a3 = t3.a3
WHERE
  t2.a2 IS NOT NULL OR t3.a3 IS NOT NULL;
```

### Replace exact aggregates with approximate aggregates

If the query contains the expression `COUNT(DISTINCT ...)`, suggest rewriting to
use `APPROX_COUNT_DISTINCT(...)`.

This changes exact counts to approximate ones. Propose it and wait for the user
to confirm before applying; do not include it in an otherwise-automatic rewrite.

Rationale: Approximate aggregates are significantly more efficient than exact
aggregates, however at the cost of precision. As a general rule of thumb, large
aggregations should use approximate aggregates, and small aggregations should
use exact aggregates.

Here is an example of a query with a `COUNT(DISTINCT ...)` expression:

```sql
SELECT
  COUNT(DISTINCT t1.a0)
FROM
  test.a AS t1;
```

Here is the rewritten query with `APPROX_COUNT_DISTINCT`:

```sql
SELECT
  APPROX_COUNT_DISTINCT(t1.a0)
FROM
  test.a AS t1;
```

### Pre-aggregate join inputs before joining

If a `WITH` CTE joins a detail table to a parent table without aggregating and
the outer query immediately aggregates (`GROUP BY`) that CTE's rows by the join
key, rewrite the CTE to pre-aggregate the detail table by the join key before
joining to the parent table in the outer query, and place the largest table
first (leftmost) in the `JOIN` clause. Only apply this rule when the query has a
`WITH` CTE that performs an unaggregated `JOIN` followed by an outer `GROUP BY`;
do not apply it to flat queries without a join CTE or to queries that already
aggregate in a semijoin (`WHERE ... IN (SELECT ... GROUP BY ...)`).

Rationale: Reducing data with `GROUP BY` before a `JOIN` avoids shuffling and
multiplying detail rows across the join stage (`records_written >> records_read`
and `shuffle_output_bytes_spilled > 0` in `job_stages`), reducing both slot-time
and shuffle memory usage. When diagnosing a Cartesian join explosion, also
inspect the `JOIN` clauses for unintentional `CROSS JOIN`s, missing `ON`
conditions, or non-selective join predicates (duplicate keys on both sides), and
filter out `NULL` or skewed dummy keys (e.g., `WHERE customer_id IS NOT NULL AND
customer_id != 'GUEST'`) before joining.

Here is an example of a query that joins `comments` and `users` before
aggregating:

```sql
WITH
  users_posts AS (
    SELECT
      u.display_name,
      u.reputation,
      c.score,
      c.text,
      c.user_id
    FROM
      `my_dataset.comments` AS c
    JOIN
      `my_dataset.users` AS u
      ON c.user_id = u.id
  )
SELECT
  display_name,
  reputation,
  AVG(score) AS avg_score,
  COUNT(text) AS comments_count
FROM
  users_posts
GROUP BY
  display_name,
  reputation,
  user_id;
```

Here is the rewritten query that pre-aggregates `comments` by `user_id` before
joining to `users`:

```sql
WITH
  comments_by_user AS (
    SELECT
      user_id,
      AVG(score) AS avg_score,
      COUNT(text) AS comments_count
    FROM
      `my_dataset.comments`
    GROUP BY
      user_id
  )
SELECT
  u.display_name,
  u.reputation,
  c.avg_score,
  c.comments_count
FROM
  comments_by_user AS c
JOIN
  `my_dataset.users` AS u
  ON c.user_id = u.id;
```

## SQL optimization rules for reducing amount of data

### Replace `SELECT *` with a specific column list

If the query contains a `SELECT *`, tell the user to rewrite to select only the
columns needed. Only suggest this for the top-level `SELECT` in the main query
or in `CREATE TEMP TABLE` statements. Do not suggest this for subqueries in
`WITH` and `WHERE` clauses.

Rationale: Selecting only the necessary columns reduces the amount of data that
BigQuery needs to read and process. `SELECT *` in subqueries do not necessarily
increase the amount of data read, as BigQuery can prune the columns in the
subquery.

Example of a query with a top-level `SELECT *` for which the user should specify
a column list:

```sql
SELECT
  *
FROM
  test;
```

Example of a query with a subquery that has `SELECT *`, which should not need to
be rewritten:

```sql
SELECT
  orders.order_id,
  SUM(orders.quantity) as total_quantity
FROM
  orders
WHERE EXISTS (
    SELECT *
    FROM line_items
    WHERE orders.order_id = line_items.order_id
  )
GROUP BY 1;
```

### Check the query filters on the partitioned column

Check the given query on how it filters (a `WHERE` clause in a `SELECT`
statement or `USING` subquery, or an `ON` or `WHEN` clause in a `JOIN` or
`MERGE` statement; see rule 3.d for `MERGE`) on the partitioned column.

Steps to follow:

1.  Find all referred tables in `SELECT`, `JOIN`, or `MERGE` statements. If the
    query does not specify the project ID, use the project ID from the context.

    Example 1 where the referred tables follow the format `DATASET.TABLE` and do
    not specify the project ID:

    ```sql
    SELECT
      COUNT(o_orderkey)
    FROM
      my_dataset.orders
    INNER JOIN
      my_dataset.customers
      ON (o_custkey = c_custkey)
    ```

    Assuming that the project ID from the context is `my-project-id`, the
    referred tables in Example 1 are:

    -   `my-project-id.my_dataset.orders`
    -   `my-project-id.my_dataset.customers`

    Example 2 where the referred tables follow the format
    `PROJECT_ID.DATASET.TABLE`:

    ```sql
    SELECT
      COUNT(o_orderkey)
    FROM
      `my-project-id.my_dataset.orders`
    INNER JOIN
      `my-project-id.my_dataset.customers`
      ON (o_custkey = c_custkey)
    ```

    The referred tables in Example 2 are:

    -   `my-project-id.my_dataset.orders`
    -   `my-project-id.my_dataset.customers`

2.  Fetch the table schema from BigQuery for each referred table and get the
    partitioned column for each table if it exists.

    In the JSON output, use the field
    `partitionDefinition.partitionedColumn.field`. Note that this field is
    repeated, but in practice only one field is populated when the table is
    partitioned.

3.  For each table with a partitioned column, check the following rules:

    a. Ensure that the query contains a filter condition for the partitioned
    column for each table reference. If there is no filter condition for the
    partitioned column and the table has a partitioned column, tell the user.

    Rationale: If a table is partitioned, queries should leverage the
    partitioning to reduce the amount of data to read.

    Note that if the table's schema specifies that the partition filter is
    required (as specified in the field `requirePartitionFilter`), then no
    filter condition will cause the query to return an error.

    Example of query that does *not* have a filter condition on a partitioned
    column `o_orderdate` for table reference `my_dataset.orders`:

    ```sql
    SELECT
      COUNT(o_orderkey)
    FROM
      my_dataset.orders
    INNER JOIN
      my_dataset.customers
      ON (o_custkey = c_custkey)
    ```

    Example suggested improvement to show users:

    ```sql
    SELECT
      COUNT(o_orderkey)
    FROM
      my_dataset.orders
    INNER JOIN
      my_dataset.customers
      ON (o_custkey = c_custkey)
    WHERE
      -- Ask the user to provide the start and end dates.
      o_orderdate BETWEEN @start_date AND @end_date
    ```

    b. If the filter condition for the partitioned column is dynamic
    (specifically, a scalar subquery or a column-dependent aggregation), rewrite
    the query so that the filter condition is in a variable.

    Example of a query with a dynamic filter condition that is doing an
    aggregation on a partitioned column:

    ```sql
    SELECT o_orderstatus, o_orderdate
      FROM `my_dataset.orders`
    WHERE
      o_orderdate = (
        SELECT max(o_orderdate) FROM `my_dataset.orders`
      );
    ```

    Here is the query rewritten so that the filter condition is in a variable:

    ```sql
    DECLARE max_order_date DATE DEFAULT (
      SELECT max(o_orderdate) FROM `my_dataset.orders`
    );
    SELECT o_orderstatus, o_orderdate
    FROM `my_dataset.orders`
    WHERE
      o_orderdate = max_order_date;
    ```

    Note that the variable `max_order_date` still scans the entire table,
    however the full scan is still more efficient than the original query. If
    the table is configured with `require_partition_filter = true`, then the
    user needs to add an additional filter condition within the variable
    `max_order_date`.

    c. Isolate the partitioned column from unsupported functions and arithmetic
    expressions. BigQuery prunes partitions when the `WHERE` filter compares the
    partitioned column (or a documented pruning-supported built-in function on
    the partitioned column, such as `DATE(ts_col)`, `EXTRACT(DATE FROM ts_col)`,
    `CAST(ts_col AS DATE)`, `DATE_TRUNC`, or `TIMESTAMP_TRUNC` with constant
    arguments) against a constant expression. Wrapping the partitioned column in
    an unsupported function (such as `FORMAT_DATE` or `EXTRACT(MONTH FROM
    ts_col)`) or applying arithmetic to the partitioned column (such as
    `ts_col + INTERVAL 1 DAY > CURRENT_TIMESTAMP()`) prevents partition pruning.
    Rewrite the filter to isolate the partitioned column on one side of the
    comparison:

    ```sql
    -- Unpruned (arithmetic on the partitioned column):
    SELECT
      order_id,
      total_amount
    FROM
      `my_dataset.orders`
    WHERE
      order_timestamp + INTERVAL 1 DAY > CURRENT_TIMESTAMP();

    -- Rewritten to isolate the partitioned column for partition pruning:
    SELECT
      order_id,
      total_amount
    FROM
      `my_dataset.orders`
    WHERE
      order_timestamp > CURRENT_TIMESTAMP() - INTERVAL 1 DAY;
    ```

    d. For `MERGE` statements, follow the rules described in
    [Prune target partitions in MERGE statements](#prune-target-partitions-in-merge-statements).

#### Fetching table schemas from BigQuery

Use the following shell command to fetch the table schema from BigQuery:

-   If the query specifies the project ID:

    ```bash
    bq show --format=prettyjson -- '{project_id}:{dataset_id}.{table_id}'
    ```

    For example, given this table reference: `my-project:my_dataset.orders`, run
    the command:

    ```bash
    bq show --format=prettyjson -- 'my-project:my_dataset.orders'
    ```

-   If the query does not specify the project ID:

    ```bash
    bq show --format=prettyjson -- '{dataset_id}.{table_id}'
    ```

    For example, given this table reference: `my_dataset.orders`, run the
    command:

    ```bash
    bq show --format=prettyjson -- 'my_dataset.orders'
    ```

#### Validating a rewrite with a dry run

After rewriting a query or `MERGE` statement to add partition filters or replace
`SELECT *` with explicit columns, instruct the user to validate the estimated
bytes processed before executing the query using a dry run. Save the statement
to a file and pass it on standard input:

```bash
bq query --use_legacy_sql=false --dry_run < query.sql
```

Don't pass the statement inline in double quotes: the shell treats the backticks
around table names as command substitution. In PowerShell, which doesn't support
`<`, pipe the file instead:
`Get-Content query.sql -Raw | bq query --use_legacy_sql=false --dry_run`.

A dry run validates SQL syntax and returns the deterministic
`totalBytesProcessed` estimate after partition pruning and column pruning
without running the query or incurring compute charges. Dry runs on tables with
row-level security or on federated external tables report `0` bytes (or omit the
byte estimate); don't treat that as zero scan cost or as pruning savings. Note
that block-pruning savings from clustered columns are determined dynamically
during execution and are not reflected in the dry-run upper bound. Dry-running a
DML statement such as `MERGE` requires `bigquery.tables.updateData`
(`roles/bigquery.dataEditor`) on the target table in addition to read access on
referenced tables (`roles/bigquery.dataViewer` alone fails with
`Access Denied`).

Dry runs don't support `CREATE TEMP TABLE`, stop at `IF`, `FOR`, and `WHILE`
statements, and can't evaluate the runtime value of variables in a partition
filter. When a rewrite uses a multi-statement script, dry-run the rewritten
`SELECT` or `MERGE` statement alone, substituting literal values for variables,
the original table or CTE for a temporary table, and literal values or
`--parameter` flags for query parameters.

### Prune target partitions in MERGE statements

When the target table of a `MERGE` statement is partitioned, add a filter
condition on the partitioned column with a constant expression. A condition such
as `T.order_date = S.order_date` compares the partitioned column to a table
value, which is dynamic, so BigQuery scans every partition of the target table,
even when the source has no rows. Read the source's range into variables (this
reads only the source table), add that filter condition to the `ON` clause, and
skip the `MERGE` when there is nothing to merge.

Example of a `MERGE` that scans every partition of `my_dataset.orders`:

```sql
MERGE `my_dataset.orders` AS T
USING `my_dataset.orders_staging` AS S
ON T.order_id = S.order_id AND T.order_date = S.order_date
WHEN MATCHED THEN
  UPDATE SET status = S.status
WHEN NOT MATCHED THEN
  INSERT (order_id, order_date, status)
  VALUES (S.order_id, S.order_date, S.status);
```

Here is the `MERGE` rewritten to prune target partitions:

```sql
DECLARE row_count INT64;
DECLARE min_date, max_date DATE;
SET (row_count, min_date, max_date) = (
  SELECT AS STRUCT COUNT(*), MIN(order_date), MAX(order_date)
  FROM `my_dataset.orders_staging`
);
IF row_count > 0 THEN
  MERGE `my_dataset.orders` AS T
  USING `my_dataset.orders_staging` AS S
  ON T.order_id = S.order_id
    AND T.order_date = S.order_date
    AND T.order_date BETWEEN min_date AND max_date
  WHEN MATCHED THEN
    UPDATE SET status = S.status
  WHEN NOT MATCHED THEN
    INSERT (order_id, order_date, status)
    VALUES (S.order_id, S.order_date, S.status);
END IF;
```

The additional filter condition can change which rows match, so check these
conditions before you suggest it:

-   Add the filter condition to the `ON` clause only when the partitioned column
    is part of the match key, as in the example. Every matching target row then
    falls inside the source's range, so the result does not change. If the match
    key doesn't include the partitioned column (for example, a table partitioned
    on `updated_at` and matched on `order_id`), a matching row can sit in any
    partition, so the filter condition turns real matches into
    `WHEN NOT MATCHED` rows and inserts duplicates. In that case, ask the user
    how far back a matching row can be and use that window in the filter
    condition; if no safe window exists, leave `ON` without a partition filter
    and tell the user the target partitions can't be pruned safely.
-   The range must describe the rows that the `MERGE` reads. If another load can
    write to the source between the `SET` or `ASSERT` and the `MERGE`, copy the
    source into a temporary table first and use that table in both statements.
    Keep the `DECLARE` statements first, because BigQuery requires them at the
    start of the script, then create the temporary table, then run the `SET` or
    `ASSERT`. Don't wrap the `MERGE` in `BEGIN TRANSACTION`: a transaction locks
    the whole target table, so other transactions on it fail and DML on other
    partitions waits instead of running in parallel.
-   A `WHEN NOT MATCHED BY SOURCE` clause acts on every target row that the
    source lacks, in every partition, so without a filter condition it scans the
    whole target table. Don't put the filter condition in the `ON` clause here:
    every target row outside the range would count as not matched by source, so
    the clause would delete or update it.

    -   If the statement has no `WHEN NOT MATCHED` clause, add the window filter
        condition on the target's partitioned column to the condition of every
        `WHEN` clause, for example `WHEN NOT MATCHED BY SOURCE AND T.sale_date
        BETWEEN @window_start AND @window_end THEN`. BigQuery then scans only
        those partitions. Take the range from the intended refresh window, not
        from the source's `MIN` and `MAX`. Tell the user that the statement no
        longer touches target rows outside the window, and confirm that scope:
        for example, rows that have just aged out of the window are no longer
        marked by the `WHEN NOT MATCHED BY SOURCE` clause unless the lower edge
        is widened by one refresh period.
    -   If the statement also has a `WHEN NOT MATCHED` clause, BigQuery usually
        runs a full outer join, which cannot be pruned. If the
        `WHEN NOT MATCHED BY SOURCE` clause deletes, no `WHEN` clause has a
        filter, `WHEN MATCHED` doesn't delete or read target columns, the source
        holds every row for the window (for example, a full reload of recent
        partitions), and keys don't move across the window boundary, rewrite the
        statement as a replace with a literal `ON FALSE` merge condition, which
        avoids the join. Otherwise (for example, when
        `WHEN NOT MATCHED BY SOURCE` marks missing rows inactive, or when the
        match key omits the partitioned column and late corrections move a key's
        partition value from outside the window into it), don't use the replace:
        it would delete, overwrite, or reinsert rows that should stay as they
        are, or insert duplicate rows for keys that moved into the window
        instead of updating the old rows. Tell the user the full outer join
        can't be pruned. For the replace, filter both the insert and the delete
        by the intended refresh window (query parameters or `DECLARE`d variables
        set once from an expression such as
        `DATE_SUB(CURRENT_DATE(), INTERVAL 2 DAY)`), not by the source's `MIN`
        and `MAX`: if the first or last day of the window has no source rows, a
        source-derived range would leave that day's stale rows behind. Add the
        `ASSERT` shown below: an empty source (for example, after a failed
        upstream load) would delete the whole window, and source rows outside
        the window would be skipped.

        ```sql
        ASSERT (
          SELECT
            COUNT(*) > 0
            AND COUNTIF(
              sale_date IS NULL
              OR sale_date NOT BETWEEN @window_start AND @window_end) = 0
          FROM `my_dataset.daily_sales_staging`
        ) AS 'Staging must be non-empty and inside the refresh window';

        MERGE `my_dataset.daily_sales` AS T
        USING `my_dataset.daily_sales_staging` AS S
        ON FALSE
        WHEN NOT MATCHED
          AND S.sale_date BETWEEN @window_start AND @window_end THEN
          INSERT (sale_id, sale_date, amount)
          VALUES (S.sale_id, S.sale_date, S.amount)
        WHEN NOT MATCHED BY SOURCE
          AND T.sale_date BETWEEN @window_start AND @window_end THEN
          DELETE;
        ```

        When you suggest this rewrite, tell the user how it differs from the
        original and confirm the intended scope. The original deletes every
        target row that the source lacks, including rows older than the window;
        the rewrite touches only the window. The rewrite deletes and reinserts
        every row in the window, so columns that only the target has get their
        default value, a new identity value, or `NULL`; columns that the
        original `UPDATE` didn't set take the source's values; duplicate source
        keys that match an existing row are inserted instead of failing the
        statement; and if the match key omits the partitioned column and a late
        correction moves a key's partition value from outside the window into
        it, the rewrite inserts a duplicate row instead of updating the old one.

For the source table, if it is a staging or delta table meant to be read in
full, don't ask for a filter condition on it. If the source is a large
partitioned table, filter it in a
`USING (SELECT ... WHERE {partition_column} BETWEEN ...)` subquery (not in `ON`
when `WHEN NOT MATCHED` is present, which doesn't prune the source and inserts
out-of-range source rows as duplicates), and warn that a source filter condition
changes which rows are merged and, with `WHEN NOT MATCHED BY SOURCE`, which
target rows are deleted.

To check the savings, dry-run the `MERGE` alone as described in
[Validating a rewrite with a dry run](#validating-a-rewrite-with-a-dry-run). If
the source's dates are spread out (for example, a few late-arriving rows), the
source's `MIN` to `MAX` range can still cover many partitions, so confirm the
savings before you claim them.
