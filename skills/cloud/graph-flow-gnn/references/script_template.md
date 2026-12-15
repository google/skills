# Script template: train a model from CSV files

A complete script that converts CSV files into a graph, inspects and validates
the schema, trains a node classifier on an explicit split, evaluates on the
held-out test split, and saves the graph, HTML report, metrics, and model.

-   [Requirements](#requirements): Lines 12-25
-   [train.py](#trainpy): Lines 27-151
-   [Run](#run): Lines 153-161
-   [Variations](#variations): Lines 163-180

## Requirements

Give the user the install command and wait for approval before changing their
environment:

```bash
pip install -U "dgf>=0.2.0,<0.3.0"
```

`requirements.txt` for the project:

```text
dgf>=0.2.0,<0.3.0
```

## train.py

```python
"""Trains a Graph Flow node classification model from CSV files."""

import argparse
import csv
import json
import os

import dgf
import numpy as np

S = dgf.data.FeatureSemantic
F = dgf.data.FeatureFormat


def _rows(path: str) -> list[dict[str, str]]:
  with open(path, newline="") as f:
    return list(csv.DictReader(f))


def main() -> None:
  parser = argparse.ArgumentParser()
  parser.add_argument("--data_dir", required=True)
  parser.add_argument("--output_dir", required=True)
  parser.add_argument("--num_train_steps", type=int, default=20_000)
  args = parser.parse_args()

  out = args.output_dir
  os.makedirs(out, exist_ok=True)
  papers = _rows(os.path.join(args.data_dir, "papers.csv"))
  citations = _rows(os.path.join(args.data_dir, "citations.csv"))
  idx = {r["paper_id"]: i for i, r in enumerate(papers)}

  # 1. Schema: one semantic per feature. Split columns stay out of the schema.
  schema = dgf.data.GraphSchema(
      node_sets={
          "paper": dgf.data.NodeSchema(
              features={
                  "#id": dgf.data.FeatureSchema(F.BYTES, S.PRIMARY_ID),
                  "pages": dgf.data.FeatureSchema(F.FLOAT_32, S.NUMERICAL),
                  "venue": dgf.data.FeatureSchema(F.BYTES, S.CATEGORICAL),
                  # Integer class label: CATEGORICAL, not NUMERICAL.
                  "topic": dgf.data.FeatureSchema(F.INTEGER_64, S.CATEGORICAL),
              }
          )
      },
      edge_sets={
          "cites": dgf.data.EdgeSchema(source="paper", target="paper")
      },
  )
  # 2. Graph: NumPy arrays; edge adjacency holds 0-based row indices, not IDs.
  graph = dgf.data.InMemoryGraph(
      node_sets={
          "paper": dgf.data.InMemoryNodeSet(
              num_nodes=len(papers),
              features={
                  "#id": np.array([r["paper_id"].encode() for r in papers]),
                  "pages": np.array(
                      [float(r["pages"]) for r in papers], dtype=np.float32
                  ),
                  "venue": np.array([r["venue"].encode() for r in papers]),
                  "topic": np.array(
                      [int(r["topic"]) for r in papers], dtype=np.int64
                  ),
              },
          )
      },
      edge_sets={
          "cites": dgf.data.InMemoryEdgeSet(
              adjacency=np.array(
                  [
                      [idx[r["citing_id"]] for r in citations],
                      [idx[r["cited_id"]] for r in citations],
                  ],
                  dtype=np.int64,
              ).reshape(2, -1),
              features={},
          )
      },
  )
  # 3. Inspect and validate (raises on errors and on warnings by default).
  dgf.analyse.print_schema(schema)
  dgf.validate.validate_graph(graph, schema)
  dgf.io.write_graph(graph, schema, os.path.join(out, "graph"))

  # 4. Train on the explicit split (always pass both train and valid seeds).
  split = np.array([r["split"] for r in papers])
  model = dgf.learning.train_node_model(
      graph=graph,
      schema=schema,
      target_nodeset="paper",
      target_column="topic",
      train_seed_nodes=np.flatnonzero(split == "train"),
      valid_seed_nodes=np.flatnonzero(split == "valid"),
      num_train_steps=args.num_train_steps,
  )

  # 5. Report and evaluate on the held-out test split (num_eval_steps=None).
  with open(os.path.join(out, "model_report.html"), "w") as f:
    f.write(model.describe().html())
  ev = model.evaluate(
      graph,
      num_eval_steps=None,
      seed_node_idxs=np.flatnonzero(split == "test"),
  )
  assert ev.accuracy is not None and ev.auc is not None
  with open(os.path.join(out, "test_metrics.json"), "w") as f:
    json.dump(
        {
            "accuracy": float(ev.accuracy),
            "auc": float(ev.auc),
            "num_examples": ev.num_examples,
        },
        f,
    )

  # 6. Save the model to its own directory.
  model.save(os.path.join(out, "model"))


if __name__ == "__main__":
  main()
```

## Run

```bash
python train.py --data_dir={data_dir} --output_dir={output_dir} --num_train_steps=200
```

Without a GPU, keep `--num_train_steps` small (a few hundred) for smoke tests
and tell the user the model is under-trained. Once one smoke run succeeds and
its outputs look right, stop: do not run the script again only to double-check.

## Variations

-   **Existing graph directory:** replace steps 1 and 2 with
    `graph, schema = dgf.io.read_graph(path)`, inspect with `print_schema`, fix
    semantics and delete split and identifier columns on `schema`, then call
    `validate_graph(graph, schema)`.
-   **Missing numerical values:** impute them (for example with the median of
    the known values) on all rows before validation; `NaN` raises `ValueError`.
-   **Link prediction:** train with
    `dgf.learning.train_link_model(graph=..., schema=..., target_edgeset=...)`;
    score all candidates in one call via `model.predict(graph,
    source_node_idxs=..., target_node_idxs=..., all_combinations=True)` or rank
    dot products of `model.predict_embedding(..., encoder="source" | "target")`.
-   **Temporal data:** add creation times and timeseries features (see the
    Temporal graphs section of `SKILL.md`) and pass `time_aware=True`.
-   **Model analysis:** after training, write
    `model.analyze(graph, max_duration=60.0).html()` to a file to inspect
    feature and edgeset importance or catch label leaks.
