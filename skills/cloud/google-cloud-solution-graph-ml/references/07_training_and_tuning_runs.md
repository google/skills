# Step 7: GNN Training, Lift Verification, and Diagnostic Tuning

## Table of Contents

-   [Step 7A: Baseline vs. GNN Lift Verification](#step-7a-baseline-vs-gnn-lift-verification)
    (lines 21–144)
    -   [The Empirical Lift Gate](#the-empirical-lift-gate) (lines 36–53)
    -   [Colab Interactive Rendering & Model Attribution](#colab-interactive-rendering--model-attribution)
        (lines 57–95)
    -   [Interpreting Cross-Entropy (nats) vs. Triage KPIs](#interpreting-cross-entropy-nats-vs-triage-kpis)
        (lines 97–120)
    -   [Early Stopping Checkpoint Restore vs. Final Metrics Echo](#early-stopping-checkpoint-restore-vs-final-metrics-echo)
        (lines 122–144)
-   [Deterministic Upstream Loop-Back Triage Order](#deterministic-upstream-loop-back-triage-order)
    (lines 148–201)
-   [Step 7B: Lightweight HPT & Vertex AI Vizier Hook](#step-7b-lightweight-hpt--vertex-ai-vizier-hook)
    (lines 207–244)

--------------------------------------------------------------------------------

## Step 7A: Baseline vs. GNN Lift Verification

Before embarking on expensive hyperparameter tuning sweeps, evaluate the initial
training runs on the business metric established in
[01_business_and_domain_alignment.md](01_business_and_domain_alignment.md)
(e.g., `PR-AUC`, `Recall@Top-K`, `Precision@K`):

| Model Variant          | Topology Configuration | Expected Role              |
| :--------------------- | :--------------------- | :------------------------- |
| **0-Hop Baseline**     | `num_layers=0`,        | Pure tabular feature       |
:                        : `num_sampling_hops=0`  : baseline (MLP equivalent). :
| **Run #1 (k-Hop GNN)** | `num_layers=2`,        | Relational message passing |
:                        : `num_sampling_hops=2`, : baseline.                  :
:                        : `sampling_width=15`    :                            :

### The Empirical Lift Gate

Calculate both absolute and relative lift over the 0-hop tabular baseline:

-   **Absolute Lift**: $\Delta_{\text{abs}} = \text{Metric}_{\text{GNN}} -
    \text{Metric}_{\text{0-hop}}$
-   **Relative Lift**: $\Delta_{\text{rel}} = \frac{\text{Metric}_{\text{GNN}} -
    \text{Metric}_{\text{0-hop}}}{\text{Metric}_{\text{0-hop}}}$

> [!CAUTION] **Hard Tuning Block**: Never initiate hyperparameter optimization
> (HPT) sweeps if: 1. $\Delta_{\text{abs}} \le 0$ (the GNN performs equal to or
> worse than tabular features alone). 2. Validation `PR-AUC` / `ROC-AUC > 0.99`
> on an imbalanced dataset (indicates severe label or feature leakage).
>
> Explain that hyperparameter sweeps cannot fix fundamental data, structural, or
> ontology noise. Always explicitly inform the user that even after positive
> empirical lift is confirmed, initiating automated Vertex AI Vizier sweeps
> strictly requires human approval for trial budget and machine costs.

<a id="colab-interactive-rendering--model-attribution"></a>

### Colab Interactive Rendering & Model Attribution

In Vertex AI Colab Enterprise, use `IPython.display.display` to render
evaluation tables, Altair interactive curves, and perturbation analysis reports:

```python
from IPython.display import display
import numpy as np

# 1. Render interactive evaluation summary and Altair ROC/PR curves
eval_res = gnn_model.evaluate(graph, seed_node_idxs=test_seeds)
display(eval_res)

# 2. Extract class-specific Davis-Goadrich PR-AUC
pr_auc_delayed = eval_res.per_classes[1].pr_auc()
print(f"Positive-Class PR-AUC: {pr_auc_delayed:.4f}")

# 3. Compute operational Dispatcher / Investigator Triage Precision@K
probs = gnn_model.predict(graph, seed_node_idxs=test_seeds)[:, 1]
top_k_indices = np.argsort(probs)[::-1][:500]
top_k_precision = np.mean(test_labels[top_k_indices])
print(f"Precision@500 Triage Rate: {top_k_precision * 100:.2f}%")

# 4. Topological perturbation analysis & gradient feature saliency
analysis = gnn_model.analyze(graph)
display(analysis)
```

`model.analyze(graph)` applies Maslov-Sneppen edge rewiring and feature
perturbations across nodesets, edgesets, and features:

-   **Topological Drivers**: Measures `delta_loss` caused by breaking specific
    relation types (e.g., `next_rotation` edges yielding `delta_loss=+0.0721`).
-   **Edge Feature Verification**: If edge attributes were not projected to node
    tables and were stripped by `dgf.transform.auto_normalize`, their
    perturbation `delta_loss` will be exactly `+0.0000`, confirming that message
    passing does not encode them!
-   **Feature Gradient Saliency**: Ranks node features by gradient magnitude to
    verify domain hypotheses.

### Interpreting Cross-Entropy (nats) vs. Triage KPIs

1.  **Unweighted Cross-Entropy in `nats`**:
    -   In `dgf`, `valid-loss` is reported as unweighted cross-entropy in
        **`nats`** (base $e$, spanning $0$ to $\infty$), **NOT** as a percentage
        error rate!
    -   A uniform coin-flip baseline on binary targets yields $\ln(2) \approx
        0.6931$ nats. A model predicting the marginal positive base rate $p$
        achieves an entropy floor of $-p \ln(p) - (1-p) \ln(1-p)$ nats (e.g.,
        $\approx 0.380$ nats for a $12.7\%$ positive rate).
    -   Because real-world operational environments experience unobservable
        post-cutoff shocks, validation loss cannot reach $0$. A validation loss
        of $0.34$ nats represents strong predictive convergence, not a $34\%$
        error.
2.  **Why Accuracy is Deceptive on Imbalanced Cohorts**:
    -   On a dataset with $10\%$ positive incidence, a trivial dummy model
        predicting all negatives achieves $90\%$ accuracy. However, for a dummy
        or random ranking baseline on an imbalanced dataset, the expected
        `PR-AUC` is not $0.0$, but rather the positive class base rate $P / (P +
        N)$ (e.g., $0.10$ for a $10\%$ positive class, or $0.0035$ for a
        $0.35\%$ fraud cohort).
    -   Operational decisions focus on queue capacity (e.g., top 500 alerts per
        shift). Always evaluate **`PR-AUC`** and **`Precision@K`** to measure
        true cascade enrichment.

### Early Stopping Checkpoint Restore vs. Final Metrics Echo

When training with `early_stopping=True` in `dgf.learning.train_node_model`:

> [!WARNING] **Stdout Logging Quirk**: When early stopping triggers,
> `train_node_model` logs:
> `Restoring best model parameters with validation loss X from step K` The
> returned Python model object holds **step `K`'s restored optimal weights**.
> However, the subsequent terminal line:
> `Final metrics: {'step': 'N', 'train-loss': ..., 'valid-loss': ...}` echoes
> the progress bar dictionary of the **last loop iteration (`step N`)**, NOT
> step `K`! Do not be alarmed if `Final metrics` shows a higher loss than step
> `K`; evaluate `model.evaluate(graph, seed_node_idxs=valid_seeds)` (or
> `test_seeds` matching disjoint splits, or inspect
> `model.data().final_evaluation` when auto-split) to verify that the restored
> checkpoint is active without leaking training seeds.

**Epoch Calibration & High-Cardinality Memorization**: Calculate approximate
training epochs as $$\text{Epoch} \approx \frac{\text{step} \times
\text{batch\_size}}{|\text{TRAIN nodes}|}$$. High-cardinality entity embeddings
(e.g., aircraft tail IDs, user account keys) frequently begin memorizing on Pass
2 (Epoch > 1.0), causing validation log-loss to drift upward while
classification ranking and PR-AUC remain strong.

--------------------------------------------------------------------------------

## Deterministic Upstream Loop-Back Triage Order

When empirical validation fails or training encounters bottlenecks, follow this
strict four-priority triage order:

```mermaid
flowchart TD
    RunFail[Training Failure / Anomaly] --> T1{AUC > 0.99 or Train/Val Collapse?}
    T1 -->|Yes| L5[Loop to Step 5: Split/Label Leakage or Step 2: Post-Event Features]
    T1 -->|No| T2{GNN <= 0-Hop Baseline?}
    T2 -->|Yes| L4[Loop to Step 4: Sentinel Hubs or Step 3: Noisy Relations]
    T2 -->|No| T3{Both 0-Hop & GNN Weak?}
    T3 -->|Yes| L2[Loop to Step 2: Feature Engineering or Step 5: Switch to HGAT]
    T3 -->|No| T4[Resource / Memory Bottleneck: Tune Sampling & Batch Size]
```

1.  **Priority 1: Metric Leakage (`AUC > 0.99` or extreme Train/Val
    divergence)**:

    -   *Investigation*: Inspect target column in features or future event
        timestamps.
    -   *Remediation*: Loop to
        [05_gnn_architecture_and_labels.md](05_gnn_architecture_and_labels.md)
        to enforce temporal cutoff and verify primary key exclusion (`#id`), or
        loop to [02_data_exploration.md](02_data_exploration.md) to eliminate
        post-event leakage columns.

2.  **Priority 2: No Graph Lift ($k\text{-Hop GNN} \le \text{0-Hop
    Baseline}$)**:

    -   *Investigation*: Over-smoothing, bridge entity dilution, or high orphan
        rate.
    -   *Remediation*: Loop to [04_graph_readiness.md](04_graph_readiness.md) to
        filter out sentinel super-hubs (`'Unknown'`, `'-1'`) that collapse
        message passing, or loop to
        [03_ontology_mapping.md](03_ontology_mapping.md) to prune noisy edge
        types and verify edge directionality.

3.  **Priority 3: Both Models Exhibit Weak Predictive Signal**:

    -   *Investigation*: Insufficient tabular feature representations or complex
        relational noise.
    -   *Remediation*: Loop to [02_data_exploration.md](02_data_exploration.md)
        to engineer richer entity-level aggregations, or loop to
        [05_gnn_architecture_and_labels.md](05_gnn_architecture_and_labels.md)
        to switch from `"heterogeneous_message_passing"` to
        `"heterogeneous_graph_attention_network"`.

4.  **Priority 4: Out-Of-Memory (OOM) or Slow Epoch Latency**:

    -   *Remediation*: Reduce `sampling_width` from `15` to `10`, reduce
        `batch_size`, enable `cache_normalized_features=True`, or promote the
        dataset to Tier 2 distributed sampling with `dgf.beam` on Cloud
        Dataflow.

--------------------------------------------------------------------------------

<a id="step-7b-lightweight-hpt--vertex-ai-vizier-hook"></a>

## Step 7B: Lightweight HPT & Vertex AI Vizier Hook

Once positive graph lift ($\Delta > 0$) is proven, unlock hyperparameter tuning:

### Option 1: In-Notebook Trial Loop (Beginner / Rapid Experimentation)

Run 4–8 bounded trials within the Colab notebook varying key parameters:

```python
search_grid = [
    {"learning_rate": 1e-3, "node_embedding_dim": 64, "sampling_width": 15},
    {"learning_rate": 5e-4, "node_embedding_dim": 128, "sampling_width": 15},
    {"learning_rate": 1e-3, "node_embedding_dim": 64, "sampling_width": 25},
    {"learning_rate": 5e-4, "node_embedding_dim": 128, "sampling_width": 25},
]
```

### Option 2: Vertex AI Vizier Custom Job (Production Scale)

For distributed hyperparameter search across cloud workers:

-   Uses Vertex AI Vizier with Bayesian optimization targeting
    `max(val_pr_auc)`.
-   **Human-in-the-Loop Approval Required**: Note that Vizier hyperparameter
    sweeps strictly require human approval for trial budget and machine costs
    only after empirical lift is verified. Always confirm trial count (e.g.,
    20 trials), machine types (`g2-standard-8` with NVIDIA L4), and estimated
    Google Cloud budget with the user before launching to prevent unexpected
    multi-trial GPU compute charges (follow [Usage Attribution](attribution.md)
    when executing the command):

    ```bash
    gcloud ai hp-tuning-jobs create \
      --project="{project_id}" \
      --region="us-central1" \
      --display-name="dgf-gnn-vizier-sweep" \
      --config="vizier_study_config.yaml"
    ```
