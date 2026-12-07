# Amazon Redshift to BigQuery Parquet Type Mapping & Export Reference

This reference defines the type-safe projection rules used by
`export_redshift_tables_template.py` (`bigquery-migration-data-exporter`) and
the `pyarrow` Parquet schema mapping for downstream Amazon Redshift Parquet
streaming.

## Contents

-   [1. End-to-End Redshift Parquet Export Architecture][s1]: Lines 22-49
-   [2. Amazon Redshift Data Type Mapping Matrix][s2]: Lines 51-77
-   [3. Critical Implementation Details][s3]: Lines 79-133
-   [4. Generator CLI Flags][s4]: Lines 135-159
-   [5. Generated Amazon Redshift Export SQL Example][s5]: Lines 161-176

[s1]: #1-end-to-end-redshift-parquet-export-architecture
[s2]: #2-amazon-redshift-data-type-mapping-matrix
[s3]: #3-critical-implementation-details
[s4]: #4-generator-cli-flags
[s5]: #5-generated-amazon-redshift-export-sql-example

## 1. End-to-End Redshift Parquet Export Architecture

Native Redshift `UNLOAD ... FORMAT AS PARQUET` requires an Amazon S3 bucket, an
attached IAM role with S3 write permissions, and cross-cloud S3-to-Cloud Storage
transfer, and Redshift rejects `TIME`, `TIMETZ`, and `GEOGRAPHY` columns in
Parquet `UNLOAD` statements (`is only supported for TEXT/CSV`). To guarantee
zero type drift and schema-aligned BigQuery ingestion without S3 staging, the
migration pipeline separates SQL generation from database execution:

1.  **SQL Generation (`bigquery-migration-data-exporter` —
    `export_redshift_tables_template.py`)**: Reads BigQuery Migration Service
    `translation_output/metadata/config/*.yaml` or the Redshift extraction
    `metadata.zip` (`svv_tables.csv`, `svv_columns.csv`,
    `is_columns_private.csv`, and `pg_views_private.csv`, or generic
    `tables.csv` and `columns.csv`) and emits pure Redshift `SELECT` statements
    with explicit `CAST`/`RTRIM`/`JSON_SERIALIZE`/`ST_AsText` projections,
    `-- Unload Table: <SCHEMA>.<TABLE> -> Parquet` markers, and
    `-- Required Columns:` nullability metadata.
2.  **SQL Execution & Parquet Streaming**: A downstream Python script connects
    to Amazon Redshift by using `psycopg2` over TLS (`sslmode=require`), sets
    session `TIME ZONE 'UTC'` and `extra_float_digits = 2` (plus
    `SET enable_case_sensitive_identifier TO true` for catalogs created with
    case-sensitive mixed-case identifiers), fetches rows in client-side Arrow
    batches (`fetchmany`), maps `cursor.description` (`type_code` OID,
    `precision`, `scale`) to an explicit `pyarrow.schema`, decodes `VARBYTE`
    hex strings (`OID 6551`) to binary, writes Snappy-compressed Parquet part
    files (`./data_unload/[<SCHEMA>/]<TABLE>/part-*.snappy.parquet`), and
    uploads them to Cloud Storage.

## 2. Amazon Redshift Data Type Mapping Matrix

<!-- disableFinding(LINE_OVER_80) -->

