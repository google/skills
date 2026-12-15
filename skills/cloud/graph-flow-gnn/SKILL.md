---
name: graph-flow-gnn
metadata:
  publisher: google
  version: "1.0.0"
  category: AiAndMachineLearning
description: >-
  Builds, trains, evaluates, and saves Graph Neural Networks (GNNs) with Graph
  Flow (Distributed Graph Flow, the open-source dgf Python library), the JAX
  successor of TensorFlow GNN. Use when writing dgf code for node prediction
  (node classification or regression) or link prediction (recommendation,
  two-tower retrieval), loading a BigQuery or Spanner property graph into dgf,
  building or validating a dgf graph and schema from tables or CSV files,
  fixing feature semantics, train/validation splits, or label leakage, modeling
  temporal or dynamic graphs (snapshots, event logs, timeseries), analyzing
  feature importance, or assembling custom GNNs from dgf JAX/Flax layers. Don't
  use for Graph ML solution design on Google Cloud such as use-case fit, data
  discovery, ontology mapping, or readiness audits (use
  google-cloud-solution-graph-ml), graph queries or graph DDL without ML
  (SQL/GQL), or non-graph tabular ML.
---

# Graph Neural Networks with Graph Flow (dgf)

Graph Flow (`import dgf`, also called Distributed Graph Flow or DGF) is an
open-source JAX library to train Graph Neural Networks on relational and
temporal data. Start with the **simple API** (`dgf.learning.train_node_model`,
`dgf.learning.train_link_model`): it handles neighbor sampling, batch padding,
feature normalization, training, early stopping, and HTML diagnostics. When the
data lives in several tables linked by keys (often with timestamps), model it as
one graph (tables become nodesets, foreign keys become edgesets) rather than
flattening it into a single feature table.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you MUST
read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Setup

Never install packages or change the host without explicit user approval,
because unrequested changes can break an existing Python environment. Give the
user copy-ready commands instead:

```bash
pip install -U "dgf>=0.2.0,<0.3.0"
```

