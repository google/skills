# Step 3: Ontology Mapping and Graph Schema Construction

## Table of Contents

-   [Ontology Mapping Foundations](#ontology-mapping-foundations) (lines 19–46)
-   [Node and Edge Schema Specifications](#node-and-edge-schema-specifications)
    (lines 50–92)
-   [Seeding Graph Ontologies from Knowledge Catalog Semantic Models](#seeding-graph-ontologies-from-knowledge-catalog-semantic-models)
    (lines 96–133)
-   [Mandatory Empirical Join-Resolution Verification](#mandatory-empirical-join-resolution-verification)
    (lines 137–180)
-   [Logical Graph Overlay vs. Direct Ingestion](#logical-graph-overlay-vs-direct-ingestion)
    (lines 184–205)
-   [Loop-Back Protocol (Step 3 -> Step 2)](#loop-back-protocol-step-3---step-2)
    (lines 211–229)

--------------------------------------------------------------------------------

## Ontology Mapping Foundations

Step 3 synthesizes the domain entities defined in Step 1 and the staged tables
inventoried in Step 2 into a formal Property Graph schema:

-   **Domain Actors -> Node Sets**: Entities with independent identity, stable
    lifecycles, and primary keys (e.g., `Customer`, `Card`, `Device`,
    `CellTower`).
-   **Domain Interactions -> Edge Sets**: Directed or undirected relationships
    connecting entities:
    -   *1:N Relationships*: Foreign keys embedded directly on child tables
        (e.g., `transactions.card_id` -> `cards.card_id`).
    -   *N:M Relationships & Events*: Dedicated junction tables connecting
        entities (e.g., `transfers`, `calls`, `rotations`).
    -   *Self-Referential / Hierarchical*: Edges connecting nodes within the
        same node set (e.g., `Account.parent_account_id` ->
        `Account.account_id`).

> [!WARNING] **Edge Feature Stripping in DGF (`normalizers=[]`)**: In
> Distributed Graph Flow, `dgf.transform.auto_normalize` initializes
> `normalizers=[]` on all `edge_sets`, silently stripping edge-level numerical
> and categorical columns prior to GNN message passing (causing
> `delta_loss=+0.0000` in `model.analyze()`). **Mandatory Architecture
> Pattern**: Project domain-critical edge attributes (e.g., aircraft turnaround
> slack minutes, tight-connection flags, transaction amounts, transmission
> bandwidth) onto the endpoint or target node tables, or reify the interaction
> into a first-class event node table in SQL (`dgf_data_prep.sql`). Keep edge
> tables strictly topological (`src_id`, `dst_id`).

--------------------------------------------------------------------------------

## Node and Edge Schema Specifications

Decide between a **homogeneous graph** (single node type and single edge type)
and a **heterogeneous graph** (multiple node and edge types):

-   **Homogeneous Graphs**: Simpler to train, lower memory footprint. Best when
    all entities share common feature dimensions (e.g., user-to-user social
    network, router-to-router topology).
-   **Heterogeneous Graphs**: Preserves distinct attribute semantics for
    different entity types without forcing sparse union schemas. Distributed
    Graph Flow (`dgf`) specializes in heterogeneous message passing (`hmpnn`)
    and attention (`hgat`).

### Defining Property Graphs in GoogleSQL (BigQuery / Spanner)

```sql
CREATE OR REPLACE PROPERTY GRAPH `{project_id}.{dataset_id}.fraud_graph`
  NODE TABLES (
    `{project_id}.{dataset_id}.customers`
      KEY (customer_id)
      LABEL Customer
      PROPERTIES (customer_id, signup_timestamp, risk_score),
    `{project_id}.{dataset_id}.cards`
      KEY (card_id)
      LABEL Card
      PROPERTIES (card_id, card_type, issuing_bank)
  )
  EDGE TABLES (
    `{project_id}.{dataset_id}.card_ownership`
      SOURCE KEY (customer_id) REFERENCES customers (customer_id)
      DESTINATION KEY (card_id) REFERENCES cards (card_id)
      LABEL OWNS_CARD
  );
```

> [!TIP] **Bidirectional Sampling in DGF (Avoid Redundant Reversed Edge
> Tables)**: In `dgf`, `SimpleSamplingConfig` defaults to `reverse=True` and
> `hetero_gnn.default_plan` automatically samples and propagates messages
> bidirectionally across every edge set (`(edge, False)` forward and
> `(edge, True)` reverse). Do NOT create duplicate reversed SQL `EDGE TABLES`
> aliases (e.g., `card_owned_by` alongside `card_ownership`); redundant reverse
> edges double graph storage and memory footprint without adding topological
> signal.

--------------------------------------------------------------------------------

## Seeding Graph Ontologies from Knowledge Catalog Semantic Models

When an enterprise data estate is governed by a Knowledge Catalog, bootstrap
initial candidate Node Sets and Edge Sets from catalog semantic representations
rather than designing them manually:

1.  **Google Cloud Knowledge Catalog Semantic Models (`OSI+G`)**:
    -   Inspect registered `semantic-model` and `semantic-entity` entries.
    -   Map `semantic-entity` declarations directly to candidate **Node Sets**.
    -   Map declared relationships (`from` -> `to`, cardinality `ONE_TO_MANY` or
        `MANY_TO_MANY`) directly to candidate **Edge Sets**.
    -   If an existing property graph entry exists
        (`bigquery.googleapis.com/.../propertyGraphs/<name>`), retrieve its
        defined node and edge tables as your baseline ontology.
2.  **Third-Party Catalog ER Models & dbt Test Metadata**:
    -   **Atlan / Collibra / DataHub**: Extract verified relationship edges and
        foreign-key dependencies documented in table asset profiles.
    -   **dbt Documentation & Tests**: Parse `schema.yml` relationship tests
        (`tests: - relationships: to: ref('target_table') field: target_key`) to
        discover implicit foreign keys across staging models.

### Critical Invariant: "Catalog Hints ≠ Physical Graph Truth"

> **CRITICAL INVARIANT ("Catalog Hints ≠ Physical Graph Truth")**: Catalog
> entries reflect declared documentation or schema design, whereas physical
> table data frequently diverges in production:

-   *Format / Padding Mismatches*: Foreign keys stored as `'123'` joining to
    primary keys padded as `'00123'`.
-   *Unresolved Placeholder Sentinels*: Records populated with `'-1'`,
    `'Unknown'`, `'None'`, or `'0000-0000'` that resolve to 0 valid entities.
-   *Partition / Temporal Skew*: Source and destination tables partitioned on
    different timelines, causing edge references to fall into unpopulated
    ranges.

Therefore, catalog semantic models serve strictly as **high-confidence candidate
seeds**. Every catalog-seeded node and edge set MUST pass the mandatory
empirical join-resolution and uniqueness audits below.

--------------------------------------------------------------------------------

## Mandatory Empirical Join-Resolution Verification

> **CRITICAL GOTCHA**: Relational databases and property graph compilers
> (`CREATE PROPERTY GRAPH` or manual edge indexers) compile edge definitions
> syntactically even when foreign keys do not match primary keys at runtime.
> This produces "phantom edges" that silently yield 0 traversals and collapse
> message passing!

Always run an empirical join-resolution check before advancing:

### BigQuery Join Match Rate Audit

```sql
WITH edge_stats AS (
  SELECT
    COUNT(1) AS total_edge_rows,
    COUNT(src.customer_id) AS matched_source_nodes,
    COUNT(dst.card_id) AS matched_dest_nodes,
    COUNTIF(src.customer_id IS NOT NULL AND dst.card_id IS NOT NULL) AS fully_resolved_edges
  FROM `{project_id}.{dataset_id}.card_ownership` e
  LEFT JOIN `{project_id}.{dataset_id}.customers` src
    ON e.customer_id = src.customer_id
  LEFT JOIN `{project_id}.{dataset_id}.cards` dst
    ON e.card_id = dst.card_id
)
SELECT
  total_edge_rows,
  fully_resolved_edges,
  ROUND(SAFE_DIVIDE(fully_resolved_edges, total_edge_rows) * 100, 2) AS resolution_pct,
  CASE
    WHEN SAFE_DIVIDE(fully_resolved_edges, total_edge_rows) >= 0.95 THEN 'PASS (>= 95%)'
    WHEN SAFE_DIVIDE(fully_resolved_edges, total_edge_rows) >= 0.50 THEN 'WARNING (50% - 94.9%)'
    ELSE 'FAIL (< 50% - BLOCKS GNN TRAINING)'
  END AS gate_status
FROM edge_stats;
```

### Common Root Causes of Resolution Failure:

-   **Type Mismatches**: Source key is `STRING` while target key is `INT64`.
-   **String Formatting**: Leading zeros truncated (`00123` vs `123`), uppercase
    vs. lowercase UUIDs, or leading/trailing whitespace (`TRIM(id)` required).
-   **Time Window Drift**: Edges reference historical entities deleted or
    filtered from the node tables.

--------------------------------------------------------------------------------

## Logical Graph Overlay vs. Direct Ingestion

Select the appropriate graph representation strategy based on infrastructure:

### Strategy 1: Logical Graph Overlay (BigQuery Graph / Spanner Graph)

-   **When to use**: Data remains in BigQuery or Spanner; user wants to run
    interactive GQL queries alongside ML feature generation.
-   **Workflow**: Create a `CREATE PROPERTY GRAPH` catalog object. Query paths
    using GQL (`GRAPH_TABLE`), then extract subgraphs into Parquet or pandas
    DataFrames for `dgf`.

### Strategy 2: Direct In-Memory Graph Ingestion (`dgf.data.InMemoryGraph`)

-   **When to use**: Data is staged as BigQuery tables, Spanner tables, or GCS
    Parquet files, and will be consumed directly by `dgf` pipelines.
-   **Workflow**: For tabular nodes without edges,
    `dgf.transform.table2graph(table)` creates an in-memory graph. For
    relational graphs with edges, assemble `dgf.data.InMemoryGraph` with
    `dgf.data.InMemoryNodeSet` and `dgf.data.InMemoryEdgeSet(adjacency=...)`
    without creating an intermediate database graph catalog object. Lower
    administrative overhead.

--------------------------------------------------------------------------------

<a id="loop-back-protocol-step-3---step-2"></a>

## Loop-Back Protocol (Step 3 -> Step 2)

If the ontology mapping encounters blocking discrepancies, trigger an immediate
loop-back to [02_data_exploration.md](02_data_exploration.md):

1.  **Resolution Failure (< 50% Join Match)**: If edge foreign keys cannot
    resolve against node primary keys, return to Step 2 to locate missing
    historical entity partitions or apply key casting/normalization.
2.  **Missing Bridge Entity**: If domain actors cannot be connected directly
    (e.g., `Transactions` share `IP_Address`, but no IP address dimension table
    exists), return to Step 2 to materialize the intermediate bridge entity
    table.
3.  **Composite Key Incompatibility**: If an entity is identified by a composite
    key (e.g., `tenant_id` + `user_id`), return to Step 2 to synthesize a unique
    deterministic surrogate key (`CONCAT(tenant_id, '_', user_id)`).

When all joins resolve at `>= 95%`, proceed directly to
[04_graph_readiness.md](04_graph_readiness.md) to audit graph topology and
feature distributions.