Amazon Redshift Source Type                                                                       | `svv_columns` / `information_schema` `data_type`               | BigQuery Migration Service `sourceType` (`name` / `genericName`) | Parquet / Arrow Type                                | BigQuery Target Type                                | Export SQL Projection (`format_column_cast`)                                                                                                                         | Rationale & Validation Notes
:------------------------------------------------------------------------------------------------ | :------------------------------------------------------------- | :------------------------------------------------------ | :-------------------------------------------------- | :-------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :---------------------------
**`SMALLINT`** / **`INTEGER`** / **`BIGINT`** (`INT2`, `INT4`, `INT8`)                            | `smallint`, `integer`, `bigint`                                | `SMALLINT`, `INTEGER`, `BIGINT`                         | `INT64` (`pa.int64()`)                              | **`INT64`**                                         | `CAST(col AS BIGINT) AS col`                                                                                                                                         | Widens 16-bit and 32-bit integers to 64-bit signed `BIGINT` (`OID 20` -> `pa.int64()` -> BigQuery `INT64`).
**`DECIMAL(p, 0)`** / **`NUMERIC(p, 0)`** *(where `1 <= p <= 38`)*                                | `numeric`                                                      | `NUMERIC` *(precision/scale omitted in YAML)*           | `DECIMAL(p, 0)` (`pa.decimal128(p, 0)`)             | **`NUMERIC`** / **`BIGNUMERIC`** / **`INT64`**      | `CAST(col AS DECIMAL(p, 0)) AS col` *(or `CAST(col AS BIGINT)` if target is `INT64`)*                                                                                | Preserves exact decimal precision `DECIMAL(p, 0)` (`pa.decimal128(p, 0)`), which `bq load` maps to `NUMERIC` (`p <= 29`) or `BIGNUMERIC` (`30 <= p <= 38`; requires `--decimal_target_types=NUMERIC --decimal_target_types=BIGNUMERIC` on `bq load`).
**`DECIMAL(p, s)`** / **`NUMERIC(p, s)`** *(where `s > 0`, `p - s <= 29`, `s <= 9`)*              | `numeric`                                                      | `NUMERIC`                                               | `DECIMAL(p, s)` (`pa.decimal128(p, s)`)             | **`NUMERIC(p, s)`**                                 | `CAST(col AS DECIMAL(p, s)) AS col`                                                                                                                                  | Preserves exact precision and scale in `cursor.description` (`OID 1700`) and loads directly into BigQuery `NUMERIC`.
**`DECIMAL(p, s)`** / **`NUMERIC(p, s)`** *(where `p - s > 29` or `s > 9`, `p <= 38`, `s <= 37`)* | `numeric`                                                      | `NUMERIC`                                               | `DECIMAL(p, s)` (`pa.decimal128(p, s)`)             | **`BIGNUMERIC(p, s)`**                              | `CAST(col AS DECIMAL(p, s)) AS col`                                                                                                                                  | Requires `--decimal_target_types=NUMERIC --decimal_target_types=BIGNUMERIC --decimal_target_types=STRING` on `bq load`.
**`DECIMAL`** / **`NUMERIC`** *(precision/scale missing in un-enriched YAML)*                     | `numeric`                                                      | `NUMERIC` (`precision: None, scale: None`)              | `DECIMAL(38, 9)` (`pa.decimal128(38, 9)`)           | **`NUMERIC`** *(or **`BIGNUMERIC`** if overridden)* | `CAST(col AS DECIMAL(38, 9)) AS col`                                                                                                                                 | Fallback when `--metadata-zip` is omitted; supports `<= 29` integer digits and `9` fractional digits and loads into `NUMERIC` by default (override with `--unbounded-number-scale 0..37`, promoting to `BIGNUMERIC` when `p - s > 29` or `s > 9`, which requires `--decimal_target_types=NUMERIC --decimal_target_types=BIGNUMERIC` on `bq load`).
**`REAL`** (`FLOAT4`) / **`DOUBLE PRECISION`** (`FLOAT8`)                                         | `real`, `double precision`                                     | `REAL`, `DOUBLE PRECISION`                              | `DOUBLE` (`pa.float64()`)                           | **`FLOAT64`**                                       | `CAST(col AS DOUBLE PRECISION) AS col`                                                                                                                               | Widens 32-bit `REAL` (`float4`) to 64-bit IEEE-754 `DOUBLE PRECISION` (`OID 701` -> `pa.float64()` -> BigQuery `FLOAT64`).
**`BOOLEAN`** (`BOOL`)                                                                            | `boolean`                                                      | `BOOLEAN`                                               | `BOOLEAN` (`pa.bool_()`)                            | **`BOOL`**                                          | `col AS col`                                                                                                                                                         | Maps directly to `bool` (`OID 16` -> `pa.bool_()` -> BigQuery `BOOL`).
**`DATE`**                                                                                        | `date`                                                         | `DATE`                                                  | `DATE` (`pa.date32()`)                              | **`DATE`**                                          | `col AS col`                                                                                                                                                         | Maps directly to `datetime.date` (`OID 1082` -> `pa.date32()` -> BigQuery `DATE`).
**`TIME`** (`TIME WITHOUT TIME ZONE`)                                                             | `time without time zone`                                       | `TIME`                                                  | `TIME_MICROS` (`pa.time64('us')`)                   | **`TIME`**                                          | `CAST(col AS TIME) AS col`                                                                                                                                           | Emits microsecond wall-clock time (`OID 1083` -> `pa.time64('us')` -> BigQuery `TIME`).
**`TIMETZ`** (`TIME WITH TIME ZONE`)                                                              | `timetz` (`svv_columns`), `time with time zone` (`is_columns`) | `TIMETZ`                                                | `TIME_MICROS` (`pa.time64('us')`)                   | **`TIME`**                                          | `CAST(col AS TIME) AS col`                                                                                                                                           | Redshift stores `TIMETZ` in UTC and rejects `AT TIME ZONE` on `TIMETZ` columns; `CAST(col AS TIME)` returns UTC microsecond wall-clock time (`OID 1083` -> BigQuery `TIME`).
**`TIMESTAMP`** (`TIMESTAMP WITHOUT TIME ZONE`)                                                   | `timestamp without time zone`                                  | `TIMESTAMP` (`genericName: DATETIME`)                   | `TIMESTAMP_MICROS` (`pa.timestamp('us')`)           | **`DATETIME`** / **`TIMESTAMP`**                    | `CAST(col AS TIMESTAMP) AS col` *(default / `DATETIME`)* or `CAST((CAST(col AS TIMESTAMP) AT TIME ZONE 'UTC') AS TIMESTAMPTZ) AS col` *(when target is `TIMESTAMP`)* | Emits naive `datetime.datetime` (`OID 1114` -> `pa.timestamp('us', tz=None)`). `bq load` maps Parquet `TIMESTAMP` to BigQuery `TIMESTAMP`; convert to `DATETIME` post-load if needed.
**`TIMESTAMPTZ`** (`TIMESTAMP WITH TIME ZONE`)                                                    | `timestamp with time zone`                                     | `TIMESTAMPTZ` (`genericName: TIMESTAMP`)                | `TIMESTAMP_MICROS` (`pa.timestamp('us', tz='UTC')`) | **`TIMESTAMP`** / **`DATETIME`**                    | `CAST(col AS TIMESTAMPTZ) AS col` *(default / `TIMESTAMP`)* or `CAST((col AT TIME ZONE 'UTC') AS TIMESTAMP) AS col` *(when target is `DATETIME`, UTC wall clock)*    | Emits UTC-aware `datetime.datetime` (`OID 1184` -> `pa.timestamp('us', tz='UTC')`), loading cleanly into BigQuery `TIMESTAMP` with zero timezone offset drift.
**`CHAR(n)`** / **`CHARACTER(n)`** / **`NCHAR(n)`** / **`BPCHAR`**                                | `character` (`bpchar`)                                         | `CHARACTER`                                             | `UTF8` (`pa.string()`)                              | **`STRING`**                                        | `RTRIM(col) AS col`                                                                                                                                                  | Redshift blank-pads fixed-width `CHAR(n)`; `RTRIM(col)` strips trailing pad spaces to match BigQuery `STRING`. Pass `--keep-char-padding` to preserve padding.
**`VARCHAR(n)`** / **`CHARACTER VARYING`** / **`NVARCHAR`** / **`TEXT`**                          | `character varying`                                            | `CHARACTER VARYING`                                     | `UTF8` (`pa.string()`)                              | **`STRING`**                                        | `col AS col`                                                                                                                                                         | Preserves intentional trailing spaces on variable-length strings (`OID 1043` -> `pa.string()`).
**`VARBYTE(n)`** (`BINARY VARYING`, `VARBINARY`)                                                  | `binary varying` (`udt_name: varbyte`)                         | `BINARY VARYING` *(mapped to `STRING` in BigQuery Migration Service YAML)* | `BYTE_ARRAY` (`pa.binary()`)                        | **`BYTES`**                                         | `col AS col`                                                                                                                                                         | Kept uncast so `psycopg2` returns Redshift `VARBYTE` `OID 6551` as a hex string, which downstream Python Parquet streaming scripts decode by using `bytes.fromhex()` to `pa.binary()` -> BigQuery `BYTES`.
**`SUPER`**                                                                                       | `super`                                                        | `SUPER` (`targetType: ERROR_TYPE`)                      | `UTF8` (`pa.string()`)                              | **`STRING`** / **`JSON`**                           | `CASE WHEN col IS NULL THEN NULL ELSE JSON_SERIALIZE(col) END AS col`                                                                                                | Guards SQL `NULL` because Redshift `JSON_SERIALIZE(NULL)` returns `'null'`. `JSON_SERIALIZE()` returns `VARCHAR` (65,535-byte cap), so pre-check oversized values with `MAX(JSON_SIZE(col))` before export; convert to BigQuery `JSON` post-load with `PARSE_JSON(col)` if needed.
**`GEOMETRY`** / **`GEOGRAPHY`**                                                                  | `geometry`, `geography`                                        | `GEOMETRY`, `GEOGRAPHY` (`targetType: ERROR_TYPE`)      | `UTF8` (`pa.string()`)                              | **`STRING`** / **`GEOGRAPHY`**                      | `ST_AsText(col) AS col`                                                                                                                                              | Serializes Redshift spatial binary values to OGC Well-Known Text (`POINT(...)`, `POLYGON(...)`, `LINESTRING(...)`) with SQL `NULL` preserved. `ST_AsText()` returns `VARCHAR` (65,535-byte WKT ceiling) and omits SRID metadata; BigQuery `ST_GEOGFROMTEXT(col)` applies to WGS84 (SRID 4326) data, so reproject non-WGS84 `GEOMETRY` columns (for example, with `ST_Transform(col, 4326)`) first.
**`INTERVAL YEAR TO MONTH`** / **`INTERVAL DAY TO SECOND`**                                       | `intervaly2m`, `intervald2s`                                   | `INTERVALY2M`, `INTERVALD2S` (`targetType: ERROR_TYPE`) | `UTF8` (`pa.string()`)                              | **`STRING`**                                        | `CAST(col AS VARCHAR(64)) AS col`                                                                                                                                    | Normalizes Redshift interval columns (`OID 1188` / `1190`) to canonical text (`2 years 6 mons`, `3 days 04:05:06.123456`) for BigQuery `STRING` ingestion.
**`HLLSKETCH`** *(HyperLogLog sketch; non-portable)*                                              | `hllsketch`                                                    | `HLLSKETCH` (`targetType: ERROR_TYPE`)                  | `UTF8` (`pa.string()`)                              | **`STRING`**                                        | `col AS col` *(or customize with `HLL_CARDINALITY(col)`)*                                                                                                            | Amazon Redshift rejects direct `CAST(col AS VARCHAR)` on `HLLSKETCH`; leaving it uncast emits native JSON/Base64 wire text, or customize by using `# CUSTOMIZE: Custom Type Projections` (`HLL_CARDINALITY(col)`) if only cardinality is needed.