`dgf` needs Python 3.11 or later and runs on CPU out of the box. To train on a
GPU, install a CUDA-enabled JAX build (see the
[JAX installation guide](https://docs.jax.dev/en/latest/installation.html)). On
CPU, pass a small `num_train_steps` (100 to 500) for smoke tests and tell the
user the model is under-trained.

## Google Cloud data

`dgf` runs locally and needs no Google Cloud resource. Before reading a
BigQuery or Spanner property graph, or reading or writing graphs on Cloud
Storage (`gs://` paths work in `dgf.io.read_graph` and `dgf.io.write_graph`),
follow the prerequisites in the
[Google Cloud graph guide](references/cloud_graphs.md): project, billing,
authentication, APIs, Identity and Access Management (IAM) roles, and cleanup.
For use-case fit, data discovery, readiness audits, and Dataflow pipelines, use
the `google-cloud-solution-graph-ml` skill.

## Choosing the entry point

Scenario                                                | Entry point
------------------------------------------------------- | -----------
Predict a node class or a continuous node target        | `dgf.learning.train_node_model` ([Node prediction](#node-prediction))
Predict edges, recommendations, or two-tower embeddings | `dgf.learning.train_link_model` ([Link prediction](#link-prediction))
Snapshots, event logs, timestamps, or timeseries        | One temporal graph and `time_aware=True` ([Temporal graphs](#temporal-graphs))
Data in a BigQuery or Spanner property graph            | `dgf.io.read_bigquery_graph`, `dgf.io.read_spanner_graph` ([BigQuery and Spanner graph guide](references/cloud_graphs.md))
Graph too large for one machine                         | Pre-sampled subgraph files ([Large graphs](#large-graphs))
Custom architecture, loss, or training loop             | `dgf.sampling`, `dgf.transform`, `dgf.jax.layers` ([advanced API tutorial](https://google.github.io/distributed_graph_flow/tutorial/getting_started_advanced_api/))
Complete runnable script from CSV files                 | [script template](references/script_template.md)

## Data model: `GraphSchema` and `InMemoryGraph`

`dgf` is **schema-driven**: every function taking `(graph, schema)` only reads
the nodesets, edgesets, and features declared in `schema`. Deleting a feature
from `copy.deepcopy(schema)` excludes it from training and validation without
touching the NumPy arrays in `graph`.

### Loading a graph

-   **Graph directory on disk** (`schema.json`, `metadata.json`, `nodesets/`,
    `edgesets/`): load with `graph, schema = dgf.io.read_graph(path)` and save
    with `dgf.io.write_graph(graph, schema, path)`. `read_graph` does not
    validate. To load only part of a large graph, pass
    `schema_filter=dgf.data.GraphSchemaFilter(...)` or `override_schema=...`,
    which filter before anything is read into memory;
    `dgf.transform.filter_graph` only trims a graph that is already loaded.
-   **Graph snapshots dataset on disk:**
    `dgf.io.read_graph_snapshots_as_temporal_graph(path)` after
    `dgf.validate.validate_snapshots(path)`.
-   **BigQuery or Spanner property graph:** `dgf.io.read_bigquery_graph` and
    `dgf.io.read_spanner_graph` return a raw graph: semantics are `UNKNOWN`,
    creation times are not marked, and `NULL` values become defaults. Follow
    the [BigQuery and Spanner graph guide](references/cloud_graphs.md) before
    validating or training.
-   **One table:** `dgf.transform.table2graph(table)` turns a DataFrame or a
    dict of arrays into a single-nodeset graph without edges.
-   **Example datasets:** `dgf.io.fetch_ogb_graph("arxiv")` downloads a public
    benchmark graph for experiments.

### Building a graph in Python

Keep raw entity IDs in each nodeset's `PRIMARY_ID` feature (for example `#id`),
and store **0-based row positions** (`0..num_nodes-1`) of the source and target
nodes in `InMemoryEdgeSet.adjacency` (shape `(2, num_edges)`, `int64`), never
raw IDs. `BYTES` features are `np.bytes_` arrays (encode strings; do not use
Unicode or `object` arrays):

```python
import dgf
import numpy as np

F, S = dgf.data.FeatureFormat, dgf.data.FeatureSemantic

schema = dgf.data.GraphSchema(
    node_sets={
        "paper": dgf.data.NodeSchema(features={
            "#id": dgf.data.FeatureSchema(F.BYTES, S.PRIMARY_ID),
            "pages": dgf.data.FeatureSchema(F.FLOAT_32, S.NUMERICAL),
            "venue": dgf.data.FeatureSchema(F.BYTES, S.CATEGORICAL),
            "topic": dgf.data.FeatureSchema(F.INTEGER_64, S.CATEGORICAL),
        }),
    },
    edge_sets={"cites": dgf.data.EdgeSchema(source="paper", target="paper")},
)
graph = dgf.data.InMemoryGraph(
    node_sets={
        "paper": dgf.data.InMemoryNodeSet(
            num_nodes=num_papers,
            features={
                "#id": np.array([p.encode() for p in paper_ids]),
                "pages": np.asarray(pages, dtype=np.float32),
                "venue": np.array([v.encode() for v in venues]),
                "topic": np.asarray(topics, dtype=np.int64),
            },
        ),
    },
    edge_sets={
        "cites": dgf.data.InMemoryEdgeSet(
            adjacency=np.asarray([src_idxs, dst_idxs], np.int64).reshape(2, -1),
            features={},
        ),
    },
)
dgf.analyse.print_schema(schema)
dgf.validate.validate_graph(graph, schema)
```

Run `dgf.analyse.print_schema(schema)` and
`dgf.validate.validate_graph(graph, schema)` on the graph *as provided*, before
changing anything. `validate_graph` raises on errors and on warnings by default.
In a repair script, catch or log the expected failure on the broken input
instead of aborting before the fix, then validate again after every fix without
passing `raise_on_warning=False`, because silenced warnings hide the defects the
repair is meant to remove.

### Feature semantics and graph hygiene

Keep raw columns as separate named features (do not one-hot, standardize, or
concatenate them into one matrix yourself): the semantic of each feature tells
`dgf` how to normalize and embed it.

Column role                         | Format and semantic                      | Rules
----------------------------------- | ---------------------------------------- | -----
Entity key (`#id`)                  | `BYTES`, `PRIMARY_ID`                    | Raw IDs of the rows (integers are also accepted); `write_graph` stores edges by these IDs.
Categories and class labels         | `BYTES` or integer, `CATEGORICAL`        | An integer class label declared `NUMERICAL` silently trains a regression model.
Continuous values, regression label | `FLOAT_32` or integer, `NUMERICAL`       | No `NaN`: normalizers raise `ValueError`. Impute missing values on all nodes first.
Precomputed dense vectors           | `FLOAT_32`, `EMBEDDING`, `shape=(D,)`    | Array of shape `(N, D)`, consumed as is.
Timestamps                          | `INTEGER_64`, `TIMESTAMP`                | Unix seconds everywhere. Convert ISO strings and milliseconds explicitly.
Splits, identifiers, leaking fields | Delete from a copy of `schema`           | `del schema.node_sets[ns].features[col]` after reading the values you need.

-   **`UNKNOWN` semantics fail validation.** `dgf.analyse.infer_schema_semantic`
    fills them in (bytes and booleans become `CATEGORICAL`; numbers become
    `NUMERICAL`, except integers whose name starts with `is_`), so override
    integer class labels and integer codes to `CATEGORICAL` afterwards.
-   **A `#` prefix does not hide a feature from the model.** Only
    `infer_schema_semantic` skips `#`-prefixed names. A `#split` column with a
    `CATEGORICAL` semantic is fed to the GNN and leaks the split, so read the
    split values and then delete the feature from the schema.
-   **Message passing is bidirectional by default.** Neighbor sampling follows
    edges in both directions (`SimpleSamplingConfig(reverse=True)`), so do not
    add manual reverse edgesets.

## Node prediction

```python
model = dgf.learning.train_node_model(
    graph=graph,
    schema=schema,
    target_nodeset="paper",  # Optional when the graph has one nodeset.
    target_column="topic",
    work_dir="/tmp/dgf_work",  # Optional: resumable training checkpoints.
)
model.describe()  # Inspect after training (see Reports below).
probs = model.predict(graph, seed_node_idxs=idxs)
```

-   **Task selection:** A `CATEGORICAL` `target_column` trains a classifier, a
    `NUMERICAL` one trains a regressor, and anything else raises `ValueError`.
-   **Splits:** By default omit `train_seed_nodes` and `valid_seed_nodes`:
    `validation_ratio=0.1` of the target nodes is held out (randomly, or
    chronologically when `time_aware=True`). When the data has a predefined
    split, a held-out test set, or unlabeled rows, pass **both**
    `train_seed_nodes` and `valid_seed_nodes`: `dgf` does not carve a validation
    set out of an explicit `train_seed_nodes`.
-   **Unlabeled rows:** Keep rows without a label in the graph so they take part
    in message passing, and restrict the seed indices to labeled rows.
-   **Class names:** For a `BYTES` target, `classes = model.label_classes()`
    lists the class strings; slice `probs[:, :len(classes)]` before `argmax`,
    because the output can end with an extra out-of-vocabulary column. For an
    integer target, column `c` is the probability of label `c` and
    `label_classes()` raises `ValueError`.

Key arguments (the defaults are tuned: change them only when the user asks for
quality work):

Argument                              | Notes
------------------------------------- | -----
`architecture`                        | One of `"mtalbis"`, `"hmpnn"`, `"hgat"`, `"graphsage"`, `"gcn"`, `"gat"`, or `"gatv2"`.
`num_sampling_hops`, `sampling_width` | Neighborhood sampled around each seed.
`num_layers`, `node_embedding_dim`    | Model size.
`num_train_steps`                     | Training length; pass a small value for smoke tests on CPU.
`early_stopping`                      | An `int` sets the patience; `False` disables it.
`time_aware`                          | `True` is required for temporal graphs.
`fast_compile`                        | `True` shortens compilation for quick iterations and tests.
`work_dir`                            | Set it to checkpoint and resume training.

With early stopping, runs often end before `num_train_steps`: report metrics
from `model.evaluate(...)`, not from the last progress line.

## Link prediction

Predicts the probability of edges in `target_edgeset`, using existing edges as
positives and sampled non-edges as negatives (`num_negative_nodes=8`,
`negative_edges="random"` or `"random-walk"`). There is no target column: delete
node labels and split columns from the schema.

```python
model = dgf.learning.train_link_model(
    graph=graph, schema=schema, target_edgeset="purchased"
)
model.describe()
# One call scores every pair: shape [len(user_idxs), len(item_idxs)].
probs = model.predict(
    graph, source_node_idxs=user_idxs, target_node_idxs=item_idxs,
    all_combinations=True,
)
# Two-tower embeddings for retrieval:
src_emb = model.predict_embedding(graph, node_idxs=user_idxs, encoder="source")
dst_emb = model.predict_embedding(graph, node_idxs=item_idxs, encoder="target")
```

-   **Score in batch:** `model.predict` builds a sampler on every call, so score
    all sources against all candidates in one call with `all_combinations=True`,
    or compute `predict_embedding` once per side. Do not call `predict` in a
    per-user loop. With `all_combinations=False` (default), `predict` scores
    aligned source and target pairs, or one source against several targets.
-   **Splits:** By default all edges of `target_edgeset` are split randomly
    (`validation_ratio=0.1`). For a predefined or chronological split, pass both
    `train_seed_edges` and `valid_seed_edges` as Python `list`s of edge indices
    (not NumPy arrays — convert with `.tolist()`, because `dgf` 0.2.0 checks
    truthiness on `valid_seed_edges` and raises `ValueError` on multi-element
    arrays), or a separate `valid_graph`.
-   **Target edges in message passing:**
    `message_passing_on_target_edgeset=True` (default) still masks the seed
    edge. Set it to `False` when `target_edgeset` is only a supervision table.
-   **Temporal link prediction:** `time_aware=True` requires an
    `is_creation_time=True` feature on `target_edgeset`; pass
    `edge_timestamps=...` to `predict`.
-   **In memory only:** `train_link_model` takes an `InMemoryGraph`. When the
    graph does not fit in memory, load a filtered graph with
    `read_graph(schema_filter=...)`; otherwise tell the user that link
    prediction on pre-sampled files is not supported.

## Reports, evaluation, and leakage analysis

Use the built-in diagnostics rather than custom metric, plotting, or ablation
code. In a notebook, `model.describe()`, `model.evaluate(...)`, and
`model.analyze(...)` render as HTML. In a script, write them to files:

```python
with open(f"{out_dir}/model_report.html", "w") as f:
  f.write(model.describe().html())  # Curves, configuration, warnings.

ev = model.evaluate(graph, num_eval_steps=None, seed_node_idxs=test_idxs)
# Link models take seed_edge_idxs=test_edge_idxs instead.

analysis = model.analyze(graph, max_duration=60.0)  # Node models only.
with open(f"{out_dir}/analysis.html", "w") as f:
  f.write(analysis.html())
```

-   **Pass `num_eval_steps=None` on an explicit split:** the default (`10_000`
    seed nodes, edges, or samples) silently subsamples larger splits, and in
    `dgf` 0.2.0 `NodePredictionModel.evaluate` compares `num_eval_steps` against
    total `num_nodes` rather than `len(seed_node_idxs)`, raising `ValueError` on
    graphs with over 10,000 target nodes and a smaller split.
-   **`Evaluation` fields** (only the metrics of the model's task are set):
    `ev.accuracy` and `ev.auc` for classification, `ev.rmse` for regression,
    `ev.mrr`, `ev.auc`, and `ev.hit_at` (a `dict`) for link prediction, plus
    `ev.num_examples`. Cast values with `float(...)` before writing JSON and
    name the split evaluated.
-   **Importance and label leakage:** `model.analyze` perturbs each feature,
    edgeset, and nodeset and ranks the quality drop: `analysis.features`,
    `analysis.edgesets`, and `analysis.nodesets` hold items with `name`,
    `delta_loss`, and `delta_metric`, and `analysis.to_dataframe()` returns the
    same table. When validation quality is suspiciously high and one feature
    dominates (for example an action recorded *after* the outcome), delete it
    from `copy.deepcopy(schema)` and retrain. In the final answer, name each
    leaking feature, cite its importance, and explain *why* it leaks (it is not
    available at prediction time).

## Temporal graphs

Represent dynamic data as **one graph** covering all history (never one graph
per time step) and train with `time_aware=True`. Do not switch to
`time_aware=False` because the metrics look better: it leaks future information.

-   **Creation times:** Add a scalar `TIMESTAMP` feature (`INTEGER_64`, Unix
    seconds) with `is_creation_time=True` to every nodeset and edgeset whose
    entities appear over time. The target nodeset (or target edgeset) must have
    one: each seed's creation time is its prediction cutoff, and the automatic
    train and validation split becomes chronological.
-   **Timed predictions on persistent entities:** To predict the outcome of an
    event at a given time (a health check on a device, a review of an account),
    make each event a node of its own target nodeset with the event time as
    creation time and an edge to the entity. Labeling the entity directly makes
    the cutoff its registration time and hides all later activity.
-   **Timeseries:** Store repeated measurements of an entity as variable-length
    sequences (`shape=(None,)`, `is_timeseries=True`, a shared `group`, and a
    value semantic such as `NUMERICAL`; never `FeatureSemantic.TIMESERIES`).
    To hide observations made after the prediction cutoff, give each group one
    `TIMESTAMP` sequence with `is_creation_time=True`, sorted ascending.
-   **Deletions:** Keep removed entities and closed links in the graph with a
    0-or-1-element `deletion_time` timeseries (`TIMESTAMP`, `shape=(None,)`,
    `is_timeseries=True`, `is_creation_time=True`, `group="deletion_time"`:
    empty `int64` array if active, `[t_del]` if deleted) so future deletions are
    causally masked, rather than dropping historical entities or using sentinel
    values.
-   **Helpers:** `dgf.io.read_graph_snapshots_as_temporal_graph` and
    `dgf.transform.combine_graph_snapshots` for snapshots, and
    `dgf.transform.propagate_timestamp_to_edges` when only nodes are timed.

Follow the
[timeseries node prediction tutorial](https://google.github.io/distributed_graph_flow/tutorial/timeseries_node_prediction/)
for a complete example.

## Large graphs

Training in memory handles graphs up to about one billion edges on a large
machine. Beyond that, train on **pre-sampled subgraph files**:

-   Pass the file patterns directly: `graph="{train_dir}/samples-*"`,
    `valid_graph="{valid_dir}/samples-*"`, and
    `graph_format="PATH_TF_SAMPLE_TF_RECORD"`, with a schema read by
    `dgf.io.read_schema`. Explicit seed indices are not supported for sample
    files, so always pass `valid_graph`.
-   Delete split columns from the schema before training: they are still model
    inputs.
-   Evaluate on sample files by passing
    `dgf.io.read_tfgnn_graphs(pattern, schema)` to
    `model.evaluate_generator(..., num_eval_steps=None)`. `predict` and
    `evaluate` on a full graph need the `sampling_plan` used to create the
    samples, passed to `train_node_model`.
-   Producing the sample files at scale runs on Google Cloud: see the
    [offline distributed sampler tutorial](https://google.github.io/distributed_graph_flow/tutorial/gcp_offline_distributed_sampler/)
    and the `google-cloud-solution-graph-ml` skill.

## Saving and exporting

-   Save with `model.save(model_dir)` (a directory separate from `work_dir`) and
    reload with `dgf.learning.load_model(model_dir)`.
-   `model.to_tensorflow_function(input_format=...)` returns a TensorFlow
    module that runs the model on pre-sampled subgraphs (TensorFlow must be
    installed). `input_format` is `"TF_GRAPH"`, `"TF_GRAPH_DICT"`,
    or `"SERIALIZED_TFGNN_GRAPHS"`; link models must pass `encoder` (`"source"`,
    `"target"`, or `"both"`) and do not support `"SERIALIZED_TFGNN_GRAPHS"`.

## References

-   Tutorials:
    [getting started](https://google.github.io/distributed_graph_flow/tutorial/getting_started_simple_api/),
    [node prediction](https://google.github.io/distributed_graph_flow/tutorial/node_prediction/),
    [link prediction](https://google.github.io/distributed_graph_flow/tutorial/link_prediction/),
    [timeseries](https://google.github.io/distributed_graph_flow/tutorial/timeseries_node_prediction/),
    and
    [building a graph in memory](https://google.github.io/distributed_graph_flow/tutorial/in_memory_graph/).
-   [API reference](https://google.github.io/distributed_graph_flow/api/),
    [graph file format](https://google.github.io/distributed_graph_flow/file_formats/),
    and
    [questions and answers](https://google.github.io/distributed_graph_flow/qna/).
-   Source and examples:
    [Graph Flow on GitHub](https://github.com/google/distributed_graph_flow).
