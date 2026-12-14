---
name: spanner-graph-schema-best-practices
metadata:
  version: "1.0.3"
  publisher: google
  category: Databases
description: >-
  Designs, reviews, and optimizes physical table schemas, indexes, and graph
  topologies for Spanner Graph on Google Cloud. Use when creating a new Spanner
  Graph schema, selecting node and edge primary key types, optimizing forward,
  reverse, or per-node Top-K edge traversals, designing interleaved node or edge
  tables and covering indexes, configuring cascading deletes and row deletion
  policies (TTL), evaluating schematized versus schemaless dynamic label graphs,
  or folding 1:1 and N:1 edges into node tables. Don't use for tuning GQL query
  syntax or execution plans without schema changes (use
  spanner-graph-query-tuning), or when creating a zero-change graph overlay on
  existing relational tables (use spanner-relational-to-graph).
---

# Spanner Graph Schema Design & Topology Best Practices

Design and optimize physical table layouts, primary keys, secondary indexes, and
graph topologies for **Spanner Graph** (`CREATE PROPERTY GRAPH`) to maximize
performance.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Safety & Verification Rules

- **Obtain Confirmation Before Mutating Remote Databases**: Do not execute
  `gcloud spanner databases ddl update`, `create`, or `delete` against a remote
  Spanner instance without explicit user confirmation, because DDL mutations on
  live databases can trigger long-running schema backfills or break production
  queries. Always validate candidate DDL on the local Spanner Emulator first or
  output the DDL commands for user approval.
- **Obtain Confirmation Before Changing the Google Cloud Environment**: Ask the
  user before running `gcloud services enable`, changing the active project or
  billing account, or creating or deleting Spanner instances, because these
  commands change the user's Google Cloud environment and can incur costs.
- **Inspect Live Catalog Read-Only**: When reviewing an existing Spanner
  database, export the schema with `gcloud spanner databases ddl describe
  {database_id} --instance={instance_id} --project={project_id}` rather than
  guessing column types or key orders.

## Prerequisites & Google Cloud Environment Setup

Before running `gcloud spanner` or emulator commands, verify these requirements
(see `spanner-basics` for instance provisioning and MCP setup):