<!-- enableFinding(LINE_OVER_80) -->

## 3. Critical Implementation Details

1.  **Why Client-Side `SELECT` Streaming Is Used Instead of Redshift `UNLOAD`**:
    Redshift `UNLOAD ... FORMAT AS PARQUET` requires an S3 bucket, an attached
    IAM role, and cross-cloud transfer to Cloud Storage, and rejects `TIME`,
    `TIMETZ`, and `GEOGRAPHY` columns with `FeatureNotSupported`
    (`is only supported for TEXT/CSV`). Streaming explicit-cast `SELECT` results
    through `psycopg2` and `pyarrow` handles all Redshift types with zero S3 or
    IAM prerequisites and guarantees BigQuery-compatible Parquet types and
    nullability.
2.  **Why `SUPER` Requires a SQL `NULL` Guard Around `JSON_SERIALIZE()`**: On
    Amazon Redshift, `JSON_SERIALIZE(col)` returns the 4-character string
    `'null'` (not SQL `NULL`) when `col IS NULL`. Wrapping it in
    `CASE WHEN col IS NULL THEN NULL ELSE JSON_SERIALIZE(col) END` preserves SQL
    `NULL` while serializing non-null objects, arrays, and scalars cleanly to
    UTF-8 JSON text (`OID 1043`). Because `JSON_SERIALIZE()` returns `VARCHAR`
    (capped at 65,535 bytes) while Redshift `SUPER` values can exceed 64 KB,
    pre-check tables that store large JSON documents with
    `SELECT MAX(JSON_SIZE(col)) FROM schema.table;` and customize the projection
    if any rows exceed 65,535 bytes.
