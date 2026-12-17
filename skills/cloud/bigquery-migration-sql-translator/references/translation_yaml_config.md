# Translation configuration YAML reference

Guides the configuration of various translation settings using unified BigQuery
Migration Service configuration YAML files.

**Official Documentation**: For the complete list of YAML options and advanced
examples, see
[Transform SQL translations using configuration YAML files][yaml_guide].

All configuration YAML files must have names ending in `.config.yaml` (e.g.,
`mapping.config.yaml`).

## Table of Contents

-   [Passing configuration files to the BigQuery Migration Service MCP tools](#passing-configuration-files-to-the-bigquery-migration-service-mcp-tools)
-   [Schemas and Reference Examples](#schemas-and-reference-examples)
-   [Configuration Gotchas and Notes](#configuration-gotchas-and-notes)

## Passing configuration files to the BigQuery Migration Service MCP tools

-   **`translate_query`**: pass each file inline in `translationConfigs`, as an
    object with a `displayName` that ends in `.config.yaml` and the YAML text as
    `content`. The tool rejects a bare YAML string or a parsed YAML object.

    ```json
    {
      "translationConfigs": [{
        "displayName": "optimizer.config.yaml",
        "content": "type: optimizer\ntransformations:\n  - name: DROP_TEMP_TABLE\n"
      }]
    }
    ```

-   **`translate_batch_queries`**: upload the `.config.yaml` files to the Cloud
    Storage folder in `sourceBaseUri`, next to the input SQL files. To keep them
    elsewhere, list their Cloud Storage paths in `configurationFilePaths`.

--------------------------------------------------------------------------------

## Schemas and Reference Examples

Before writing or debugging a configuration file, inspect the corresponding JSON
schema in `assets/translation_config_schemas/` and reference YAML example in
`assets/translation_config_examples/`:

-   **Root Combined Schema**:
    `assets/translation_config_schemas/transpiler_config_spec.json`
-   **Object Rewriter**:
    -   Schema: `assets/translation_config_schemas/object_rewriter.json` (or
        `experimental_object_rewriter.json`)
    -   Example:
        `assets/translation_config_examples/object_rewriter_example.yaml` (or
        `experimental_object_rewriter_example.yaml`)
-   **Environment Configuration**:
    -   Schema: `assets/translation_config_schemas/environment.json`
    -   Example: `assets/translation_config_examples/environment_example.yaml`
-   **Metadata Configuration**:
    -   Schema: `assets/translation_config_schemas/metadata.json` (or
        `experimental_metadata.json`)
    -   Example: `assets/translation_config_examples/metadata_example.yaml` (or
        `experimental_metadata_example.yaml`)
-   **Optimizer Configuration**:
    -   Schema: `assets/translation_config_schemas/optimizer.json` (or
        `experimental_optimizer.json`)
    -   Example: `assets/translation_config_examples/optimizer_example.yaml` (or
        `experimental_optimizer_example.yaml`)
-   **Statement Rewriter**:
    -   Schema: `assets/translation_config_schemas/statement_rewriter.json` (or
        `experimental_statement_rewriter.json`)
    -   Example:
        `assets/translation_config_examples/statement_rewriter_example.yaml` (or
        `experimental_statement_rewriter_example.yaml`)
-   **Input Formats**:
    -   Schema: `assets/translation_config_schemas/input_formats.json` (or
        `experimental_input_formats.json`)
    -   Example: `assets/translation_config_examples/input_formats_example.yaml`
        (or `experimental_input_formats_example.yaml`)

--------------------------------------------------------------------------------

## Configuration Gotchas and Notes

For standard YAML syntax examples, configuration keys, and the full list of
optimizer transformations, see the local files in
`assets/translation_config_examples/` and `assets/translation_config_schemas/`
above or the
[Transform SQL translations using configuration YAML files][yaml_guide] guide.
Keep these non-obvious details in mind when authoring configs:

-   **Object rewriter (`object_rewriter` vs. `experimental_object_rewriter`)**:
    Use `experimental_object_rewriter` when you need regex replacements or
    dynamic naming (`${relation}`, `${database}`, `${schema}`). For database and
    schema redirection, map the BigQuery project ID (for example
    `target-project-id`) to `outputName.database` and the BigQuery dataset to
    `outputName.schema`. Table clustering (`clustering.add` /
    `clustering.remove`) supports up to four columns.
-   **Environment (`type: environment`)**: `session.dateFormat` formats date
    literals and is equivalent to Oracle `NLS_DATE_FORMAT`.
-   **Optimizer (`type: optimizer`)**: Optimization effects depend on the query,
    so compare the output against the unmodified translation. When configuring
    `REWRITE_ZERO_SCALE_NUMERIC_AS_INTEGER`, values that need more than 18
    digits don't fit in `INT64`; don't raise `bigint` above `18` (the default)
    unless the data stays within the `INT64` range.
-   **Statement rewriter (`statement_rewriter` /
    `experimental_statement_rewriter`)**: `common.decimalPrecision: STRICT` and
    `common.stringPrecision: STRICT` preserve source column precisions instead
    of maximizing them; `select.starProjection` (`ALLOW`, `PRESERVE` default,
    `EXPAND`), `select.groupBy`, and `select.orderBy` (`EXPRESSION`, `ALIAS`,
    `INDEX`) control clause formatting.

[yaml_guide]: https://docs.cloud.google.com/bigquery/docs/config-yaml-translation.md
