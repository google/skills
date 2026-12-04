# Step 5: GNN Architecture, Task Formulation, and Leakage-Safe Splits

## Table of Contents

-   [Part 1: Training Labels, Task Formulation & Leakage-Safe Splits](#part-1-training-labels-task-formulation--leakage-safe-splits)
    (lines 30–155)
    -   [Task Formulation: Node vs. Link Prediction](#task-formulation-node-vs-link-prediction)
        (lines 32–91)
    -   [Evaluation Metrics & Loss Selection](#evaluation-metrics--loss-selection)
        (lines 95–107)
    -   [Label Health & Horizon Maturity Audit](#label-health--horizon-maturity-audit)
        (lines 111–134)
    -   [Split Strategy: Temporal vs. Inductive Entity](#split-strategy-temporal-vs-inductive-entity)
        (lines 136–155)
-   [Part 2: Scale Tier Routing & GNN Backbone Selection](#part-2-scale-tier-routing--gnn-backbone-selection)
    (lines 161–291)
    -   [Scale Tier Routing & Evaluation Matrix](#scale-tier-routing--evaluation-matrix)
        (lines 165–219)
    -   [Ground-Truth DGF Architecture Rubric](#ground-truth-dgf-architecture-rubric)
        (lines 221–266)
    -   [Day-1 Conservative Hyperparameters & HPT Search Space](#day-1-conservative-hyperparameters--hpt-search-space)
        (lines 270–291)
-   [Part 3: Upstream Loop-Back Triggers](#part-3-upstream-loop-back-triggers)
    (lines 295–327)

--------------------------------------------------------------------------------

<a id="part-1-training-labels-task-formulation--leakage-safe-splits"></a>

## Part 1: Training Labels, Task Formulation & Leakage-Safe Splits

### Task Formulation: Node vs. Link Prediction

Map the business objectives identified in
[01_business_and_domain_alignment.md](01_business_and_domain_alignment.md) into
authentic Distributed Graph Flow (`dgf`) task semantics:

1.  **Node Prediction (`dgf.learning.train_node_model`)**:

    -   `target_nodeset`: Name of the nodeset containing entities to score
        (e.g., `'Account'`, `'Transaction'`, `'Merchant'`).
    -   `target_column`: Feature column holding the supervision signal.
    -   **Semantic Typing and Verification**:
        -   `dgf.data.FeatureSemantic.CATEGORICAL`: Binary or multiclass targets
            (e.g., `is_fraud`, `churn_bucket`). Must use integer (`INT64` /
            `INTEGER_32` / `INTEGER_64`) or `BYTES` (string) format with
            non-null `num_categorical_values` — `BOOL` columns raise a
            `ValueError` in `infer_task_type`, so cast SQL `BOOL` labels via
            `CAST(is_fraud AS INT64)` during feature preparation.
        -   `dgf.data.FeatureSemantic.NUMERICAL`: Continuous regression targets
            (e.g., `future_spend_90d`, `credit_risk_score`). Stored as float32
            format.
    -   **Node ID Leak Guardrail**: Entity primary keys (annotated as `#id` in
        DGF schema) must be excluded from input node and edge features across
        all sets before model training using `dgf.transform.filter_schema`, to
        prevent the GNN from memorizing training IDs instead of generalizing:

        ```python
        schema = dgf.transform.filter_schema(
            schema,
            dgf.data.GraphSchemaFilter(feature_fn=lambda name, _: name != "#id"),
        )
        ```

2.  **Link Prediction (`dgf.learning.train_link_model`)**:

    -   `target_edgeset`: Name of the edgeset representing relation existence
        (e.g., `'transacted_with'`, `'recommends'`).
    -   `negative_edges`:
        -   `"random"`: Uniform random negative edge sampling across unconnected
            node pairs.
        -   `"random-walk"`: Hard negatives sampled via local graph random walks
            (`random_walk_num_walks_per_negative=5`), forcing the model to
            separate structurally close impostors from true edges.
    -   **Supervision Masking Guardrail**: When predicting links on relations
        traversed during message passing, set
        `message_passing_on_target_edgeset=False`. This prevents the GNN from
        trivially observing the ground-truth target edge during neighborhood
        aggregation:

        ```python
        # Example link prediction call with supervision masking
        model = dgf.learning.train_link_model(
            graph=graph,
            schema=schema,
            target_edgeset="transacted_with",
            negative_edges="random-walk",
            message_passing_on_target_edgeset=False,
            num_layers=2,
        )
        ```

<a id="evaluation-metrics--loss-selection"></a>

### Evaluation Metrics & Loss Selection

DGF automatically binds appropriate loss formulations based on `task_type`:

-   **Node Classification**: Cross-entropy loss over softmax logits. For extreme
    class imbalance, report both macro-averaged and positive-class specific
    PR-AUC.
-   **Node Regression**: Mean squared error (MSE) or mean absolute error (MAE).
    Ensure targets are standard-scaled or log-transformed prior to training to
    stabilize Optax gradient updates.
-   **Link Prediction**: Binary cross-entropy ranking loss over positive and
    sampled negative edge dot-products. Evaluate using Hits@K (`Hits@10`,
    `Hits@50`) and Mean Reciprocal Rank (MRR).

<a id="label-health--horizon-maturity-audit"></a>

### Label Health & Horizon Maturity Audit

Before configuring training splits, execute strict label hygiene checks:

-   **Class Imbalance Protocol**: If the positive class rate is `< 1.0%` (common
    in financial fraud, AML, and security anomalies), standard accuracy and
    `ROC-AUC` are uninformative and misleading. Model selection and early
    stopping MUST prioritize **`PR-AUC` (Area Under Precision-Recall Curve)**
    and **`Recall@Top-K`**.
-   **Label Maturity Buffer (Chargeback / Churn Window)**: In fraud detection
    and subscription churn, negative labels (`0`) require a maturation horizon
    (typically 30–90 days). A transaction executed yesterday is currently
    unflagged not because it is legitimate, but because the victim or issuer has
    not yet submitted a chargeback.

    -   **Remediation**: Apply a cutoff window that drops recent unconfirmed
        events from training evaluation:

    ```sql
    WHERE event_timestamp <= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 60 DAY)
    ```
-   **Label Missingness & Null Audit**: Check that target labels do not contain
    silent sentinel nulls (e.g., `-1`, `999`, or empty strings) encoded as valid
    classes.

### Split Strategy: Temporal vs. Inductive Entity

Choose the split strategy based on graph dynamics:

-   **Temporal Split (Mandatory Default for Dynamic/Event Graphs)**:
    -   Whenever timestamps exist on nodes or edges, set
        `schema.node_sets["{target_nodeset}"].features["{timestamp_column}"].is_creation_time = True`
        (BigQuery-exported `TIMESTAMP` features default to
        `is_creation_time=False`), then enable `time_aware=True` in
        `train_node_model` or define explicit chronological partitions:
    -   **Train**: Historical observation window `[T_0, T_train)`.
    -   **Validation**: Intermediate tuning window `[T_train, T_val)`.
    -   **Test**: Most recent holdout window `[T_val, T_now)`.
    -   Enforces causal message passing: nodes at timestamp $t$ only aggregate
        information from neighbors with timestamps $\le t$.
-   **Inductive Entity Split (Static Heterogeneous Graphs)**:
    -   When timestamps are absent, partition disjoint sets of seed node IDs
        (`train_seed_nodes`, `valid_seed_nodes`) using entity-level hashing.
        Never perform random uniform row splitting across transactions sharing
        the same cardholder, which causes structural data leakage across splits.

--------------------------------------------------------------------------------

<a id="part-2-scale-tier-routing--gnn-backbone-selection"></a>

## Part 2: Scale Tier Routing & GNN Backbone Selection

<a id="scale-tier-routing--evaluation-matrix"></a>

### Scale Tier Routing & Evaluation Matrix

Scale tier selection is **hardware-aware and user-configurable** via
`assets/pipeline_handoff_spec.yaml`. The agent resolves execution tiers using a
strict 3-level routing precedence:

1.  **Level 1: Explicit User Override (`routing_mode: "USER_OVERRIDE"`)**:
    Explicit user choice of `scale_tier` (`TIER_1`, `TIER_2`, or `TIER_3`) or
    user-configured `compute_thresholds` (`machine_type`, `target_vm_ram_gb`,
    `max_in_memory_edges`, `max_in_memory_features_gb`) always takes precedence
    over default sizing heuristics.
2.  **Level 2: VM Memory-vs-Footprint Check**: The agent compares the estimated
    graph footprint (CSR/CSC adjacency structure + node/edge feature tensors)
    against `target_vm_ram_gb`, verifying that working memory maintains a
    **2.5x–3.0x safety headroom** for intermediate minibatch buffers and Optax
    optimizer states. Provisioning a high-memory VM (e.g., `m3-ultramem-64`
    with 1,952 GB (~1.95 TB) RAM, `m3-ultramem-128` with 3,904 GB RAM,
    `n2-highmem-128` with 864 GB RAM, or large Colab Enterprise runtime
    templates) enables **Tier 1 (`dgf.learning` single-VM in-memory)** on
    graphs with **1B+ edges** and 60+ GB of features without Dataflow overhead.
3.  **Level 3: Conservative Default Heuristic (`routing_mode: "AUTO"`,
    Unspecified VM)**: When no explicit override or custom VM profile is
    provided, the agent defaults conservatively to `< 10,000,000` edges and
    `< 4 GB` features, assuming a standard 16–32 GB notebook runtime. If a graph
    exceeds these default thresholds without a specified VM profile, the agent
    routes to **Tier 2 (`dgf.beam` on Dataflow)** by default, while explicitly
    advising the user that they can override to Tier 1 by attaching a
    high-memory runtime template.

| Scale Tier   | Edge Count & | Target Compute     | DGF Implementation Engine       |
:              : Feature Size : Engine             :                                 :
| :----------- | :----------- | :----------------- | :------------------------------ |
| **Tier 1     | `< 10M`      | Single GPU/CPU     | `dgf.learning.train_node_model` |
: (Single-VM   : edges & `< 4 : instance (Colab    : / `train_link_model` (10-line   :
: In-Memory)** : GB` features : Enterprise /       : API)                            :
:              : (default);   : Vertex AI); up to  :                                 :
:              : configurable : `m3-ultramem-64`   :                                 :
:              : up to `1B+`  : (1,952 GB RAM) or  :                                 :
:              : edges on     : `m3-ultramem-128`  :                                 :
:              : high-RAM VMs : (3,904 GB RAM)     :                                 :
| **Tier 2     | Exceeds      | Google Cloud       | `dgf.beam`                      |
: (Distributed : single-VM    : Dataflow           : (`semi_distributed_sampler_v2`, :
: Beam)**      : RAM budget;  : (`DataflowRunner`) : `auto_normalize`,               :
:              : up to `100B` :                    : `write_tfgnn_graphs`)           :
:              : edges        :                    :                                 :
| **Tier 3     | Any scale    | Distributed        | `dgf.jax.layers` +              |
: (Custom      : requiring    : TPU/GPU cluster    : `dgf.jax.train` custom Flax     :
: Backbone)**  : custom       :                    : modules                         :
:              : neural       :                    :                                 :
:              : layers       :                    :                                 :

*Recommendation*: Validate graph signal and baseline lift on **Tier 1** with
`dgf.learning` before scaling to Dataflow. When working with billion-edge graphs
on high-memory hardware, configure `routing_mode: "USER_OVERRIDE"` to stay
in-memory.

### Ground-Truth DGF Architecture Rubric

In `dgf.learning.train_node_model` and `dgf.learning.train_link_model`, the
engine resolves architectures via `parse_architecture` in `dgf.learning`. Seven
production backbones are supported:

| Architecture Name                         | Aliases                       | Neighbor Aggregation / Update Mechanism | Best Fit & Trade-offs |
| :---------------------------------------- | :---------------------------- | :-------------------------------------- | :-------------------- |
| `"heterogeneous_message_passing"`         | `"hmpnn"`                     | Relational message passing with `message_aggregation="mean"` or `"sum"` | **Day-1 Default**: Fast, memory-efficient, strong inductive baseline. |
| `"mtalbis"`                               | `"mt_albis"`, `"albis"`       | Model Template Albis (replicates `tfgnn.models.mt_albis.MtAlbisGraphUpdate`) | Superior on dense multi-relation networks where volume/degree indicates stress. |
| `"heterogeneous_graph_attention_network"` | `"hgat"`, `"han"`             | Learned multi-head attention weights per relation edge | High-variance degree distributions or noisy multi-relational edges. |
| `"graphsage"`                             | `"sage"`, `"graph_sage"`      | Inductive neighborhood sample-and-aggregate | Homogeneous or single-relation entity networks. |
| `"graph_convolutional_network"`           | `"gcn"`                       | Spectral first-order Chebyshev approximation convolution | Benchmark graphs and transductive homogeneous topologies. |
| `"graph_attention_network"`               | `"gat"`                       | Self-attentional layer over neighbor nodes | Homogeneous graphs with attention-weighted neighbor aggregation. |
| `"graph_attention_network_v2"`            | `"gatv2"`                     | Dynamic attention mechanism fixing static attention in standard GAT | Homogeneous topologies requiring expressive universal attention. |

> [!TIP] **`message_aggregation` Parameter & Volume Counting**: High-level
> `train_node_model` architecture configuration uses `message_aggregation`
> (supported options: `"sum"`, `"mean"`), NOT `message_pooling`. Using
> `message_aggregation="sum"` preserves additive volume signals (e.g., number of
> concurrent flight arrivals in an airport bank, total transaction count on a
> card terminal), whereas `"mean"` averages away structural load and density
> differences. Note that `"symmetric"` is only valid in Tier 3
> `HeterogeneousGraphConvolutionConfig` when explicitly setting
> `message_consumes_target=False` (passing `"symmetric"` to `train_node_model`
> raises `ValueError` because `message_consumes_target` defaults to `True`).

> [!WARNING] **Invalid Architecture & Kwarg Guardrail**: Passing unsupported
> external framework strings (such as `"RGCN"`, `"HGT"`, or
> `"HeteroGraphSAGE"`) raises `ValueError: Unknown architecture` in
> `parse_architecture`. Whenever a user requests an external-framework
> architecture name, explicitly note that `RGCN` and `HGT` are unsupported by
> DGF and map requests to native DGF architectures (e.g., `"graphsage"` or
> `"heterogeneous_message_passing"`). Furthermore,
> `dgf.learning.train_node_model` does NOT accept a top-level `dropout` keyword
> argument. Low-level building blocks (`EmbedAndHomogenizeGraph`,
> `HeterogeneousGraphConvolution`, `MPNN`, `GIN`, `ConditionalGIN`) belong
> strictly to Tier 3 `dgf.jax.layers`.

> [!NOTE] **Bidirectional Sampling and Temporal Causal Filtering**:
> `SimpleSamplingConfig` in DGF defaults to `reverse=True`, and
> `hetero_gnn.default_plan` automatically traverses both forward `(edge, False)`
> and reverse `(edge, True)` paths during multi-hop neighborhood sampling. When
> `time_aware=True`, the internal C++ sampler enforces causal past-to-future
> ordering (`std::upper_bound`), guaranteeing that neighbor events satisfy
> `neighbor_time <= seed_time` and propagating timestamps across bridge nodes.

<a id="day-1-conservative-hyperparameters--hpt-search-space"></a>

### Day-1 Conservative Hyperparameters & HPT Search Space

Lock these conservative initial parameters for Run #1 to verify convergence
without overfitting:

-   `num_layers`: `2` (GNN message passing beyond 2–3 hops often induces
    over-smoothing on bipartite/transaction graphs).
-   `num_sampling_hops`: `2` (must match `num_layers`).
-   `sampling_width`: `15` neighbors per hop (limits fan-out expansion).
-   `node_embedding_dim`: `64` (sufficient representation capacity for tabular
    features).
-   `learning_rate`: `1e-3` (with AdamW / Optax cosine schedule).
-   `batch_size`: `32` (or `64` if GPU memory permits).

#### Tunable Search Bounds (Stored in `assets/pipeline_handoff_spec.yaml`)

-   `learning_rate`: `[1e-4, 5e-3]` (log-uniform scale).
-   `node_embedding_dim`: `[32, 64, 128]`.
-   `sampling_width`: `[10, 15, 25]`.
-   `num_layers`: `[1, 2, 3]`.
-   `message_aggregation`: `["sum", "mean"]` (for `"symmetric"`, use Tier 3
    `HeterogeneousGraphConvolutionConfig` with `message_consumes_target=False`).

--------------------------------------------------------------------------------

## Part 3: Upstream Loop-Back Triggers

If issues emerge during Step 5 task and architecture design, apply immediate
deterministic loop-backs:

```mermaid
flowchart TD
    S5["Step 5: GNN Architecture & Labels"] -->|Immature / Missing Labels| S2["Loop to Step 2: Data Exploration"]
    S5 -->|Target >2 Hops from Signal Entity| S3["Loop to Step 3: Ontology Mapping"]
    S5 -->|Labeled Subset Graph Isolated or Skewed| S4["Loop to Step 4: Graph Readiness Audit"]
```

1.  **Loop-Back to [02_data_exploration.md](02_data_exploration.md)**:

    -   *Trigger*: Label column exhibits `> 90%` missing values, or target
        labels cannot be tied back to verified transaction outcomes.
    -   *Action*: Inspect source staging tables in BigQuery or Spanner; join
        authoritative fraud chargeback logs or dispute registries.

2.  **Loop-Back to [03_ontology_mapping.md](03_ontology_mapping.md)**:

    -   *Trigger*: Key informative features or relational signals reside more
        than 2 hops away from the `target_nodeset`.
    -   *Action*: Introduce shortcut bipartite edges (e.g., direct
        `Account-uses-Device` instead of traversing
        `Account-Transaction-DeviceSession-Device`).

3.  **Loop-Back to [04_graph_readiness.md](04_graph_readiness.md)**:

    -   *Trigger*: Applying the temporal label maturity filter isolates the
        training seed nodes into disconnected components with zero degree.
    -   *Action*: Re-evaluate edge directionality, check temporal edge window
        overlap, and ensure bridge entity resolution covers the labeled cohort.