3.  **Why `VARBYTE` (`binary varying`) Stays Uncast and Decodes From Hex**:
    Redshift reports `VARBYTE` as `binary varying` in `svv_columns.csv` and
    `is_columns_private.csv`, and BigQuery Migration Service metadata
    translation emits `targetType: STRING` for it. `format_column_cast()` keeps
    `VARBYTE` uncast (`col AS col`) so `psycopg2` receives Redshift `OID 6551`
    (hex-encoded string) rather than `VARCHAR` (`OID 1043`), allowing downstream
    Python Parquet streaming scripts to decode `bytes.fromhex()` into
    `pa.binary()` for BigQuery `BYTES` ingestion.
4.  **Why `TIMETZ` Projects as `CAST(col AS TIME)` Without `AT TIME ZONE`**:
    Redshift stores `TIMETZ` values normalized to UTC and raises
    `FeatureNotSupported` if `AT TIME ZONE` is applied to a `TIMETZ` column on a
    table. `CAST(col AS TIME)` succeeds on all Redshift tables and returns the
    UTC microsecond wall-clock `TIME` (`OID 1083` -> `pa.time64('us')` ->
    BigQuery `TIME`).
5.  **Restoring Exact `DECIMAL(p, s)` and `NOT NULL` Metadata When Using
    BigQuery Migration Service YAML Configs**: BigQuery Migration Service
    `translate_metadata` for Redshift omits `precision`, `scale`, and `notNull`
    on `numeric` columns in `metadata/config/*.yaml` and emits `targetType:
    ERROR_TYPE` for `SUPER`, `GEOMETRY`, `GEOGRAPHY`, `INTERVALY2M`, and
    `INTERVALD2S`. Pass the extractor `metadata.zip` (`svv_columns.csv` /
    `is_columns_private.csv`) with `--metadata-zip` alongside
    `--translation-metadata-dir` (local or `gs://`), or place it in a sibling
    `metadata/` directory next to a local `translated_output/`, and
    `load_metadata_from_dir()` enriches the YAML column metadata with the exact
    catalog precision, scale, and `NOT NULL` constraints while
    `format_column_cast()` ignores `ERROR_TYPE` targets.
