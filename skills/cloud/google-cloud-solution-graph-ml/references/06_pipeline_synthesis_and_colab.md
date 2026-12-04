# Step 6: Pipeline Synthesis, DGF Code Generation, and Colab Enterprise Hosting

## Table of Contents

-   [Two-Stage Modular Architecture: Handoff Seam & DGF Engine](#two-stage-modular-architecture-handoff-seam--dgf-engine)
    (lines 24–44)
-   [Hard Pipeline Synthesis Invariants](#hard-pipeline-synthesis-invariants)
    (lines 48–70)
-   [Verified Code Templates by Scale Tier](#verified-code-templates-by-scale-tier)
    (lines 74–267)
    -   [Tier 1: Single-VM In-Memory (`dgf.learning` 10-Line API)](#tier-1-single-vm-in-memory-dgflearning-10-line-api)
        (lines 76–168)
    -   [Tier 2: Distributed Beam on Dataflow (`dgf.beam`)](#tier-2-distributed-beam-on-dataflow-dgfbeam)
        (lines 170–231)
    -   [Tier 3: Custom Flax Backbone (`dgf.jax.layers`)](#tier-3-custom-flax-backbone-dgfjaxlayers)
        (lines 233–267)
-   [Colab Enterprise Packaging & Google Cloud Console Import](#colab-enterprise-packaging--google-cloud-console-import)
    (lines 273–329)

--------------------------------------------------------------------------------

<a id="two-stage-modular-architecture-handoff-seam--dgf-engine"></a>

## Two-Stage Modular Architecture: Handoff Seam & DGF Engine

Pipeline generation in this solution follows a decoupled two-stage architecture:

```mermaid
flowchart LR
    S5[Step 5 Handoff] --> HandoffSpec["assets/pipeline_handoff_spec.yaml"]
    HandoffSpec --> DGFModule[Embedded DGF Synthesis Module]
    DGFModule --> ColabBuilder["scripts/build_colab_notebook.py"]
    ColabBuilder --> Notebook[Jupyter / Colab Enterprise .ipynb]
```

1.  **Stage 1 (Contract Serialization)**: The agent serializes all upstream
    parameters (ontology, schema semantics, scale tier, label horizon, and
    search space) into `assets/pipeline_handoff_spec.yaml` as a standalone
    execution contract.
2.  **Stage 2 (Synthesis Backend)**: The embedded DGF synthesis backend reads
    this contract and generates runnable Distributed Graph Flow (`dgf`) Python
    code and accompanying SQL DDL. When a standalone DGF skill is introduced in
    future iterations, this seam allows transparent delegation without changing
    the conversational workflow.

--------------------------------------------------------------------------------

## Hard Pipeline Synthesis Invariants

Every synthesized pipeline MUST satisfy four mandatory invariants:

1.  **Zero External Graph Library Imports**: Strictly prohibit
    `import torch_geometric`, `import dgl`, or `import spektral`. All graph
    structures, sampling, and neural layers must use official `dgf` APIs to
    ensure compatibility with DGF sampling, validation, and Colab Enterprise
    templates.
2.  **Mandatory Primary Key ID Feature Exclusion**: Entity primary keys (marked
    `#id` in DGF schema) must be explicitly dropped from model features using
    `dgf.transform.filter_schema(...)` to prevent memorization leaks.
3.  **Mandatory Pre-Flight Validation Check**: Before dropping primary keys,
    invoke `dgf.validate.validate_graph(graph, schema)` to confirm feature
    shapes and adjacency indexes. This must occur **before** `filter_schema` and
    `filter_graph` drop `#id`, because `validate_graph` defaults to
    `raise_on_warning=True` and enforces primary key existence (`#id`). If
    validation fails, loop back to
    [04_graph_readiness.md](04_graph_readiness.md).
4.  **Mandatory 0-Hop Tabular Baseline**: In all Tier 1 notebooks, the generated
    script must train both a **0-hop tabular feature baseline** (`num_layers=0`,
    `num_sampling_hops=0`) and a **k-hop GNN** (`num_layers=2`,
    `num_sampling_hops=2`) to verify true graph lift before tuning.

--------------------------------------------------------------------------------

## Verified Code Templates by Scale Tier

### Tier 1: Single-VM In-Memory (dgf.learning 10-Line API)

In-memory pattern for `dgf.learning` execution inside a single VM or Colab
Enterprise runtime. Scale tier selection is user-configurable via
`assets/pipeline_handoff_spec.yaml`:

-   **Standard Runtime Defaults (`routing_mode: "AUTO"`)**: Calibrated for
    standard 16–32 GB runtimes (`< 10M` edges and `< 4 GB` feature footprint).
-   **High-RAM Single-VM Scaling (`routing_mode: "USER_OVERRIDE"`)**: When
    provisioned on high-memory hardware (e.g., `m3-ultramem-64` with 1,952 GB
    (~1.95 TB) RAM, `m3-ultramem-128` with 3,904 GB RAM, or `n2-highmem-128`
    with 864 GB RAM), Tier 1 scales seamlessly to **1B+ edges and 60+ GB of
    features entirely in memory** without Apache Beam or Dataflow operational
    overhead. Always explicitly calculate and validate the estimated
    in-memory footprint using rough sizing heuristics (CSR/CSC adjacency
    structure ~16–24 bytes/edge plus feature tensors, targeting ~2.5x–3.0x
    working-memory headroom for minibatch buffers and Optax optimizer states)
    against `target_vm_ram_gb` before confirming the Tier 1 override so OOM
    failures are caught before execution.

```python
import dgf
from IPython.display import display

# 1. Ingest graph from BigQuery Property Graph (or Spanner / benchmark starter)
graph, schema = dgf.io.read_bigquery_graph(
    project="{project_id}",
    dataset="{dataset_id}",
    graph="{graph_id}",
    work_dir="gs://{bucket_name}/tmp",
)

# 2. Semantic inference, binary target typing & creation timestamp (1-arg infer_schema_semantic)
schema = dgf.analyse.infer_schema_semantic(schema)
target_feature = schema.node_sets["{target_nodeset}"].features["{target_column}"]
if target_feature.semantic != dgf.data.FeatureSemantic.CATEGORICAL:
  target_feature.semantic = dgf.data.FeatureSemantic.CATEGORICAL
  target_feature.num_categorical_values = 2
# BigQuery-exported TIMESTAMP features default to is_creation_time=False;
# mark creation time explicitly before time_aware=True training.
schema.node_sets["{target_nodeset}"].features["{timestamp_column}"].is_creation_time = True

# 3. Pre-flight structural validation BEFORE dropping primary keys
# (validate_graph requires a FeatureSemantic.PRIMARY_ID feature on all nodesets; raise_on_warning=True)
dgf.validate.validate_graph(graph, schema)

# 4. Primary key sanitization: drop #id and BigQuery-exported PRIMARY_ID keys from features
schema = dgf.transform.filter_schema(
    schema,
    dgf.data.GraphSchemaFilter(
        feature_fn=lambda name, feat: name != "#id"
        and feat.semantic != dgf.data.FeatureSemantic.PRIMARY_ID
    ),
)
graph = dgf.transform.filter_graph(graph, schema)

# 5. Disjoint chronological splits shared by 0-hop baseline and k-hop GNN
timestamps = graph.node_sets["{target_nodeset}"].features["{timestamp_column}"]
sorted_idxs = timestamps.argsort()
n_total = len(sorted_idxs)
train_seeds = sorted_idxs[: int(0.8 * n_total)]
valid_seeds = sorted_idxs[int(0.8 * n_total) : int(0.9 * n_total)]
test_seeds = sorted_idxs[int(0.9 * n_total) :]

# 6. Mandatory 0-hop tabular baseline (no message passing)
baseline_model = dgf.learning.train_node_model(
    graph=graph, schema=schema, target_nodeset="{target_nodeset}",
    target_column="{target_column}", num_layers=0, num_sampling_hops=0,
    time_aware=True, train_seed_nodes=train_seeds, valid_seed_nodes=valid_seeds,
    num_train_steps=1000,
)
# Evaluate strictly on held-out seeds (or read baseline_model.data().final_evaluation when auto-split)
baseline_metrics = baseline_model.evaluate(graph, seed_node_idxs=test_seeds)
display(baseline_metrics)

# 7. k-hop Relational GNN model (heterogeneous message passing / mtalbis)
gnn_model = dgf.learning.train_node_model(
    graph=graph, schema=schema, target_nodeset="{target_nodeset}",
    target_column="{target_column}", architecture="heterogeneous_message_passing",
    message_aggregation="sum", num_layers=2, num_sampling_hops=2, sampling_width=15,
    node_embedding_dim=64, learning_rate=1e-3, time_aware=True,
    train_seed_nodes=train_seeds, valid_seed_nodes=valid_seeds, num_train_steps=5000,
)
gnn_metrics = gnn_model.evaluate(graph, seed_node_idxs=test_seeds)
display(gnn_metrics)

# 8. Model analysis (Maslov-Sneppen rewiring delta-loss & gradient saliency)
analysis_report = gnn_model.analyze(graph)
display(analysis_report)

# 9. Save model checkpoint to Cloud Storage
gnn_model.save("gs://{bucket_name}/models/{run_id}")
```

### Tier 2: Distributed Beam on Dataflow (dgf.beam)

Pattern for large-scale enterprise graphs (10M to 100B edges) when graph scale
exceeds single-VM memory budgets without high-RAM hardware, or when distributed
data extraction and multi-worker neighborhood sampling are required:

```python
import apache_beam as beam
from apache_beam.options.pipeline_options import PipelineOptions
import dgf

dgf.beam.program_started("DataflowRunner")
pipeline_options = PipelineOptions([
    "--runner=DataflowRunner", "--project={project_id}", "--region=us-central1",
    "--temp_location=gs://{bucket_name}/temp", "--setup_file=./setup.py",
])

# Stage A: Export BigQuery Property Graph to GF format & compute distributed feature stats
with beam.Pipeline(options=pipeline_options) as root:
  dist_graph = dgf.beam.io.read_bigquery_graph(
      project_id="{project_id}", dataset_id="{dataset_id}",
      graph_id="{graph_id}", p=root,
  )
  # Infer feature semantics (or assign explicit semantics) before writing graph & stats;
  # otherwise non-key/non-timestamp features remain UNKNOWN and auto_normalize fails.
  dgf.analyse.infer_schema_semantic(dist_graph.schema)
  dgf.beam.io.write_graph(dist_graph, "gs://{bucket_name}/gf_graph")
  stats_pcoll = dgf.beam.analyse.feature_statistics(dist_graph)
  dgf.beam.io.write_feature_statistics(stats_pcoll, "gs://{bucket_name}/gf_graph/stats.json")

# Stage B: Semi-distributed multi-hop neighborhood sampling & TF-GNN serialization
with beam.Pipeline(options=pipeline_options) as root:
  seed_graph = dgf.beam.io.read_graph(
      root, "gs://{bucket_name}/gf_graph",
      schema_filter=dgf.data.GraphSchemaFilter(
          nodeset_fn=lambda key, _: key == "{target_nodeset}",
          edgeset_fn=lambda key, _: False,
          feature_fn=lambda _, feat: feat.semantic == dgf.data.FeatureSemantic.PRIMARY_ID,
      ),
  )
  seeds = dgf.beam.sampling.extract_nodes_ids(seed_graph, "{target_nodeset}")
  seeds = seeds | "ReshuffleSeeds" >> beam.Reshuffle()
  sampling_config = dgf.sampling.SimpleSamplingConfig(
      seed_nodeset="{target_nodeset}", num_hops=2, hop_width=15,
  )
  # Note: BigQuery-exported schemas keep original SQL primary key column names (with
  # FeatureSemantic.PRIMARY_ID) instead of "#id". Alias/rename each nodeset's primary
  # key feature to "#id" in the GF graph and schema before calling semi_distributed_sampler_v2.
  samples, sample_schema = dgf.beam.sampling.semi_distributed_sampler_v2(
      "gs://{bucket_name}/gf_graph", sampling_config, seeds=seeds, beam_feature_collection=True,
  )
  dgf.beam.io.write_tfgnn_graphs(
      samples, "gs://{bucket_name}/sampled_subgraphs/data@*.tfrecord.gz", schema=sample_schema,
  )

# Build a GraphNormalizer from exported statistics for downstream training
# Note: auto_normalize initializes normalizers=[] on edge_sets, stripping edge features.
# Domain-critical edge attributes must be projected onto node tables during feature prep.
raw_schema = dgf.io.read_schema("gs://{bucket_name}/gf_graph/schema.json")
feature_stats = dgf.io.read_feature_statistics("gs://{bucket_name}/gf_graph/stats.json")
normalizer = dgf.transform.auto_normalize(raw_schema, feature_stats)
```

### Tier 3: Custom Flax Backbone (dgf.jax.layers)

Pattern for specialized research backbones requiring explicit neural layer
composition:

```python
import dgf
import flax.linen as nn

layers = dgf.jax.layers

class CustomHeteroGNN(nn.Module):
  node_embedding_dim: int = 64
  num_layers: int = 2

  @nn.compact
  def __call__(self, graph, schema, is_training: bool = True):
    embedder_config = layers.EmbedGraphConfig()
    embedder = embedder_config.make(schema)
    h = embedder(graph, training=is_training)
    embedded_schema = embedder_config.output_schema(schema)
    # Project every nodeset's embedding to node_embedding_dim before message passing
    # so residual=True (default) never hits a JAX shape mismatch across nodesets.
    for nodeset_name, nodeset_value in h.node_sets.items():
      nodeset_value.features["embedding"] = nn.Dense(
          self.node_embedding_dim, name=f"proj_{nodeset_name}"
      )(nodeset_value.features["embedding"])
    for _ in range(self.num_layers):
      layer = layers.HeterogeneousGraphConvolutionConfig(
          dims=self.node_embedding_dim,
          message_aggregation=layers.MessageAggregation.MEAN,
      ).make(embedded_schema)
      h = layer(h, training=is_training)
    return h
```

--------------------------------------------------------------------------------

<a id="colab-enterprise-packaging--google-cloud-console-import"></a>

## Colab Enterprise Packaging & Google Cloud Console Import

Deliver the synthesized pipeline in an interactive, user-facing format:

1.  **Local Assembly & Verification**:

    -   Write deliverables (`pipeline.py`, `feature_engineering.sql`) to the
        user's local working directory.
    -   Run `scripts/build_colab_notebook.py` to assemble a valid v4 notebook
        (`.ipynb`), verifying Python syntax via `ast.parse` (use `--dry-run` to
        validate without writing, `--force` to overwrite an existing output
        file, and `--format=json` for structured stdout output):

        ```bash
        python3 scripts/build_colab_notebook.py \
          --notebook-name="Fraud_Detection_GNN_Pipeline" \
          --python-file="pipeline.py" \
          --sql-file="feature_engineering.sql" \
          --output-ipynb="fraud_detection_gnn.ipynb" \
          --enforce-dgf \
          --format=json
        ```

2.  **Cloud Storage Staging (Human-Gated)**:

    -   Ask for user approval before uploading to Google Cloud Storage.
    -   With approval, copy the notebook applying attribution tagging per
        [Usage Attribution](attribution.md):

        ```bash
        gcloud storage cp fraud_detection_gnn.ipynb gs://{bucket_name}/notebooks/
        ```

3.  **Vertex AI Colab Enterprise Console Link & Cloud Storage Import**:

    -   Provide the Vertex AI Colab Enterprise notebooks console link along
        with the staged `gs://` URI so the user can import it via **Import >
        Cloud Storage** (the `/vertex-ai/colab/import/` route does not accept
        `gs://` URIs):

        ```text
        Console URL: https://console.cloud.google.com/vertex-ai/colab/notebooks?project={project_id}
        Import > Cloud Storage URI: gs://{bucket_name}/notebooks/fraud_detection_gnn.ipynb
        ```

4.  **High-Memory Runtime Template Attachment (For Billion-Edge In-Memory
    Workloads)**:

    -   When running large Tier 1 graphs (e.g., 1B+ edges) in memory, guide the
        user to attach a custom high-memory Vertex AI Colab Enterprise Runtime
        Template:
        -   Navigate to **Vertex AI > Colab Enterprise > Runtime Templates**.
        -   Select high-memory machine types such as `n2-highmem-128` (864 GB
            RAM), `m3-ultramem-64` (1,952 GB (~1.95 TB) RAM), or
            `m3-ultramem-128` (3,904 GB RAM).
        -   Attach the custom template to the notebook session to ensure ample
            headroom for in-memory CSR/CSC adjacency and feature buffers.