- **Google Cloud CLI & Static Fallback**: Check if the gcloud CLI is installed
  (never install it without explicit user permission; see
  [Install the gcloud CLI](https://docs.cloud.google.com/sdk/docs/install-sdk.md)).
  If the gcloud CLI or the emulator is unavailable, generate and review DDL
  statically using the rules and reference templates below.
- **Project, Billing & API**: Set the target project (`gcloud config set project
  {project_id}`), ensure an active billing account is attached (required even
  for free trial instances; see
  [Spanner pricing](https://cloud.google.com/spanner/pricing) and
  [Google Cloud pricing](https://cloud.google.com/pricing)), and after user
  confirmation run `gcloud services enable spanner.googleapis.com
  --project={project_id}`.
- **Authentication & Least-Privilege Identity and Access Management (IAM)**:
  Authenticate via `gcloud auth login`, `gcloud auth application-default login`,
  or `GOOGLE_APPLICATION_CREDENTIALS`. Use `roles/spanner.databaseReader` (or
  `roles/spanner.viewer`) for read-only `ddl describe`, and
  `roles/spanner.databaseAdmin` for creating databases or applying DDL updates.
- **Region & Instance Config**: Select a supported configuration such as
  `regional-us-central1` (`gcloud config set spanner/instance {instance_id}`;
  see [Instance configurations](https://docs.cloud.google.com/spanner/docs/instance-configurations.md)
  and [Google Cloud locations](https://cloud.google.com/about/locations)).

## Terminology Glossary

For core Spanner Graph concepts (`Node table`, `Edge table`, `Label`,
`Property`), see the
[Spanner Graph schema overview](https://docs.cloud.google.com/spanner/docs/graph/schema-overview.md).
Use these optimization-specific terms consistently when reasoning about and
explaining Spanner Graph schemas:

Term | Definition
--- | ---
**Folded edge** | A `many-to-{0,1}` or `many-to-1` edge stored as a foreign-key column on the source node table, projected via `{node_table} AS {edge_type}` instead of a separate edge table.
**1:N containment child node** | A node table interleaved in its parent node table (`INTERLEAVE IN PARENT`) because each child is owned by exactly one parent; it serves as both a node type and the parent-to-child edge type.
**Remote interleaved index** | A secondary index on an edge table co-located with the destination node table via `INTERLEAVE IN {dest_node_table}` (no `PARENT` keyword) to accelerate reverse traversal.
**Hub / super node** | A node with thousands or millions of incoming or outgoing edges.

## Core Schema Design Workflow

Follow this 5-step workflow when designing a new Spanner Graph schema or
optimizing an existing one.

**MUST READ**: Steps 1–4 below summarize the core rules and guardrails. Complete
decision matrices, trade-offs, and full multi-table `CREATE TABLE`,
`CREATE INDEX`, and `CREATE PROPERTY GRAPH` DDL templates live in the reference
guides—read [Topology & Edge Folding](references/topology-and-edge-folding.md)
(Steps 1–2) and
[Edge Traversal & Indexing](references/edge-traversal-and-indexing.md)
(Steps 3–4) before recommending or generating DDL.

### Step 1: Choose Schematized vs. Schemaless Data Management

Select the graph storage model based on schema stability and query patterns.
Read the *Compare schema types* section of the official
[Spanner Graph schema design best practices](https://docs.cloud.google.com/spanner/docs/graph/best-practices-designing-schema.md)
alongside Section 1 of
[Topology & Edge Folding](references/topology-and-edge-folding.md) for full DDL:

Option | Best For | Key Mechanism
--- | --- | ---
**Schematized (Default)** | Stable domain models, strong type enforcement, non-JSON native types (`TIMESTAMP`, `INT64`, `NUMERIC`), and single-type quantified paths | Separate typed node/edge tables with explicit `LABEL` and `PROPERTIES (col1, col2)` declarations
**Schemaless (Hybrid Properties Design)** | Many node or edge types that are impractical to maintain as separate tables, frequently evolving schemas, polymorphic edges connecting many node types, or latency-sensitive quantified path queries (`-{1, 3}->`) spanning multiple node or edge labels | Single node table and single edge table using `DYNAMIC LABEL (label)` and `DYNAMIC PROPERTIES (properties)`, plus an explicit `PROPERTIES (...)` list keeping frequently filtered/indexed columns as typed static properties alongside the `JSON` payload

If the user hasn't already described their schema and workload, ask before
choosing: how many node and edge types they need to maintain (for example, more
than 50 node types and 150 edge types), and whether latency-sensitive queries
traverse multiple labels (for example, `-[:Transfer|Withdraw]->{1, 3}`) across a
large number of intermediate paths (for example, more than 10,000).

Store `DYNAMIC LABEL` values in lowercase and enforce it with
`CHECK (label = LOWER(label))`. Rows with uppercase or mixed-case label values
silently get no dynamic label and drop out of labeled `MATCH` patterns (query
labels themselves are case-insensitive).

### Step 2: Optimize Physical Primary Keys & Topology Restructuring

Before creating secondary indexes, optimize physical table topology so common
traversals execute as local primary-key prefix seeks instead of distributed
joins. See [Topology & Edge Folding](references/topology-and-edge-folding.md)
for full multi-table DDL examples:

1. **Re-Key Standalone Edge Tables by `(src_id, dst_id, [edge_id])`, Enforce
   `NOT NULL`, and Prefer `INT64` / Native `UUID` Keys**:
   - Avoid a synthetic `PRIMARY KEY (edge_id)` as the leading key column on an
     edge table, because outgoing traversals from a source node cannot seek on
     `src_id` and must scan the table or rely on a secondary index.
   - Define `PRIMARY KEY ({src_key_cols}, {dst_key_cols}, [{uniquifier_col}])`,
     declare all primary key and endpoint foreign key columns `NOT NULL`
     (eliminating null-check branches in execution plans), and interleave the
     edge table into its source node table (`INTERLEAVE IN PARENT
     {source_node_table} ON DELETE CASCADE`; see Section 1 of
     [Edge Traversal & Indexing](references/edge-traversal-and-indexing.md)).
   - Prefer `INT64` keys (bit-reversed sequence or random/hashed `INT64`) on
     traversal-heavy graphs. If UUIDs are needed, use native `UUID` (16 bytes)
     rather than `STRING(36)`: 36-byte string keys widen secondary indexes and
     slow multi-hop joins.
2. **Advanced — Co-Locate Strict 1:N Containment Child Node Tables
   (`INTERLEAVE IN PARENT`)** (see Section 3 of
   [Topology & Edge Folding](references/topology-and-edge-folding.md)):
   - **Cardinality Guardrail — Strict `1:N` Containment Only**: Use this only
     when each child node is owned by exactly one parent node and cannot exist
     without it (for example, `IpCard` in one `IpNode`, or `Subnet` in one
     `Vpc`). If the relationship is many-to-many (`M:N`)—such as `IpCard` or
     `Vrf` connecting to multiple `IpNode`s—or the child is an independent
     entity, **never** interleave the child node table under the other node
     table; keep both standalone and model the edge in a dedicated interleaved
     edge table (Step 2.1). Confirm cardinality with the user first.
   - When strict `1:N` containment applies, prefix the child primary key with
     the parent key (`PRIMARY KEY ({parent_key}, {child_key}), INTERLEAVE IN
     PARENT {parent_node_table} ON DELETE CASCADE`) and project the child table
     in both `NODE TABLES` and `EDGE TABLES` (`{child_table} AS {edge_type}`).
   - **Always Reference the Full Composite Key**: Declare `KEY ({parent_key},
     {child_key})` on the child node table and list every key column in any
     `SOURCE KEY` or `DESTINATION KEY` referencing it; partial-key references
     are accepted by Spanner and silently match every row sharing that prefix.
3. **Fold `many-to-{0,1}` and `many-to-1` Edges into the Source Node Table**
   (see Section 4 of
   [Topology & Edge Folding](references/topology-and-edge-folding.md)):
   - When each source node has **at most one** outgoing edge of a given type
     (`many-to-{0,1}` or `many-to-1`, such as
     `(IpNode)-[:ipOnOptical]->(OpticalNode)`), store the target key as a column
     on the source node table and project that table in both `NODE TABLES` and
     `EDGE TABLES` (`{source_table} AS {edge_alias}`). A `NULL` target key
     represents no edge (`many-to-0`). Folding removes a table to maintain and
     write; query speedup is modest and appears when filtering or returning
     source-node properties (key-only traversals perform the same as an
     interleaved edge table).
   - **Enforce the Folded Foreign Key, Never `ON DELETE CASCADE`**: Declare an
     enforced `FOREIGN KEY` to the target node table (never `ON DELETE CASCADE`,
     which would delete source node rows; clear target keys to `NULL` before
     deleting a target node). Use `NOT ENFORCED` only for target tables with
     high-degree hub nodes after confirming the trade-off with the user.
   - **Cardinality Guardrail — Do Not Fold `M:N` Edges into Node Tables**: Never
     fold an `M:N` edge into a node table by adding `target_id` to the node's
     primary key—doing so duplicates node rows per connected target and corrupts
     node-level aggregations like `MATCH (n:Node) RETURN COUNT(n)`. Keep `M:N`
     edges in a dedicated edge table interleaved in the source node table.
4. **Consolidate 1:1 Subtype Nodes & Fold 1:1 Intermediate Pass-Through Hops**
   (see Section 5 of
   [Topology & Edge Folding](references/topology-and-edge-folding.md)):
   - Merge fragmented 1:1 subtype tables sharing the same entity key (for
     example, `RouterNode`, `SwitchNode`, `FirewallNode`) into one unified node
     table (`DeviceNode`) with a type discriminator column (`device_type`).
   - If there is no need to model an intermediate 1:1 pass-through node type in
     the graph (such as `CableNode` in
     `Router <-[:terminatedBy]- CableNode -[:terminatedBy]-> Router`), fold it
     into a single edge table (`CableLink`) so each endpoint-to-endpoint step is
     1 hop instead of 2 (halving path hop depth). Because its attributes become
     edge properties and it can no longer be matched as a node or hold its own
     edges, **confirm with the user before choosing this model**.
5. **Align Shared Label Properties and Graph-Wide Property Types** (see
   Section 2 of
   [Topology & Edge Folding](references/topology-and-edge-folding.md)):
   - Every table sharing a `LABEL` must expose identical property names and SQL
     data types. Across the **entire property graph** (even across unrelated
     labels or between nodes and edges), any property with the same exposed name
     must have the same SQL type (`The property declaration of 'id' has type
     conflicts...`). Use column aliases or `CAST({col} AS {target_type}) AS
     {property_name}` in `PROPERTIES (...)` when underlying column types differ.

### Step 3: Optimize Forward & Reverse Edge Traversals

Configure physical co-location, foreign keys, and covering indexes for all
remaining edge tables (see Sections 1–2 of
[Edge Traversal & Indexing](references/edge-traversal-and-indexing.md) for full
DDL):

1. **Forward Traversal (`(src)-[e]->(dst)`)**:
   - Interleave the edge table into the source node table (`INTERLEAVE IN PARENT
     {source_node_table} ON DELETE CASCADE`) and add `FOREIGN KEY
     ({dst_key_cols}) REFERENCES {dest_node_table} ({dst_key_cols})` so the
     optimizer can prune the destination node table scan when queries only need
     the destination key.
   - For target node tables in datasets with high-degree **hub / super nodes**
     (thousands or millions of concurrent incoming edges), consider a
     table-level informational foreign key (`NOT ENFORCED`, configured on the
     table's `FOREIGN KEY` constraint rather than per node) to avoid write lock
     contention on hub rows while preserving join elimination. Confirm this
     trade-off with the user first: `NOT ENFORCED` does not prevent dangling
     edges, and because the optimizer relies on it, queries can return wrong
     results if an edge points to a missing node. Keep it enforced when strict
     referential integrity is required.
2. **Reverse (`(dst)<-[e]-(src)`) & Any-Direction (`(a)-[e]-(b)`) Traversal**:
   - Create a **Remote Interleaved Index** keyed by `({dst_key_cols},
     {src_key_cols})` with `STORING ({edge_properties})` and `INTERLEAVE IN
     {dest_node_table}` (no `PARENT` keyword).
   - **`INTERLEAVE IN PARENT` vs. `INTERLEAVE IN`**: Base-table `INTERLEAVE IN
     PARENT` requires exact column name, type, and order matching; secondary
     index `INTERLEAVE IN {dest_node_table}` uses *positional type matching*, so
     `{dst_id}` co-locates in `{dest_node_table}`'s split even when column names
     differ.
   - **Store Non-Key Edge Columns by Default**: Putting `{src_id}` in the index
     key and all non-key edge columns in `STORING` (matching the Spanner Graph
     UI modeler) enables 100% index-only scans without back-joining to the base
     edge table. For tables with many or wide columns, discuss with the user
     which frequently accessed properties to keep in `STORING`.
   - **Undirected Queries on Directed Edges (`-[e:Transfers]-{1,4}`)**: Use
     plain any-direction traversal backed by the reverse index above. Do not add
     a swapped-key reverse edge type in `CREATE PROPERTY GRAPH` for performance:
     label unions (`-[:Transfers|ReverseTransfer]->{1,3}`) evaluate a union at
     every hop and are slower than `-[:Transfers]-{1,3}`.
   - **Mutually Symmetric Relationships (`Friend`, `Peer`) Stored as Directed
     Pairs**: When storing both `(A, B)` and `(B, A)` in one transaction under
     `PRIMARY KEY (src_id, dst_id)`, always query with directed `-[:Friend]->`
     for single-prefix seeks (especially on high-degree nodes). Never query a
     double-stored edge table with undirected `-[:Friend]-`: it matches both
     rows, returns every neighbor twice, and full-scans if no reverse index
     exists.

### Step 4: Add Property-Filtering Indexes & Prevent Dangling Edges

Initial schema creation only requires primary keys and topology/reverse indexes
(Steps 2–3); add property-filtering indexes only when queries filter (`WHERE` /
`FILTER`) or sort (`ORDER BY ... LIMIT k`) on non-key properties (see Sections
3–4 of [Edge Traversal & Indexing](references/edge-traversal-and-indexing.md)):

1. **Node Property Filtering Indexes**: Index frequently filtered node columns
   with `STORING (...)` for projected columns. Use `WHERE {col} IS NOT NULL`
   (NULL-filtered index) for sparse properties to save storage and write I/O.
2. **Edge Property Filtering & Per-Node Top-K Indexes**:
   - Lead the index with the traversal endpoint key followed by the filtered
     column and `INTERLEAVE IN {endpoint_node_table}`.
   - For per-node Top-K queries (`ORDER BY e.{ts} DESC LIMIT k`) on high-degree
     nodes, index `({src_id}, {ts} DESC) STORING (...)` interleaved in the
     source node table so Spanner pushes `LIMIT k` into the index scan and reads
     only `k` rows instead of sorting the full adjacency list.
   - Never list the edge table's primary key columns in `STORING`; every index
     already includes them and Spanner rejects the DDL.
3. **Referential Integrity & TTL (`ROW DELETION POLICY`)**:
   - Prevent dangling edges with `INTERLEAVE IN PARENT {source_node_table} ON
     DELETE CASCADE` plus `FOREIGN KEY ... ON DELETE CASCADE` on the destination
     node.
   - **Same-Node-Type Edge Exception**: When an edge connects two nodes of the
     **same** table (e.g., `Account -> Account` in `AccountTransferAccount`),
     Spanner forbids combining `INTERLEAVE IN PARENT Account ON DELETE CASCADE`
     with a second `ON DELETE CASCADE` foreign key to `Account`. If symmetric
     cascading deletes are required when either endpoint is deleted, make the
     edge table standalone (not interleaved) with two enforced
     `FOREIGN KEY ... REFERENCES Account (id) ON DELETE CASCADE` constraints.
   - When adding `ROW DELETION POLICY (OLDER_THAN({timestamp_col}, INTERVAL {n}
     DAY))` to a node table, ensure all attached edge tables either cascade
     deletes (`ON DELETE CASCADE`) or use `NOT ENFORCED` foreign keys (leaving
     dangling edges for application cleanup); otherwise Spanner rejects the node
     TTL policy because enforced non-cascading child edges block expiration.

### Step 5: Validate Schema DDL & Tear Down Temporary Resources

Validate generated DDL against the real Spanner engine before presenting it as
final:

1. **Preferred — User-Confirmed Spanner Instance**: Ask for a dev/test instance
   and confirm the instance and temporary database name before creating anything
   (creating a database can incur costs). Never apply unvalidated DDL to an
   existing database containing data:
   ```bash
   gcloud spanner databases create {temp_database_id} \
     --instance={instance_id} --project={project_id} --ddl-file={schema_file}
   ```
2. **Fallback — Local Spanner Emulator**: Follow the
   [Spanner Emulator guide](https://docs.cloud.google.com/spanner/docs/emulator.md)
   (ask before installing). Create an isolated config
   (`gcloud config configurations create emulator --no-activate`) and pass
   `--configuration=emulator` on every command so DDL never reaches a real
   instance. Note to the user that emulator validation is best-effort and
   recommend re-validating on a real instance before production. If neither
   the gcloud CLI nor the emulator is available, verify statically against the
   checklist below.
3. **Fix & Clean Up**: Resolve any compiler errors (mismatched shared label
   properties, partial-key references, conflicting same-type cascades) and
   re-run until clean. Delete temporary validation resources when done
   (`gcloud spanner databases delete {temp_database_id} --instance={instance_id}
   --quiet`, plus `--configuration=emulator` and `gcloud spanner instances
   delete {instance_id} --quiet --configuration=emulator` for temporary emulator
   instances), then run the checklist below.

## Schema Verification Checklist

- [ ] **Compact, Non-Monotonic Primary Keys**: Avoid sequential timestamps or
      auto-incrementing integers as leading keys; prefer random/bit-reversed
      `INT64` or native `UUID` over `STRING(36)`.
- [ ] **Edge Key Prefix & Co-Location**: Dedicated `M:N` edge tables use
      `PRIMARY KEY ({src_key}, {dst_key}, ...)` and `INTERLEAVE IN PARENT
      {source_node_table}`.
- [ ] **Strict 1:N Interleaved Child Nodes**: Interleaved child node tables
      represent strict `1:N` containment only; `M:N` relationships use dedicated
      edge tables.
- [ ] **User-Confirmed Pass-Through Hop Folding**: Any 1:1 intermediate node
      folded into an edge table (removed from the graph schema) was explicitly
      confirmed with the user.
- [ ] **Cardinality-Safe Edge Folding**: Only `many-to-{0,1}` / `many-to-1`
      edges are folded into source node tables (`Table AS Edge`); `M:N` edges
      stay in separate edge tables so `COUNT(n)` is never inflated, and folded
      foreign keys are enforced without `ON DELETE CASCADE`.
- [ ] **Reverse Traversal Index Coverage**: Every reverse (`<-[e]-`) or
      any-direction (`-[e]-`) edge has a covering index on `({dst_key},
      {src_key})` with `STORING (...)` (and `INTERLEAVE IN {dest_node_table}`
      when key prefixes align).
- [ ] **Destination Join Elimination**: Edge tables define foreign keys on
      `DESTINATION KEY` columns (enforced by default; `NOT ENFORCED` only for
      hub nodes after user confirmation).
- [ ] **Shared Label Uniformity**: Shared `LABEL`s across tables (and identical
      property names graph-wide) expose matching SQL types (using `CAST` where
      needed).
- [ ] **Dangling Edge & TTL Safety**: `ON DELETE CASCADE` and `ROW DELETION
      POLICY` rules are consistent across parent nodes and attached edges
      (including the same-node-type cascade exception).

## Reference Guides

- [Edge Traversal & Indexing](references/edge-traversal-and-indexing.md):
  Complete DDL patterns for forward interleaving, destination foreign keys,
  reverse covering `STORING` indexes, property-filtering indexes, same-node-type
  cascades, and TTL policies.
- [Topology & Edge Folding](references/topology-and-edge-folding.md): Decision
  matrix for schematized vs. schemaless graphs, multi-table label alignment, 1:N
  node hierarchy interleaving, 1:1 subtype consolidation, and cardinality-safe
  `many-to-{0,1}` / `many-to-1` edge folding.
- [Official Spanner Graph Schema Design Best Practices](https://docs.cloud.google.com/spanner/docs/graph/best-practices-designing-schema.md):
  Google Cloud documentation for Spanner Graph physical schema design.

If you need product information that's not found in these references, use the
`search_documents` tool of the Developer Knowledge MCP server.
