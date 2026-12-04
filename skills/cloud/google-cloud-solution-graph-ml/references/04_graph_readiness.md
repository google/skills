# Step 4: 5-Pillar Graph ML Readiness Audit

## Table of Contents

-   [The 5 Graph ML Readiness Pillars & Scoring Rubric](#the-5-graph-ml-readiness-pillars--scoring-rubric)
    (lines 26–44)
-   [Pillar 1: Sentinel Super-Hub & Degree Skew Audit](#pillar-1-sentinel-super-hub--degree-skew-audit)
    (lines 50–79)
-   [Pillar 2: Target Connectivity & Orphan Node Rate](#pillar-2-target-connectivity--orphan-node-rate)
    (lines 85–112)
-   [Pillar 3: Feature Semantics & ID-Memorization Hygiene](#pillar-3-feature-semantics--id-memorization-hygiene)
    (lines 118–140)
-   [Pillar 4: Point-in-Time Temporal Feature Hygiene](#pillar-4-point-in-time-temporal-feature-hygiene)
    (lines 144–170)
-   [Pillar 5: PII, Governance & Salted Hashing](#pillar-5-pii-governance--salted-hashing)
    (lines 176–200)
-   [In-Situ Feature Engineering SQL & Mandatory Dry-Run](#in-situ-feature-engineering-sql--mandatory-dry-run)
    (lines 206–257)
-   [Loop-Back Protocols & Transition to Step 5](#loop-back-protocols--transition-to-step-5)
    (lines 263–284)

--------------------------------------------------------------------------------

<a id="the-5-graph-ml-readiness-pillars--scoring-rubric"></a>

## The 5 Graph ML Readiness Pillars & Scoring Rubric

Before allocating compute for GNN training, audit the graph against five
foundational pillars. Each pillar is evaluated using
`scripts/bigquery_graph_readiness_audit.sql` (supplying separate
`{source_node_table}` / `{source_node_pk}` and `{target_node_table}` /
`{target_node_pk}` parameters for heterogeneous/bipartite edges—or the same
table/key on both sides for homogeneous edges—plus `{labeled_node_table}` for
the prediction target table) and recorded in
`assets/graph_readiness_scorecard_template.md`:

| Status       | Threshold       | Meaning & Action                            |
| :----------- | :-------------- | :------------------------------------------ |
| 🟢 **GREEN**  | `>= 95%`        | Excellent data readiness. Proceed directly  |
:              :                 : to model design.                            :
| 🟡 **YELLOW** | `50.0% - 94.9%` | Remediable defect. Apply SQL remediation    |
:              :                 : (`dgf_data_prep.sql`) before training.      :
| 🔴 **RED**    | `< 50.0%`       | Hard blocker. Message passing will collapse |
:              :                 : or explode. Trigger loop-back.              :

--------------------------------------------------------------------------------

<a id="pillar-1-sentinel-super-hub--degree-skew-audit"></a>

## Pillar 1: Sentinel Super-Hub & Degree Skew Audit

In relational databases, missing or default foreign keys are frequently replaced
with sentinel placeholders: `''`, `'-1'`, `'Unknown'`, `'NULL'`, `'0'`, `'N/A'`,
`'0.0.0.0'`, or SQL `NULL`.

-   **The Danger**: A single sentinel IP or device key can accumulate millions
    of edges, forming an artificial "super-hub." During GNN neighborhood
    sampling, this super-hub connects unrelated entities, causing immediate
    Out-Of-Memory (OOM) crashes and diluting learned embeddings.
-   **Audit Metric**: Compute `P99_degree / MEDIAN_degree` and count edges
    pointing to sentinel literals:

    ```sql
    SELECT
      dst_key,
      COUNT(1) AS degree
    FROM `{project_id}.{dataset_id}.graph_edges`
    GROUP BY dst_key
    ORDER BY degree DESC
    LIMIT 10;
    ```
-   **Remedy**: Filter out sentinel literals in feature staging: `WHERE dst_key
    IS NOT NULL AND TRIM(CAST(dst_key AS STRING)) NOT IN ('', '-1', 'Unknown',
    'NULL', '0', 'N/A', '0.0.0.0')`.
-   **Knowledge Catalog Profiling Shortcut**: If Google Cloud Knowledge Catalog
    DataScans (`dataplex datascan`) or third-party profiling stats (Atlan,
    Collibra, Monte Carlo) exist for the tables, inspect the precomputed
    top-frequent values and distinct counts first to identify sentinel hub
    candidates without running expensive full-table scans.

--------------------------------------------------------------------------------

<a id="pillar-2-target-connectivity--orphan-node-rate"></a>

## Pillar 2: Target Connectivity & Orphan Node Rate

GNNs generate predictive power by aggregating feature signals from connected
neighbors.

-   **The Danger**: If target entities are disconnected (degree = 0), message
    passing provides zero topology benefit, reducing the GNN to an inefficient
    Multilayer Perceptron (MLP).
-   **Audit Metric**: Measure orphan percentage on target prediction nodes
    (populating `{orphan_pct}` in `assets/graph_readiness_scorecard_template.md`
    from `scripts/bigquery_graph_readiness_audit.sql`: use
    `isolated_node_ratio * 100` for homogeneous edges where
    `{source_node_table} = {target_node_table}`, or use
    `source_orphan_node_ratio * 100` / `target_orphan_node_ratio * 100` matching
    whichever edge endpoint corresponds to `{labeled_node_table}` — note that
    "target" in `target_orphan_node_ratio` denotes the edge's destination
    endpoint, not necessarily `{labeled_node_table}`):

    ```sql
    SELECT
      COUNTIF(degree = 0) AS orphan_nodes,
      COUNT(1) AS total_target_nodes,
      ROUND(SAFE_DIVIDE(COUNTIF(degree = 0), COUNT(1)) * 100, 2) AS orphan_pct
    FROM target_node_degrees;
    ```
-   **Remedy**: If `orphan_pct > 70%`, evaluate whether additional interaction
    tables exist (Step 2) or whether multi-hop transitive edges should be
    materialized (Step 3).

--------------------------------------------------------------------------------

<a id="pillar-3-feature-semantics--id-memorization-hygiene"></a>

## Pillar 3: Feature Semantics & ID-Memorization Hygiene

To ensure the GNN generalizes inductively to unseen nodes, sanitize input
features:

-   **The Danger**: Including raw identifier strings, random UUIDs, or primary
    keys as trainable features causes the neural network to memorize training
    IDs rather than learning generalizable structural patterns.
-   **Audit Metric**: Verify that every column passed to `dgf` is explicitly
    categorized as `NUMERICAL`, `CATEGORICAL`, or `EXCLUDE`.
-   **Remedy**:
    -   Exclude primary keys, join keys, and foreign keys from the feature
        tensor.
    -   Apply log1p transforms (`LN(COALESCE(x, 0) + 1)`) to heavily skewed
        numerical distributions (e.g., transaction amounts, duration).
    -   One-hot encode or embed low-cardinality categorical features.
    -   **Project Relational Edge Attributes onto Node Tables**: Because
        `dgf.transform.auto_normalize` initializes `normalizers=[]` on all
        `edge_sets` (stripping all edge-level features prior to message
        passing), project critical relational attributes (e.g., scheduled
        turnaround buffers, connection slack minutes, transfer amounts) directly
        onto the endpoint node table in `dgf_data_prep.sql` or reify the edge as
        an intermediate event node. Keep edge tables strictly topological.

--------------------------------------------------------------------------------

## Pillar 4: Point-in-Time Temporal Feature Hygiene

Graph machine learning models are uniquely susceptible to future data leakage
across topological paths.

-   **The Danger**: Calculating aggregated neighbor features using window
    functions without strict temporal bounds (e.g.,
    `OVER (PARTITION BY user_id)`) leaks future transaction information into
    past training samples.
-   **Audit Metric**: Ensure all rolling aggregations enforce point-in-time
    boundaries:

    ```sql
    AVG(amount) OVER (
      PARTITION BY card_id
      ORDER BY UNIX_SECONDS(transaction_timestamp)
      RANGE BETWEEN 86400 PRECEDING AND 1 PRECEDING
    ) AS avg_amount_last_24h
    ```
-   **Remedy**: Reject full-table global aggregations. Enforce strict `ORDER BY`
    temporal windows and point-in-time cutoffs.
-   **Knowledge Catalog Lineage Verification**: Leverage Google Cloud Knowledge
    Catalog Data Lineage (`datalineage.googleapis.com`) or 3rd-party lineage
    graphs (DataHub, Atlan, dbt) to trace the origin of candidate feature
    columns. Flag any feature derived from downstream reporting tables, daily
    rollups materialized post-event, or reverse-ETL syncs that bake in future
    labels.

--------------------------------------------------------------------------------

<a id="pillar-5-pii-governance--salted-hashing"></a>

## Pillar 5: PII, Governance & Salted Hashing

Protecting Personally Identifiable Information (PII) is mandatory before
exporting graph artifacts to Cloud Storage or Colab Enterprise environments.

-   **The Danger**: Exporting unmasked emails, phone numbers, tax IDs, or
    customer names violates enterprise privacy governance and regulatory
    mandates.
-   **Knowledge Catalog Sensitivity & Policy Tag Harvesting**: Before feature
    extraction, inspect data governance metadata across three layers:
    1.  **Google Cloud Knowledge Catalog Aspect Types**: Check for security and
        governance aspects attached to table entries or columns.
    2.  **BigQuery Policy Tags**: Query `INFORMATION_SCHEMA.COLUMN_FIELD_PATHS`
        to identify columns tagged with fine-grained access control taxonomies
        (`policy_tags`).
    3.  **Third-Party Catalog Classifications**: Ingest classification tags
        (`PII`, `SPII`, `CPNI`, `HIPAA`, `GDPR`, `Restricted`) from Collibra,
        Atlan, DataHub, or Unity Catalog.
-   **Remedy**: Apply salted cryptographic hashing (`SHA256`) to entity
    identifiers:

    ```sql
    TO_HEX(SHA256(CONCAT(raw_customer_id, @salt_secret))) AS anonymized_node_id
    ```
-   Drop all plaintext sensitive attributes prior to staging.

--------------------------------------------------------------------------------

<a id="in-situ-feature-engineering-sql--mandatory-dry-run"></a>

## In-Situ Feature Engineering SQL & Mandatory Dry-Run

Consolidate all remediations into a single reproducible BigQuery SQL script,
`dgf_data_prep.sql`:

```sql
CREATE OR REPLACE TABLE `{project_id}.{dataset_id}.dgf_feature_prep` AS
SELECT
  -- Anonymized Primary Key (using query parameter @salt_secret)
  TO_HEX(SHA256(CONCAT(customer_id, @salt_secret))) AS node_id,

  -- Log-transformed numerical features
  LN(COALESCE(lifetime_spend, 0.0) + 1.0) AS log_lifetime_spend,
  LN(COALESCE(login_count, 0) + 1.0) AS log_login_count,

  -- Cyclical temporal features
  SIN(2 * 3.14159265 * EXTRACT(HOUR FROM signup_time) / 24.0) AS sin_signup_hour,
  COS(2 * 3.14159265 * EXTRACT(HOUR FROM signup_time) / 24.0) AS cos_signup_hour,

  -- Categorical bucketing
  CASE
    WHEN tier IN ('VIP', 'Enterprise') THEN 'PREMIUM'
    WHEN tier = 'Standard' THEN 'STANDARD'
    ELSE 'UNKNOWN'
  END AS tier_bucket,

  -- Target label
  is_churned AS target_label,
  signup_time AS event_timestamp
FROM `{project_id}.{dataset_id}.customers_raw`
WHERE customer_id IS NOT NULL
  AND TRIM(CAST(customer_id AS STRING)) NOT IN ('', '-1', 'Unknown', 'NULL', '0', 'N/A', '0.0.0.0');
```

### Mandatory Dry-Run Validation

Before executing DDL that materializes tables, execute a dry run (following
[Usage Attribution](attribution.md)) with a dummy `--parameter=salt_secret`
placeholder so BigQuery validates `@salt_secret` and calculates scanned bytes.
Never pass a production salt secret literal on the CLI; load it from Secret
Manager or an environment variable at execution time:

```bash
bq query \
  --use_legacy_sql=false \
  --dry_run \
  --parameter=salt_secret:STRING:dry_run_placeholder \
  "$(cat dgf_data_prep.sql)"
```

Report the estimated bytes scanned to the user and obtain human authorization
before creating tables.

--------------------------------------------------------------------------------

<a id="loop-back-protocols--transition-to-step-5"></a>

## Loop-Back Protocols & Transition to Step 5

Whenever diagnosing graph readiness audit defects or presenting SQL remediation,
always clearly articulate the deterministic upstream loop-back triggers if
topology issues persist beyond feature-level filtering, so the user knows when
to revisit ontology or staging rather than iterating fruitlessly on SQL filters:

-   **Loop-Back to Step 3 (`Step 4 -> Step 3`, Ontology & Property Graph
    Mapping)**: Triggered when sentinel super-hubs, high orphan rates, or
    extreme degree skew cannot be resolved by filtering alone, indicating
    incorrect edge directionality, bad foreign-key references, missing relation
    types, or uninformative edge definitions.
-   **Loop-Back to Step 2 (`Step 4 -> Step 2`, Data Exploration & Staging)**:
    Triggered when foreign-key join resolution is blocked by missing historical
    entity partitions, missing bridge tables, or when required entity context or
    temporal features are absent from staged tables.

When all 5 pillars achieve 🟢 **GREEN** status (or 🟡 **YELLOW** with verified SQL
remediations applied), synthesize `assets/graph_readiness_scorecard_template.md`
and transition to
[05_gnn_architecture_and_labels.md](05_gnn_architecture_and_labels.md) for GNN
model selection.
