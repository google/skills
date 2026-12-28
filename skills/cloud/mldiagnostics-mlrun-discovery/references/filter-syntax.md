# Filter Syntax, Pagination, and REST Escape Hatch

## Table of Contents

-   [1. Pagination and Filtering Defaults](#1-pagination-and-filtering-defaults) (lines 11–24)
-   [2. Why `--sort-by` Is Omitted on Default Queries](#2-why---sort-by-is-omitted-on-default-queries) (lines 26–35)
-   [3. Client-Side `gcloud --filter` Expressions](#3-client-side-gcloud---filter-expressions) (lines 37–66)
-   [4. Server-Side REST Escape Hatch](#4-server-side-rest-escape-hatch) (lines 68–113)
-   [5. Cross-Run Configuration Comparison](#5-cross-run-configuration-comparison) (lines 115–143)

## 1. Pagination and Filtering Defaults

Use `--page-size=50` consistently to keep response payloads bounded while
avoiding the backend's tiny default page size of `10`:

-   **Recent runs (unfiltered, 1 RPC):** Run with `--page-size=50 --limit=50`
    and omit `--sort-by` and `--filter`. The API returns the 50 most recently
    updated runs (`updateTime DESC`) in a single RPC.
-   **Filtered lookups (`--filter`):** Pass `--page-size=50 --limit=25`.
    Because `gcloud` evaluates `--filter` client-side across pages,
    `--page-size=50` reduces RPC round-trips relative to the default of `10`
    while `--limit=25` caps displayed output at 25 matches.
-   **Large projects (`>= 2,000` runs):** Use the server-side REST escape hatch
    in Section 4 if a client-side filtered scan is too slow.

## 2. Why `--sort-by` Is Omitted on Default Queries

-   The Cluster Director API already sets its default ordering to
    `updateTime DESC` (most recently updated runs first).
-   Passing either `--sort-by` or `--filter` causes `gcloud` to fetch every
    page in the region before sorting or filtering locally.
-   **Rule:** Keep default discovery queries free of `--sort-by` and `--filter`
    so `--page-size=50 --limit=50` returns the 50 newest runs in a single RPC.
    Pass `--sort-by` only when requesting a non-default sort order (such as
    `--sort-by=createTime`), and pair it with `--page-size=50`.

## 3. Client-Side `gcloud --filter` Expressions

All `gcloud` `--filter` expressions match the **camelCase** JSON response
fields returned by `machine-learning-run list`:

| Intent | Exact `--filter` Expression | Notes |
| :--- | :--- | :--- |
| Active runs only | `runPhase=ACTIVE` | Valid phases: `ACTIVE`, `COMPLETED`, `FAILED`. **NEVER** use `state=` (unpopulated). |
| Failed runs only | `runPhase=FAILED` | Hand off root-cause triage out of scope for run discovery. |
| Runs by orchestrator | `orchestrator=GKE`, `orchestrator=SLURM`, or `orchestrator=CUSTOM` | Standalone Compute Engine GPU/TPU VMs emit `CUSTOM`, not `GCE`. |
| Display name match | `displayName:my-experiment` | Substring match (`:`) or exact match (`=`). |
| Run group / run set | `runGroup="llama3-8b-pretrain"` or `runSet="ablation-v2"` | Use to group experiments for config comparisons. |
| Label filter | `labels.env=prod` | Matches entries in the top-level `labels` map. |
| GKE workload | `workloadDetails.gke.cluster~"(^|/clusters/)my-cluster$" AND workloadDetails.gke.namespace="ml-prod" AND workloadDetails.gke.id="train-jobset-01"` | `cluster` can store either a full resource path (`projects/{project_id}/locations/{location}/clusters/{cluster}`) or a bare short cluster name (`my-cluster`); `(^|/clusters/)` matches both without substring collisions. Also supports `workloadDetails.gke.kind` and `workloadDetails.gke.parentWorkload`. |
| Slurm job | `orchestrator=SLURM AND workloadDetails.slurm.cluster~"(^|/clusters/)ml-slurm-01$" AND workloadDetails.slurm.jobId=42` | `cluster` can store a full resource path or bare cluster name; `(^|/clusters/)` matches both. `jobId` is a `string` field storing the numeric Slurm job ID (`"42"`); client-side `gcloud` accepts `42` or `"42"`, whereas server-side REST requires quotes (`workload_details.slurm.job_id="42"`). |
| Compute Engine / Custom | `orchestrator=CUSTOM AND workloadDetails.custom.displayName:train-vm` | Also supports `workloadDetails.custom.id` and `workloadDetails.targets.hostname:train-vm`. |
| Combined time + phase | `runPhase=ACTIVE AND updateTime>"2026-11-01T00:00:00Z"` | ISO-8601 UTC timestamps. |

Pair `--filter` with `--page-size=50` and `--limit=25`:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
gcloud alpha mldiagnostics machine-learning-run list \
  --location={region} \
  --project={project_id} \
  --page-size=50 \
  --filter='orchestrator=SLURM AND workloadDetails.slurm.jobId=42' \
  --limit=25 \
  --format=json </dev/null
```

## 4. Server-Side REST Escape Hatch

When a project holds thousands of runs and a sparse `gcloud --filter` would
scan too many pages, query the Cluster Director REST endpoint directly using
**snake_case** REST filter fields. First validate `{project_id}` and `{region}`
against strict identifier allowlists (rejecting `.`, `..`, `/`, `?`, `#`,
quotes, and whitespace) before interpolating them into the URL:

-   `{project_id}`: `^[a-z][-a-z0-9]{4,28}[a-z0-9]$`
-   `{region}`: `^[a-z]+-[a-z]+[0-9]+$`

Then follow [Usage Attribution](attribution.md) and call the `v1alpha` REST
endpoint with `--proto =https --proto-redir =https`, passing the bearer token
via `curl --config -` on `stdin` (or a `0600` `mktemp` file passed to `-K` and
removed with `trap`, never on CLI `argv`):

```bash
ACCESS_TOKEN="$(CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" gcloud auth print-access-token </dev/null)" || exit 1
[ -n "${ACCESS_TOKEN}" ] || exit 1

printf 'header = "Authorization: Bearer %s"\n' "${ACCESS_TOKEN}" | \
curl -sS --proto =https --proto-redir =https \
  --config - \
  -H "User-Agent: curl agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
  --get \
  --data-urlencode "orderBy=update_time desc" \
  --data-urlencode "pageSize=50" \
  --data-urlencode 'filter=run_phase="ACTIVE" AND orchestrator="GKE"' \
  "https://hypercomputecluster.googleapis.com/v1alpha/projects/{project_id}/locations/{region}/machineLearningRuns"
```

Server-side REST filter caveats:

-   Field names use **snake_case** (`run_phase`, `update_time`, `run_set`,
    `run_group`, `display_name`, `workload_details.gke.id`,
    `workload_details.gke.cluster`, `workload_details.gke.cluster_name` for
    short GKE cluster names, `workload_details.slurm.job_id`,
    `workload_details.slurm.cluster`).
-   Quote string-typed values in server-side REST filters. In particular,
    `workload_details.slurm.job_id` is a `string` field, so use
    `workload_details.slurm.job_id="42"` (unquoted `=42` fails server-side
    type validation).
-   `workload_details.custom.*` fields are **not** indexed for server-side
    filtering; for Compute Engine / Custom runs, filter on
    `orchestrator="CUSTOM"` server-side and inspect `workloadDetails.custom`
    or `displayName` locally.

## 5. Cross-Run Configuration Comparison

To compare hardware or software configurations across runs in the same
`runGroup` or `runSet`:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
gcloud alpha mldiagnostics machine-learning-run list \
  --location={region} \
  --project={project_id} \
  --page-size=50 \
  --filter='runGroup="{run_group}"' \
  --format='table(name.basename():label=RUN_ID,displayName,runPhase,orchestrator,updateTime)' </dev/null
```

Then run the following command on each candidate run and diff:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-mlrun-discovery)" \
gcloud alpha mldiagnostics machine-learning-run describe {run_id} \
  --location={region} \
  --project={project_id} \
  --format=json </dev/null
```

-   `configs.hardwareConfigs` (accelerator topology, chip count, slice shape)
-   `configs.softwareConfigs` (framework versions, XLA/compiler flags, batch
    size, hyperparameters)
-   `artifacts.gcsPath` and `tools[]` (enabled profiling/diagnostics tools)
