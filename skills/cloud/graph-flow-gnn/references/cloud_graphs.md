# BigQuery and Spanner property graphs

Use this guide to load a BigQuery or Spanner property graph into `dgf` and
train on it. The import functions return a raw graph: it needs the fixes below
before it validates or trains correctly.

-   [Prerequisites](#prerequisites): Lines 15-52
-   [Load the graph](#load-the-graph): Lines 54-85
-   [Fix the imported graph](#fix-the-imported-graph-before-training): Lines
    87-120
-   [Limits](#limits-in-dgf-020): Lines 122-143
-   [Sample subgraphs](#sample-subgraphs-without-loading-the-graph): Lines
    145-190

## Prerequisites

`dgf` runs locally and needs no Google Cloud resource. Apply this checklist only
when the user reads a BigQuery or Spanner property graph, or reads or writes
graphs on Cloud Storage. Give the user the commands (prefix `gcloud` as
described in the usage attribution reference) and let them approve each one:

-   **CLI:** If `gcloud` is missing, link the
    [Google Cloud CLI installation guide](https://docs.cloud.google.com/sdk/docs/install-sdk.md)
    and let the user install it; fall back to the official documentation rather
    than installing it yourself.
-   **Project and billing:** Select the project with
    `gcloud config set project {project_id}`. The project needs an active
    billing account, even when usage stays within free tier limits.
-   **Authentication:** Use `gcloud auth login` for the CLI and
    `gcloud auth application-default login` for the Python client, or set
    `GOOGLE_APPLICATION_CREDENTIALS` to a service account key file.
-   **APIs and roles:** Enable only the APIs of the sources in use with
    `gcloud services enable {api}`, and grant only the roles below. Granting
    roles is a sensitive operation: ask the user to approve or run it, and
    prefer these narrow roles over project-wide admin roles.

Source        | API to enable             | Roles for the caller
------------- | ------------------------- | --------------------
Cloud Storage | `storage.googleapis.com`  | `roles/storage.objectViewer` to read, `roles/storage.objectUser` to write
BigQuery      | `bigquery.googleapis.com` | `roles/bigquery.dataViewer` on the dataset, `roles/bigquery.jobUser` on the project, `roles/storage.objectUser` on the export bucket
Spanner       | `spanner.googleapis.com`  | `roles/spanner.databaseReader` on the database

-   **Region:** Create buckets in a well-supported region such as `us-central1`
    (see [Google Cloud locations](https://cloud.google.com/about/locations)),
    in the same location as the BigQuery dataset.
-   **Cost:** Reading a graph runs billable BigQuery queries or Spanner reads.
    Before loading a large graph, tell the user and point to
    [Google Cloud pricing](https://cloud.google.com/pricing) rather than
    quoting prices.
-   **Cleanup:** Remove graphs, models, and temporary exports that are no
    longer needed with `gcloud storage rm --recursive gs://{bucket}/{prefix}`
    after the user confirms.

## Load the graph

```python
import dgf

# BigQuery: tables are exported to Parquet files under work_dir, read, and the
# temporary files are deleted. work_dir must be a gs:// path.
graph, schema = dgf.io.read_bigquery_graph(
    project="{project_id}",
    dataset="{dataset_id}",
    graph="{graph_id}",
    work_dir="gs://{bucket}/tmp",
)

# Spanner: reads the base tables in one consistent snapshot, in process.
graph, schema = dgf.io.read_spanner_graph(
    project="{project_id}",
    instance="{instance_id}",
    database="{database_id}",
    graph="{graph_id}",
)
```

-   **Inspect first:** `dgf.io.read_bigquery_graph_schema(project, dataset,
    graph)` and `dgf.io.read_spanner_graph_schema(project, instance, database,
    graph)` return only the schema, without reading data.
-   **Keep a copy:** `dgf.io.export_bigquery_graph_to_disk(path, project,
    dataset, graph)` writes a graph directory to `gs://`; reload it with
    `dgf.io.read_graph(path)` instead of querying BigQuery on every run. Delete
    it with `gcloud storage rm --recursive` when the user no longer needs it.
-   **Use these functions** rather than hand-written SQL or GQL that rebuilds
    NumPy arrays: they map keys to node indices and keep edges consistent.

## Fix the imported graph before training

The imported schema is raw. Apply these fixes, then run
`dgf.validate.validate_graph(graph, schema)`:

1.  **Semantics are `UNKNOWN`.** Every property that is not a key or a
    timestamp arrives with the `UNKNOWN` semantic, which fails validation. Run
    `schema = dgf.analyse.infer_schema_semantic(schema)`, then set integer class
    labels and integer codes to `CATEGORICAL` yourself (inference makes numbers
    `NUMERICAL`, except integers whose name starts with `is_`).
2.  **Creation times are not marked.** For `time_aware=True`, set
    `is_creation_time=True` on the creation timestamp of each nodeset and
    edgeset that evolves over time.
3.  **Timestamps arrive in Unix microseconds.** Both BigQuery and Spanner import
    `TIMESTAMP` scalars and `ARRAY<TIMESTAMP>` elements as Unix microseconds,
    whereas `dgf` normalizers expect Unix seconds. Integer-divide imported
    timestamp arrays (and each row of imported timestamp sequences) by
    `1_000_000` before training.
4.  **Timestamp arrays get the `TIMESERIES` semantic.** An `ARRAY<TIMESTAMP>`
    property is imported with `FeatureSemantic.TIMESERIES`. Change it to
    `TIMESTAMP` with `is_timeseries=True`, `is_creation_time=True`, and a
    `group`, and sort each row's timestamps ascending (reordering paired
    timeseries value arrays by the same index order), as described in the
    Temporal graphs section of `SKILL.md`.
5.  **`NULL` becomes a default value.** Missing properties are imported as `0`,
    `0.0`, `False`, or an empty string, not as `NaN`. When a missing value must
    be distinguishable (for example a missing label), filter or flag those rows
    in the source table or view, and keep unlabeled rows out of the seed
    indices.
6.  **The key keeps its column name.** A single-column key becomes the
    `PRIMARY_ID` feature under its own name (for example `account_id`, not
    `#id`). Look it up by semantic when joining external tables.
7.  **Remove non-inputs.** Delete split columns, identifiers, and leaking
    properties from a copy of the schema, as for any other graph.

## Limits in `dgf` 0.2.0

-   BigQuery node tables need a **single-column key**; composite keys raise
    `NotImplementedError`. Edge tables must reference the key columns of their
    source and destination node tables.
-   `STRUCT` properties are not supported: expose them as arrays or scalar
    columns in a view.
-   Both online database samplers (`create_bigquery_graph_sampler` and
    `create_graph_spanner_sampler`) only support single `STRING` or `BYTES`
    keys (integer keys raise), and do not support temporal sampling
    (`time_aware=True` plans raise `NotImplementedError` in the BigQuery
    sampler).
-   In `dgf` 0.2.0, `create_graph_spanner_sampler` passes Spanner `TO_JSON`
    values straight into `np.array` with no `NULL` defaults or timestamp
    parsing: `TIMESTAMP` columns raise `ValueError`, `NULL` `INT64` raises
    `TypeError`, `NULL` `FLOAT64` becomes `NaN`, and `NULL` `STRING` turns into
    the bytes `b"None"`. Exclude nullable and timestamp columns from sampled
    features (or coalesce them in a view) when using `0.2.0`.
-   Both readers load the whole graph into memory. For graphs that do not fit,
    export once and load part of it with `read_graph(schema_filter=...)`, or
    see the
    [offline distributed sampler tutorial](https://google.github.io/distributed_graph_flow/tutorial/gcp_offline_distributed_sampler/).

## Sample subgraphs without loading the graph

To score a small batch of new entities directly from the database with a trained
node model, reuse `model.data().sampling_plan` with `multi_visit=False` (via
`dataclasses.replace`, because `train_node_model` builds plans with
`multi_visit=True` and online samplers built after `0.2.0` reject
`multi_visit=True` with `NotImplementedError`) and `model.data().schema` so the
sampled neighborhood and fixed feature semantics match training, then call
`model.predict_on_graph_sample_batch(samples)`. `sample` takes primary keys and
returns one `InMemoryGraph` per seed (with the seed at index 0 of the seed
nodeset):

```python
import dataclasses

plan = dataclasses.replace(model.data().sampling_plan, multi_visit=False)
sampler = dgf.sampling.create_bigquery_graph_sampler(
    project="{project_id}", dataset="{dataset_id}", graph="{graph_id}",
    plan=plan, schema=model.data().schema)
samples = sampler.sample(["{key_1}", "{key_2}"])
predictions = model.predict_on_graph_sample_batch(samples)
```

```python
# Spanner (dgf 0.2.0): use create_graph_spanner_sampler (newer GitHub main
# aliases such as create_spanner_graph_sampler_gcp are not in 0.2.0); `sample`
# takes keys as `bytes`.
import dataclasses

plan = dataclasses.replace(model.data().sampling_plan, multi_visit=False)
sampler = dgf.sampling.create_graph_spanner_sampler(
    project="{project_id}", instance="{instance_id}",
    database="{database_id}", graph="{graph_id}",
    plan=plan, schema=model.data().schema)
samples = sampler.sample([b"{key_1}", b"{key_2}"])
predictions = model.predict_on_graph_sample_batch(samples)
```

When sampling without a trained model, pass a schema from `read_*_graph_schema`
and `dgf.sampling.SimpleSamplingConfig(seed_nodeset="{nodeset}", num_hops=2,
hop_width=5, multi_visit=False)`. Each `sample` call runs a database query, so
batch the seeds. Subgraphs returned by `create_bigquery_graph_sampler` (and by
`create_graph_spanner_sampler` in versions after `0.2.0`, where timestamp and
`NULL` handling are fixed) carry `TIMESTAMP` values (and `ARRAY<TIMESTAMP>`
elements) in Unix microseconds: integer-divide them by `1_000_000` before
scoring with a model trained on Unix seconds.
