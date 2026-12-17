---
name: bigquery-migration-data-exporter
metadata:
  version: "1.1.2"
  category: BigDataAndAnalytics
  publisher: google
description: >-
  Generates type-safe, schema-aligned database data export SQL files (.sql) for
  Snowflake, Databricks, Teradata, Oracle, PostgreSQL, and Amazon Redshift
  directly from BigQuery Migration Service translation_output/metadata configs,
  exporting into target file formats (such as Parquet). Use when generating
  source database export SQL scripts for BigQuery ingestion without connecting
  to the source database. Don't use for executing SQL against source databases
  or streaming/staging exported files, extracting source database catalog
  metadata, translating SQL queries or DDL schemas (use
  bigquery-migration-sql-translator), loading staged Parquet files into
  BigQuery, or running post-migration data validation.
---

# BigQuery Migration Data Exporter

This skill coordinates the generation of type-aware data export SQL scripts
(`.sql` files) for source data warehouses (such as Snowflake, Databricks,
Teradata, Oracle, PostgreSQL, and Amazon Redshift) into target file formats
(such as **BigQuery-aligned Parquet files**), guided by dialect and format
specifications in the **`references/`** directory.

All templates in this skill are **pure SQL generators with zero JDBC or database
connector dependencies**.

> [!TIP]
> Point directly to the BigQuery Migration Service
> **`translation_output/metadata`** directory (local path or Cloud Storage URI).
> It automatically discovers all physical tables and target BigQuery logical
> types from `metadata/config/*.yaml`.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Before you begin