6.  **Filtering System Catalog Schemas and Late-Binding Views**: Redshift
    extraction zips (`dwh-migration-redshift-metadata.zip`) include
    `svv_tables.csv`, `svv_columns.csv`, `is_columns_private.csv`, and
    `pg_views_private.csv`, which cover both standard and
    `WITH NO SCHEMA BINDING` late-binding views as well as Redshift system
    schemas (`pg_catalog`, `pg_internal`, `information_schema`, `pg_toast`,
    `pg_automv`, `pg_auto_copy`, `catalog_history`). `load_metadata_from_zip()`
    and `_filter_tables_to_export()` exclude views, external tables, and system
    schemas so only physical user base tables are exported.

## 4. Generator CLI Flags

`export_redshift_tables_template.py` accepts the following CLI options:

*   `--translation-metadata-dir` (`--translation-output`, `--metadata-dir`,
    `--config-dir`): Local path or `gs://` URI to BigQuery Migration Service
    `translation_output/metadata` or its `config/` directory.
*   `--metadata-zip`: Local path or `gs://` URI to a Redshift extractor
    `metadata.zip`. Pass it alone, or alongside `--translation-metadata-dir` to
    restore exact `DECIMAL(p, s)` precision/scale and `NOT NULL` constraints
    omitted from BigQuery Migration Service YAML configs (stderr emits a
    `WARNING:` if any remain un-enriched).
*   `--output-dir` / `--output-sql`: Write per-table `*_export.sql` files to a
    directory, a single unified `.sql` file, or stdout if neither is passed.
*   `--default-schema <SCHEMA>`: Fallback qualifier when metadata omits
    `TableSchema` (defaults to `$REDSHIFT_SCHEMA`).
*   `--schema <SCHEMA>` (repeatable): Case-insensitive allow-list filter to
    export only specific schemas.
*   `--database <DB>` (repeatable): Case-insensitive allow-list filter to keep
    one database when metadata spans multiple Redshift databases (exits with an
    error when `--schema` / `--database` leave no tables).
*   `--unbounded-number-scale <S>`: Fractional scale (`0..37`, default `9`) for
    `DECIMAL` / `NUMERIC` columns missing precision/scale.
*   `--keep-char-padding`: Preserve fixed-width `CHAR(n)` / `BPCHAR` trailing
    spaces instead of trimming with `RTRIM()`.

## 5. Generated Amazon Redshift Export SQL Example

Each table script includes `-- Unload Table:` and `-- Required Columns:` headers
followed by an explicit-cast `SELECT`:

```sql
-- Unload Table: public.item -> Parquet
-- Required Columns: id
SELECT
  CAST(id AS BIGINT) AS id,
  RTRIM(code) AS code,
  CAST(amt AS DECIMAL(18, 2)) AS amt,
  CASE WHEN attrs IS NULL THEN NULL ELSE JSON_SERIALIZE(attrs) END AS attrs,
  ST_AsText(geo) AS geo
FROM public.item;
```
