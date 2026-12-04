# Step 2: Data Exploration and Google Cloud Staging

## Table of Contents

-   [Data Posture Classification](#data-posture-classification) (lines 19–32)
-   [Posture A: Zero-Dataset Novice & Sandbox Starters](#posture-a-zero-dataset-novice--sandbox-starters)
    (lines 38–67)
-   [Posture B: Multi-Source MCP, SaaS & Unstructured Staging Playbook](#posture-b-multi-source-mcp-saas--unstructured-staging-playbook)
    (lines 73–138)
-   [Knowledge Catalog-Driven Asset & Lineage Discovery ("Catalog-First, Scan-Second")](#knowledge-catalog-driven-asset--lineage-discovery-catalog-first-scan-second)
    (lines 144–204)
-   [Posture C: Native Google Cloud Estate Inspection (Metadata-First)](#posture-c-native-google-cloud-estate-inspection-metadata-first)
    (lines 208–283)
-   [Gate 2 Deliverable & Transition to Step 3](#gate-2-deliverable--transition-to-step-3)
    (lines 289–309)

--------------------------------------------------------------------------------

## Data Posture Classification

Once the domain objective is aligned in Step 1, identify the user's data posture
before issuing queries or staging pipelines:

-   **Posture A (Zero-Dataset Novice / Sandbox Starter)**: The user lacks an
    internal dataset or wants to evaluate GNNs in a risk-free environment.
-   **Posture B (External MCP, SaaS Silos & Unstructured Documents)**:
    Enterprise data lives in CRM (Salesforce), ticketing (ServiceNow, Jira),
    cloud storage (Drive, SharePoint, S3), or external databases, requiring
    Google Cloud staging.
-   **Posture C (Native Google Cloud Estate)**: Structured tables already
    reside in
    BigQuery, Spanner, or Cloud Storage Parquet.

--------------------------------------------------------------------------------

<a id="posture-a-zero-dataset-novice--sandbox-starters"></a>

## Posture A: Zero-Dataset Novice & Sandbox Starters

To give beginners an immediate, hands-on experience without requiring custom
data pipelines, provide accessible public datasets:

### 1. Distributed Graph Flow (`dgf`) Built-in Datasets

Directly load benchmark graphs through `dgf.io` loaders inside the training
environment:

```python
import dgf

# OGB benchmark graphs (e.g., arxiv, mag)
graph, schema = dgf.io.fetch_ogb_graph(name="arxiv")

# GraphLand heterophilic / real-world web benchmarks (e.g., tolokers-2, hm-prices, web-fraud)
graph, schema = dgf.io.fetch_graphland_graph(name="tolokers-2")
```

### 2. BigQuery Public Datasets

Query curated graph-friendly relational datasets directly in BigQuery:

-   `bigquery-public-data.crypto_bitcoin`: Transaction inputs, outputs, and
    blocks.
-   `bigquery-public-data.chicago_crime`: Crime incidents, primary types, and
    beats.
-   `bigquery-public-data.github_repos`: Repositories, committers, and file
    dependencies.

--------------------------------------------------------------------------------

<a id="posture-b-multi-source-mcp-saas--unstructured-staging-playbook"></a>

## Posture B: Multi-Source MCP, SaaS & Unstructured Staging Playbook

When source data is distributed across enterprise silos or unstructured files,
guide the practitioner through staging tables into Google Cloud's canonical
graph ML layer (**BigQuery**, **Spanner**, or **Cloud Storage Parquet**):

### 1. SaaS, CRM & ERP Silos

-   **Salesforce & Workday**: Ingest entity tables (`Account`, `Contact`,
    `Opportunity`, `Case`) into BigQuery using BigQuery Data Transfer Service
    (DTS), Datastream Change Data Capture (CDC), or Cloud Data Fusion.
-   **ServiceNow & Jira**: Export incident histories, requester relationships,
    and CI/CD dependency records into Cloud Storage or BigQuery via Application
    Integration.

### 2. Unstructured Documents & Multimodal Evidence (Drive, O365, GCS)

Enterprise knowledge often resides in PDF contracts, incident logs, or shared
spreadsheets:

-   Use Gemini or Document AI via Vertex AI to perform structured entity and
    relation extraction:

    ```json
    {
      "source_entity": "Contract_4910",
      "relation": "SUBSIDIARY_OF",
      "target_entity": "Holding_Corp_X",
      "source_doc_uri": "gs://my-bucket/contracts/2026/doc_4910.pdf",
      "extraction_timestamp": "2026-10-31T20:00:00Z",
      "confidence_score": 0.94
    }
    ```
-   Materialize extracted entities and relations into BigQuery staging tables,
    retaining provenance metadata (`source_doc_uri`, `confidence_score`).

### 3. External Databases & Data Lakes (PostgreSQL, Snowflake, S3)

-   Use **BigQuery Omni** or **BigLake** to query external data in-place without
    duplication.
-   Alternatively, stream changes via **Datastream** directly into BigQuery or
    Cloud Storage Parquet files.

### 4. Relational Entity Tables & Foreign-Key Schema Outlining

Before proceeding to graph ontology mapping in Step 3, you MUST outline the
target relational entity tables and specify the foreign-key relation schemas
connecting them, so Step 3 can verify empirical join resolution against concrete
primary and foreign keys:

-   **Target Relational Entity Tables**:
    -   `accounts`: `account_id` (PK), `account_type`, `creation_timestamp`,
        `status` (ingested from CRM/Salesforce).
    -   `devices`: `device_id` (PK), `device_type`, `ip_subnet`, `first_seen`
        (extracted from access logs).
    -   `transactions`: `transaction_id` (PK), `account_id` (FK), `device_id`
        (FK), `amount`, `event_timestamp` (staged from GCS CSVs).
-   **Foreign-Key Relation Schemas**:
    -   `transactions.account_id -> accounts.account_id` (links transactions to
        owner accounts).
    -   `transactions.device_id -> devices.device_id` (links transactions to
        originating devices).

Establishing these structured relational entity tables and explicit foreign-key
references is mandatory prior to constructing the property graph ontology in
Step 3.

--------------------------------------------------------------------------------

<a id="knowledge-catalog-driven-asset--lineage-discovery-catalog-first-scan-second"></a>

## Knowledge Catalog-Driven Asset & Lineage Discovery ("Catalog-First, Scan-Second")

Before executing blind `INFORMATION_SCHEMA` scans across sprawling databases,
check whether a Knowledge Catalog (Google Cloud Knowledge Catalog or 3rd-party
catalog) governs the data estate.

### 1. Google Cloud Knowledge Catalog (Dataplex)

Google Cloud Knowledge Catalog (formerly Dataplex Universal Catalog) organizes
assets into **Entry Groups**, **Entries**, **Aspect Types**, and **Context
Sets**:

-   **MCP Tool Discovery**: If the `knowledge-catalog` or `dataplex` MCP server
    is available:
    -   `search_entries`: Search entries by unparenthesized domain keywords
        without adding overly restrictive system/type filters:
        `query="customer transactions projectid:{project_id} -name:staging"`
    -   `lookup_context`: Retrieve full metadata, including business glossaries,
        data stewards, schema descriptions, and attached Aspect Types.
-   **CLI Fallback with Usage Attribution**: Follow
    [Usage Attribution](attribution.md) when executing `gcloud` CLI commands:

    ```bash
    # Search for curated assets and certified Data Products
    gcloud dataplex entries search \
      "customer transactions fraud projectid:{project_id} -name:staging" \
      --project={project_id} --limit=50

    # Look up specific table entry and its aspect types
    gcloud dataplex entries lookup \
      "projects/{project_id}/locations/{location}/entryGroups/@bigquery/entries/bigquery.googleapis.com/projects/{project_id}/datasets/{dataset_id}/tables/{table_id}"
    ```

-   **Automated Data Lineage (`datalineage.googleapis.com`)**: Query automated
    table and column lineage graphs. Favor **System-of-Record / Certified Data
    Products** over downstream reporting views that bake in post-event
    aggregations or leaking future signals.

### 2. Third-Party Enterprise Knowledge Catalogs

Enterprise environments frequently maintain metadata in third-party catalogs:
**Collibra**, **Atlan**, **Alation**, **DataHub**, **Databricks Unity Catalog**,
**Snowflake Horizon**, **Informatica CDGC**, or **OpenMetadata / Apache Atlas**.
Support these via three consumption paths:

-   **Path A — Live MCP / API Connector**: When an MCP connector is mounted
    (`datahub`, `atlan`, `collibra`, `alation`), invoke MCP tools to retrieve
    certified glossary terms, entity schemas, upstream/downstream lineage edges,
    and data governance classifications.
-   **Path B — Federation / Sync into Google Cloud Knowledge Catalog**: Many
    enterprises sync 3rd-party catalog metadata into Google Cloud Knowledge
    Catalog via partner connectors, OpenLineage, or custom `EntryGroups` and
    `AspectTypes`.
    Query these federated entries through Dataplex search.
-   **Path C — Offline Metadata Export Ingestion**: When live network or MCP
    access is unavailable, ingest static catalog exports:
    -   Business glossary exports (CSV, JSON, Markdown).
    -   Semantic models and OpenMetadata / `OSI+G` schema descriptors (YAML).
    -   `dbt` compilation artifacts (`target/manifest.json` and
        `target/catalog.json`) to extract table documentation, primary keys, and
        declared relational tests (`relationships: to=ref(...)`).

--------------------------------------------------------------------------------

## Posture C: Native Google Cloud Estate Inspection (Metadata-First)

For data already present in BigQuery or Spanner, perform metadata-first
discovery to understand tables, partitions, and primary keys **without running
costly full-table scans**:

### 1. BigQuery Metadata Discovery

Inspect schema catalogs with low-overhead queries:

```sql
-- Inventory dataset tables, row counts, and storage footprint (TABLE_STORAGE is region-scoped)
SELECT
  table_name,
  table_type,
  total_rows,
  total_logical_bytes,
  creation_time
FROM `{project_id}`.`region-{region}`.INFORMATION_SCHEMA.TABLE_STORAGE
WHERE table_schema = '{dataset_id}'
ORDER BY total_rows DESC;

-- Inspect column datatypes and nullability
SELECT
  table_name,
  column_name,
  data_type,
  is_nullable
FROM `{project_id}.{dataset_id}.INFORMATION_SCHEMA.COLUMNS`
WHERE table_name IN ('users', 'transactions', 'devices');
```

### 2. Spanner Graph Catalog Discovery

If using Spanner Graph, inspect registered property graphs:

```sql
SELECT
  table_name,
  column_name,
  spanner_type
FROM INFORMATION_SCHEMA.COLUMNS
WHERE table_schema = '' AND table_name IN ('Accounts', 'Transfers');

SELECT
  property_graph_name,
  property_graph_metadata_json
FROM INFORMATION_SCHEMA.PROPERTY_GRAPHS;

-- Optional: extract nodeTables and edgeTables from property_graph_metadata_json
SELECT
  pg.property_graph_name,
  'NODE' AS kind,
  JSON_VALUE(nt, '$.name') AS table_name
FROM INFORMATION_SCHEMA.PROPERTY_GRAPHS AS pg,
UNNEST(JSON_QUERY_ARRAY(pg.property_graph_metadata_json, '$.nodeTables')) AS nt
UNION ALL
SELECT
  pg.property_graph_name,
  'EDGE' AS kind,
  JSON_VALUE(et, '$.name') AS table_name
FROM INFORMATION_SCHEMA.PROPERTY_GRAPHS AS pg,
UNNEST(JSON_QUERY_ARRAY(pg.property_graph_metadata_json, '$.edgeTables')) AS et;
```

### 3. Timestamp Coverage & Partitioning

Verify that timestamps exist for temporal train/validation splitting:

```sql
SELECT
  MIN(transaction_timestamp) AS min_event_time,
  MAX(transaction_timestamp) AS max_event_time,
  COUNT(1) AS total_events
FROM `{project_id}.{dataset_id}.transactions`;
```

--------------------------------------------------------------------------------

<a id="gate-2-deliverable--transition-to-step-3"></a>

## Gate 2 Deliverable & Transition to Step 3

To pass **Gate 2 (Google Cloud Staged Table Inventory)**:

1.  Outline concrete target relational entity tables (e.g., `accounts`,
    `transactions`, `devices`) and specify foreign-key relation schemas (e.g.,
    `transactions.account_id -> accounts.account_id`,
    `transactions.device_id -> devices.device_id`) connecting them before
    proceeding to graph ontology mapping.
2.  Deliver a structured summary table detailing:
    -   Identified Node Entity candidate tables (e.g., `accounts`, `devices`,
        `merchants`).
    -   Identified Relational / Event candidate tables (e.g., `transactions`,
        `logins`, `referrals`).
    -   Foreign-key join relation schemas connecting entities.
    -   Storage location (`BigQuery`, `Spanner`, `gs://{bucket}/parquet`).
    -   Scale (row count, partition column, timestamp range).
3.  Obtain user sign-off on the staged data inventory.
4.  Transition directly to [03_ontology_mapping.md](03_ontology_mapping.md) to
    map these tables into a formal property graph ontology and verify join
    resolution.