1.  **Google Cloud CLI & Project Setup**: When reading from `gs://` Cloud
    Storage URIs, verify the
    [Google Cloud CLI](https://docs.cloud.google.com/sdk/docs/install-sdk.md) is installed,
    your project has active Cloud Billing, and set the project:
    `gcloud config set project {project_id}`.
2.  **Enable the API**: When reading from Cloud Storage (`gs://`), ask the user
    before running `gcloud services enable storage.googleapis.com`.
3.  **Authentication & Required IAM Roles**: Authenticate with `gcloud auth
    login` and `gcloud auth application-default login` (or
    `GOOGLE_APPLICATION_CREDENTIALS`). Verify `roles/storage.objectViewer` on
    input metadata buckets (`roles/storage.admin` to create a staging bucket,
    `roles/storage.objectAdmin` to delete staged files).
4.  **Python Environment**: Requires Python 3.9+ with PyYAML only (zero JDBC or
    database driver dependencies). Ask the user before installing packages, then
    install PyYAML in a virtual environment: `pip install pyyaml==6.0.2`.
5.  **Region, Cost & Cleanup**: Ask the user before creating a staging bucket
    (`gcloud storage buckets create gs://{bucket} --location={region}`,
    defaulting to `us-central1` unless your target BigQuery dataset uses another
    region so the bucket stays co-located; see
    [Google Cloud locations](https://cloud.google.com/about/locations) and
    [Google Cloud Pricing](https://cloud.google.com/pricing)). After BigQuery
    ingestion, remove temporary prefixes via
    `gcloud storage rm -r gs://{bucket}/{export_prefix}` only after explicit
    confirmation of the exact URI; deletion is permanent, so never run with an
    empty `{export_prefix}`.
6.  **Snowflake Storage Integration**: Unloading Snowflake directly to a private
    Cloud Storage bucket (`--stage-path 'gcs://...'`) requires a
    [storage integration][snowflake_gcs_integration]; ask the user for its name
    and pass it via `--storage-integration` to emit `STORAGE_INTEGRATION` in
    `COPY INTO` (Snowflake stages such as `@~/bqms_export/` don't need it).

## 1. Direct Consumption of Translation Output Metadata

`bigquery-migration-data-exporter` consumes BigQuery Migration Service
metadata translation output at
`translation_output/metadata/config/<database>/<schema>/<table_name>.yaml`. Each
file specifies `sourceName`, `columns` (source types, precision, scale, and
BigQuery target types), and table vs. view status (configs lacking both
`externalTableName` and `externalTableDdlPath` are views and aren't exported;
Databricks also honors `TableType`).

## 2. Format-Guided Type-Safe Export Fundamentals

A plain unguided `COPY INTO @stage FROM table` or `SELECT *` often fails during
BigQuery ingestion (`bq load`) due to serializer discrepancies (for example,
`VARIANT` JSON encoding, `CHAR(n)` fixed-width space padding, unbounded
Teradata/Oracle/PostgreSQL `NUMBER`/`NUMERIC` scale truncation, PostgreSQL
`MONEY` locale currency formatting, Oracle `DATE` time-of-day components, or
timestamp nanosecond ticks).

To ensure zero type drift and clean BigQuery ingestion, apply type-aware
projections guided by the target format and dialect specifications in the
**`references/`** directory. While Parquet is the standard and recommended
format for BigQuery batch ingestion due to columnar compression and strict
typing, the export structure adapts based on target format requirements.

For Parquet data exports, the core rules are summarized below; the mapping
references listed after them hold the full per-dialect type matrices:

1.  **Session Parameters (Snowflake)**:

    ```sql
    ALTER SESSION SET TIME_OUTPUT_FORMAT = 'HH24:MI:SS.FF6';
    ALTER SESSION SET TIMESTAMP_NTZ_OUTPUT_FORMAT = 'YYYY-MM-DD HH24:MI:SS.FF6';
    ALTER SESSION SET TIMESTAMP_TZ_OUTPUT_FORMAT = 'YYYY-MM-DD HH24:MI:SS.FF6 TZHTZM';
    ```
2.  **Semi-Structured / JSON (`VARIANT`, `OBJECT`, `STRUCT`, `MAP`, `ARRAY`,
    `JSON`, `JSONB`, `SUPER`, `XMLTYPE`, `XML`, `UUID`, `INET`, `GEOMETRY`,
    `GEOGRAPHY`)**:

    *   Snowflake: `TO_VARCHAR(col) AS col`.
    *   Databricks / Spark SQL: `TO_JSON(col) AS col` for `MAP` (and for
        `STRUCT`/`ARRAY` when targeting `JSON` or `STRING`; native passthrough
        `col` when targeting `RECORD`/`ARRAY`); `CAST(col AS STRING) AS col` for
        `VARIANT`/`JSON`/`INTERVAL`.
    *   Teradata: `CAST(col AS CLOB) AS col`.
    *   Oracle: `JSON_SERIALIZE(col RETURNING CLOB) AS col` for 21c+ native
        `JSON`, and `XMLSERIALIZE(CONTENT col AS CLOB) AS col` for `XMLTYPE`.
    *   PostgreSQL: `CAST(col AS TEXT) AS col` for `JSON`, `JSONB`, `XML`,
        `UUID`, `INET`, `CIDR`, `MACADDR`, `INTERVAL`, `BIT`, and `ARRAY`.
    *   Amazon Redshift: `CASE WHEN col IS NULL THEN NULL ELSE
        JSON_SERIALIZE(col) END AS col` for `SUPER` (avoiding bare
        `JSON_SERIALIZE(NULL)` returning `'null'`), `ST_AsText(col) AS col` for
        `GEOMETRY` and `GEOGRAPHY`, `CAST(col AS VARCHAR(64)) AS col` for
        `INTERVALY2M` and `INTERVALD2S`, and uncast `col AS col` for `VARBYTE`
        (`BINARY VARYING`, decoded from `OID 6551` hex strings to binary during
        Parquet streaming) and `HLLSKETCH`.
3.  **Decimals, Numbers, Integers & Floats**:

    *   `NUMBER(p, s)` / `DECIMAL(p, s)` / `NUMERIC(p, s)` with `s > 0` →
        `CAST(col AS DECIMAL(p, s)) AS col` (or `CAST(col AS NUMBER(p, s)) AS
        col` in Oracle, or `CAST(col AS NUMERIC(p, s)) AS col` in PostgreSQL).
    *   Unbounded or unconstrained `NUMBER` / `NUMBER(*)` / `NUMERIC` /
        `DECIMAL` → `CAST(col AS DECIMAL(38, 9)) AS col` in Snowflake, Teradata,
        and Amazon Redshift, `CAST(col AS NUMBER(38, 9)) AS col` in Oracle, or
        `CAST(col AS NUMERIC(38, 9)) AS col` in PostgreSQL (supports `<= 29`
        integer digits and `9` fractional digits by default; override scale in
        Teradata, Oracle, PostgreSQL, and Amazon Redshift by using
        `--unbounded-number-scale`); PostgreSQL `MONEY` → `CAST(col AS
        NUMERIC(38, 2)) AS col`.
    *   `TINYINT` / `BYTEINT` / `SMALLINT` / `INT` / `INTEGER` / `BIGINT` /
        `SERIAL` → `CAST(col AS BIGINT) AS col`. In Oracle, `SMALLINT` →
        `CAST(col AS NUMBER(19, 0)) AS col` and the ANSI `NUMBER(38)` aliases
        `INT` / `INTEGER` → `CAST(col AS NUMBER(38, 0)) AS col`. Scale-0
        decimals with a `TargetType` of `INT64` project as 64-bit integers;
        the mapping references list which `NUMBER(p, 0)` / `DECIMAL(p, 0)`
        precisions become 64-bit integers by default.
    *   Databricks / Snowflake `FLOAT` / `REAL` → `CAST(col AS DOUBLE) AS col`;
        PostgreSQL and Amazon Redshift `REAL` / `DOUBLE PRECISION` →
        `CAST(col AS DOUBLE PRECISION) AS col`; Oracle `BINARY_FLOAT` /
        `BINARY_DOUBLE` / `FLOAT(p)` → `CAST(col AS BINARY_DOUBLE) AS col`
        (widens to 64-bit IEEE-754 `FLOAT64`).
4.  **Temporal (`DATE`, `TIME`, `TIMESTAMP`, `TIMESTAMP_NTZ`, `TIMESTAMP WITH
    TIME ZONE`)**:

    *   Snowflake: `CAST(col AS TIMESTAMP_NTZ(6)) AS col` and
        `CAST(CONVERT_TIMEZONE('UTC', col) AS TIMESTAMP_NTZ(6)) AS col`.
    *   Databricks / Spark SQL: `CAST(col AS TIMESTAMP) AS col` when targeting
        `TIMESTAMP`, or leave `TIMESTAMP_NTZ` uncast when targeting BigQuery
        `DATETIME`. `TIMESTAMP_NTZ` to `TIMESTAMP` casts (and back) use the
        session time zone, so run the scripts in a UTC session (see the
        [Databricks reference][databricks_map]).
    *   Teradata: `CAST(col AS TIMESTAMP(6)) AS col`, `CAST((col AT TIME ZONE
        'GMT') AS TIMESTAMP(6)) AS col`, and `CAST((col AT TIME ZONE 'GMT') AS
        TIME(6)) AS col`.
    *   Oracle: `CAST(col AS TIMESTAMP(6)) AS col` for `DATE` and
        `TIMESTAMP(p)` (or `TRUNC(col) AS col` when `DATE` explicitly targets
        BigQuery `DATE`), `CAST(SYS_EXTRACT_UTC(col) AS TIMESTAMP(6)) AS col`
        for `TIMESTAMP WITH TIME ZONE`, and `CAST(SYS_EXTRACT_UTC(CAST(col AS
        TIMESTAMP WITH TIME ZONE)) AS TIMESTAMP(6)) AS col` for `TIMESTAMP WITH
        LOCAL TIME ZONE` (UTC, whatever the session time zone).
    *   PostgreSQL: `CAST(col AS TIME(6)) AS col` for `TIME` and `TIMETZ`,
        `CAST(col AS TIMESTAMP(6) WITHOUT TIME ZONE) AS col` for `TIMESTAMP
        [WITHOUT TIME ZONE]`, and `CAST(col AS TIMESTAMP(6) WITH TIME ZONE) AS
        col` for `TIMESTAMPTZ` / `TIMESTAMP WITH TIME ZONE`.
    *   Amazon Redshift: `CAST(col AS TIME) AS col` for `TIME` and `TIMETZ`
        (Redshift stores `TIMETZ` in UTC and rejects `AT TIME ZONE` on `TIMETZ`
        columns), `CAST(col AS TIMESTAMP) AS col` for `TIMESTAMP [WITHOUT TIME
        ZONE]`, and `CAST(col AS TIMESTAMPTZ) AS col` for `TIMESTAMPTZ` /
        `TIMESTAMP WITH TIME ZONE`.
5.  **Fixed-Width Character Padding (`CHAR(n)` / `NCHAR(n)` / `BPCHAR` /
    `GRAPHIC(n)`)**: `TRIM(TRAILING FROM col) AS col` (Teradata) or
    `RTRIM(col) AS col` (Oracle, PostgreSQL, and Amazon Redshift) to strip
    fixed-width trailing pad spaces.
6.  **Explicit Target Types**: A BigQuery `TargetType` from the BigQuery
    Migration Service config (for example a schema override to `INT64`,
    `NUMERIC`, `DATE`, or `TIMESTAMP`) wins over the source-type defaults above
    so the Parquet
    column matches the BigQuery DDL. Cross-type overrides that a template
    doesn't convert keep the default projection: `STRING`, `JSON`, and
    `BYTES` in Oracle and Teradata (text columns stay text, binary columns
    stay bytes, and numeric or datetime columns keep their type); `BOOL` in
    Teradata and Oracle; `TIME` in Oracle and Databricks; `DATE` on Oracle
    columns other than `DATE` / `TIMESTAMP`; `ERROR_TYPE` placeholders and
    `STRING` targets on Redshift `VARBYTE` (`BINARY VARYING`) columns; and
    targets other than numeric or `STRING` on Databricks `DECIMAL` columns. If
    `bq load` reports a type mismatch, edit the template's `# CUSTOMIZE: Custom
    Type Projections` hook.

> [!IMPORTANT]
> Always consult the **`references/`** directory
> (**[Snowflake][snowflake_map]**,
> **[Databricks and Spark SQL][databricks_map]**, **[Teradata][teradata_map]**,
> **[Oracle][oracle_map]**, **[PostgreSQL][postgres_map]**, and
> **[Amazon Redshift][redshift_map]**) to verify type conversions, formatting
> options, and dialect-specific syntax.

## 3. Asset Templates & Agent Workflow

Pure-Python SQL generator templates in `assets/` (no JDBC or warehouse driver
dependencies): [Snowflake][snowflake_exporter_template]
(`export_snowflake_tables_template.py`),
[Databricks][databricks_exporter_template]
(`export_databricks_tables_template.py`),
[Teradata][teradata_exporter_template] (`export_teradata_tables_template.py`),
[Oracle][oracle_exporter_template] (`export_oracle_tables_template.py`),
[PostgreSQL][postgres_exporter_template] (`export_postgres_tables_template.py`),
and [Amazon Redshift][redshift_exporter_template]
(`export_redshift_tables_template.py`).

### Agent Workflow: Copy, Conditionally Customize, and Generate SQL

1.  **Copy the Asset Template**: Copy `assets/<template_name>_template.py` from
    this skill's directory (`<SKILL_DIR>`, containing this `SKILL.md`) into your
    working directory — do not paste or re-type the template contents into the
    response:

    ```bash
    cp <SKILL_DIR>/assets/export_snowflake_tables_template.py ./export_snowflake_tables.py
    cp <SKILL_DIR>/assets/export_databricks_tables_template.py ./export_databricks_tables.py
    cp <SKILL_DIR>/assets/export_teradata_tables_template.py ./export_teradata_tables.py
    cp <SKILL_DIR>/assets/export_oracle_tables_template.py ./export_oracle_tables.py
    cp <SKILL_DIR>/assets/export_postgres_tables_template.py ./export_postgres_tables.py
    cp <SKILL_DIR>/assets/export_redshift_tables_template.py ./export_redshift_tables.py
    ```

2.  **Conditionally Customize Extension Points**: Run the copy as-is unless you
    need to edit one of the marked `# CUSTOMIZE:` sections (`# DEFAULT
    SCAFFOLDING` sections can stay unchanged):

    *   **Custom Type Projections (`# CUSTOMIZE: Custom Type Projections`)**:
        Edit `format_column_cast()` for non-standard types, custom precision
        bounds, or special JSON/geography serialization formats.
    *   **Stage & Storage Configuration (`# CUSTOMIZE: Stage & Storage
        Configuration`)**: Customize Snowflake `COPY INTO` options
        (`MAX_FILE_SIZE`, compression, encryption) in `_build_copy_into_query()`
        or Spark SQL `INSERT OVERWRITE DIRECTORY` options in
        `_build_insert_overwrite_query()`. Pass Snowflake storage integrations
        via `--storage-integration` rather than editing the template.
    *   **Table & Row Filtering (`# CUSTOMIZE: Table & Row Filtering` / `#
        CUSTOMIZE: Row Filters`)**: Add `WHERE` clauses, partition predicates,
        or schema/table filters in `_filter_tables_to_export()`,
        `_build_select_query()`, or `load_tables_from_metadata_path()`.

3.  **Generate & Check the Output**: Run the copied script in your working
    directory (`python3 ./export_<dialect>_tables.py`) with `--output-sql`
    (unified `.sql`) and/or `--output-dir` (per-table `*_export.sql`). Confirm
    exit status `0`, report any stderr `WARNING:` lines, and verify the `--
    Unload Table:` count matches the expected tables.

### A. Snowflake (`./export_snowflake_tables.py`)

Unloading directly to Cloud Storage (`gcs://`) requires `--storage-integration`
(see [Before you begin](#before-you-begin)). Multi-database metadata prefixes
subpaths, `-- Unload Table:` labels, and file names with `<DB>`.
`--default-database` and `--default-schema` only supply fallback qualifiers when
metadata omits them; non-uppercase identifiers are double-quoted, so pass them
exactly as stored (usually uppercase, such as `ANALYTICS`):

```bash
# 1. Unified export SQL script to Cloud Storage (--output-sql):
python3 ./export_snowflake_tables.py \
    --translation-metadata-dir gs://my-bucket/translation_output/metadata/ \
    --stage-path 'gcs://my-bucket/data_unload/' \
    --storage-integration my_gcs_integration \
    --output-sql export_snowflake_to_parquet.sql

# 2. Per-table export SQL files to a Snowflake stage (--output-dir):
python3 ./export_snowflake_tables.py \
    --translation-metadata-dir ./translated_output/metadata \
    --stage-path '@~/bqms_export/' \
    --output-dir ./export_sql
```

### B. Databricks (`./export_databricks_tables.py`)

Generates catalog-agnostic 2-part `<schema>.<table>` Spark SQL `INSERT OVERWRITE
DIRECTORY ... USING PARQUET` (or standalone `SELECT` via `--export-mode select`)
scripts. Leave `--catalog` unset for both Unity Catalog and `hive_metastore`
(activated with `USE CATALOG` at runtime), or pass `--catalog <CATALOG>` for
3-part qualification and catalog filtering (exits with an error listing
available catalogs if none match):

```bash
python3 ./export_databricks_tables.py \
    --translation-metadata-dir ./translated_output/metadata \
    --stage-path '/tmp/databricks_export' \
    --output-sql export_databricks_to_parquet.sql \
    --output-dir ./export_sql
```

### C. Direct-SELECT Generators (Teradata, Oracle, PostgreSQL, Amazon Redshift)

These four templates emit explicit-cast `SELECT` scripts with `-- Unload Table:
<QUALIFIER>.<TABLE> -> Parquet` and `-- Required Columns:` markers for
downstream Python Parquet streaming (`teradatasql`, `python-oracledb`, or
`psycopg2` + `pyarrow`). Shared options: `--translation-metadata-dir` or
extractor `--metadata-zip` (PostgreSQL and Amazon Redshift also accept both
together), repeatable allow-list filters (`--database` / `--schema`, erroring if
empty), `--unbounded-number-scale <S>` (default `9`), `--keep-char-padding` to
preserve `CHAR(n)` trailing spaces, and `--output-sql` / `--output-dir`.
`--default-database` and `--default-schema` below only supply fallback
qualifiers when metadata omits them.

*   **Teradata (`./export_teradata_tables.py`)**: Uses `--default-database <DB>`
    (fallback `$TERADATA_DATABASE`) and repeatable `--database <DB>`:

    ```bash
    python3 ./export_teradata_tables.py \
        --translation-metadata-dir ./translated_output/metadata \
        --default-database my_db --output-dir ./export_sql
    python3 ./export_teradata_tables.py \
        --metadata-zip gs://my-bucket/teradata_metadata/dwh-migration-teradata-metadata.zip \
        --database my_db --output-sql teradata_export.sql
    ```

*   **Oracle (`./export_oracle_tables.py`)**: Uses `--default-schema <SCHEMA>`
    (fallback `$ORACLE_SCHEMA`, pass catalog case such as `HR`; non-uppercase
    names are double-quoted) and repeatable `--schema <SCHEMA>`:

    ```bash
    python3 ./export_oracle_tables.py \
        --translation-metadata-dir ./translated_output/metadata \
        --default-schema MY_SCHEMA --output-dir ./export_sql
    python3 ./export_oracle_tables.py \
        --metadata-zip gs://my-bucket/oracle_metadata/dwh-migration-oracle-metadata.zip \
        --schema MY_SCHEMA --output-sql oracle_export.sql
    ```

*   **PostgreSQL (`./export_postgres_tables.py`)**: Uses `--default-schema`
    (fallback `$PG_SCHEMA`, pass catalog case such as `public`; non-lowercase
    names are double-quoted), repeatable `--schema`, and repeatable
    `--database`. Pass `--metadata-zip` alongside `--translation-metadata-dir`
    to restore exact `NUMERIC(p, s)` (BigQuery Migration Service YAML uses
    `NUMERIC(18, 0)`) and `NOT NULL` details:

    ```bash
    python3 ./export_postgres_tables.py \
        --translation-metadata-dir ./translated_output/metadata \
        --metadata-zip gs://my-bucket/postgres_metadata/postgresql-metadata.zip \
        --default-schema public --output-dir ./export_sql
    ```

*   **Amazon Redshift (`./export_redshift_tables.py`)**: Pass `--metadata-zip`
    alongside `--translation-metadata-dir` to restore exact `DECIMAL(p, s)`
    precision/scale and `NOT NULL` details omitted from BigQuery Migration
    Service Redshift YAML configs (see Section 4 of the
    [Amazon Redshift Parquet mapping reference][redshift_map] for all CLI
    flags):

    ```bash
    python3 ./export_redshift_tables.py \
        --translation-metadata-dir ./translated_output/metadata \
        --metadata-zip gs://my-bucket/redshift_metadata/dwh-migration-redshift-metadata.zip \
        --schema public --output-dir ./export_sql
    ```

## 4. Generated SQL Pattern

### Snowflake COPY INTO Pattern

```sql
ALTER SESSION SET TIME_OUTPUT_FORMAT = 'HH24:MI:SS.FF6';
ALTER SESSION SET TIMESTAMP_NTZ_OUTPUT_FORMAT = 'YYYY-MM-DD HH24:MI:SS.FF6';
ALTER SESSION SET TIMESTAMP_TZ_OUTPUT_FORMAT = 'YYYY-MM-DD HH24:MI:SS.FF6 TZHTZM';

COPY INTO 'gcs://my-bucket/data_unload/RAW_POS/MENU/'
FROM (
  SELECT CAST(MENU_ID AS BIGINT) AS MENU_ID,
         CAST(COST_OF_GOODS_USD AS DECIMAL(38, 4)) AS COST_OF_GOODS_USD,
         TO_VARCHAR(MENU_ITEM_HEALTH_METRICS_OBJ) AS MENU_ITEM_HEALTH_METRICS_OBJ
  FROM MY_DB.RAW_POS.MENU
)
STORAGE_INTEGRATION = my_gcs_integration
FILE_FORMAT = (TYPE = PARQUET COMPRESSION = SNAPPY)
HEADER = TRUE OVERWRITE = TRUE MAX_FILE_SIZE = 104857600;
```

### Other Dialects

Section 4 (Section 5 for Amazon Redshift) of the [Databricks][databricks_map],
[Teradata][teradata_map], [Oracle][oracle_map], [PostgreSQL][postgres_map], and
[Amazon Redshift][redshift_map] mapping references shows the complete generated
script (`INSERT OVERWRITE DIRECTORY ... USING PARQUET` for Databricks;
explicit-cast `SELECT` / Teradata `LOCKING ROW FOR ACCESS SELECT` with `--
Unload Table:` and `-- Required Columns:` markers for the others).

[snowflake_exporter_template]: assets/export_snowflake_tables_template.py
[databricks_exporter_template]: assets/export_databricks_tables_template.py
[teradata_exporter_template]: assets/export_teradata_tables_template.py
[oracle_exporter_template]: assets/export_oracle_tables_template.py
[postgres_exporter_template]: assets/export_postgres_tables_template.py
[redshift_exporter_template]: assets/export_redshift_tables_template.py
[snowflake_map]: references/snowflake_parquet_mapping.md
[databricks_map]: references/databricks_parquet_mapping.md
[teradata_map]: references/teradata_parquet_mapping.md
[oracle_map]: references/oracle_parquet_mapping.md
[postgres_map]: references/postgres_parquet_mapping.md
[redshift_map]: references/redshift_parquet_mapping.md
[snowflake_gcs_integration]: https://docs.snowflake.com/en/user-guide/data-load-gcs-config
