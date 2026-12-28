# Tracer Levels, Buffer Limits, and REST Escape Hatches

Use this reference to map user profiling preferences to exact
`gcloud alpha mldiagnostics` CLI flags, understand circular buffer limits,
handle non-default XProf server ports, and delete a single profiler session
record using REST.

## Contents

-   [CLI Flag Matrix and Defaults](#cli-flag-matrix-and-defaults): Lines 15-64
-   [Circular Buffer and Target Sizing](#circular-buffer-and-target-sizing): Lines 65-83
-   [Custom Port REST Escape Hatch for On-Demand Captures](#custom-port-rest-escape-hatch-for-on-demand-captures): Lines 84-132
-   [Delete a Single Profiler Session with REST](#delete-a-single-profiler-session-with-rest): Lines 134-181

## CLI Flag Matrix and Defaults

The `profiler-session capture` and `machine-learning-run
start-continuous-profiling` commands use distinct enum strings and expose
different flag sets. Never mix them.

### `profiler-session capture --kind=on-demand`

| Flag | Accepted Values | CLI Default | Notes |
| :--- | :--- | :--- | :--- |
| `PROFILER_SESSION` (positional) | Lowercase DNS-safe ID (`<= 63` chars) | None (required) | Pass as first positional argument (for example, `on-demand-20261203-180000`). |
| `--targets` | Comma-separated target IDs | None (required) | Target IDs from `profiler-target list` (suffix after `/profilerTargets/`). |
| `--duration` | Duration string (for example, `10s`, `5000ms`) | None (required for `on-demand`) | Client hook rejects `on-demand` without `--duration`. |
| `--host-tracer-level` | `host-tracer-level-disabled`, `host-tracer-level-critical`, `host-tracer-level-info`, `host-tracer-level-verbose` | `host-tracer-level-info` | Controls host CPU trace detail. `verbose` increases trace size significantly. |
| `--device-tracer-level` | `device-tracer-level-disabled`, `device-tracer-level-enabled` | `device-tracer-level-enabled` | Controls TPU or GPU device trace collection. |
| `--python-tracer-level` | `python-tracer-level-disabled`, `python-tracer-level-enabled` | `python-tracer-level-disabled` | Captures Python call stacks; adds host overhead when enabled. |
| `--is-trace-enabled` | Boolean flag (`store_true`) | `null` | Backend derives and overwrites `isTraceEnabled` from the three tracer levels above. |

### `machine-learning-run start-continuous-profiling` (Preview)

| Flag | Accepted Values | CLI Default | Notes |
| :--- | :--- | :--- | :--- |
| `--machine-learning-run` | Canonical `{run_id}` | None (required) | Active run with non-empty `artifacts.gcsPath`. |
| `--targets` | Comma-separated target IDs | None (required) | Target IDs from `profiler-target list`. |
| `--device-tracer-level` | `enabled`, `disabled` | `enabled` | Uses short enum names. Device (TPU) traces only. |
| `--xprof-server-port` | TCP port integer | `9999` (backend default) | Set only if the workload profiler server listens on a non-default port. |

**Forbidden flags on `start-continuous-profiling`:** Never pass
`--host-tracer-level`, `--python-tracer-level`, or `--duration`. Continuous
profiling records device traces only, because the circular buffer does not
bound host and Python trace streams.

### `profiler-session capture --kind=snapshot` (Preview)

| Flag | Accepted Values | Notes |
| :--- | :--- | :--- |
| `PROFILER_SESSION` (positional) | Lowercase DNS-safe ID (`<= 63` chars) | Required positional argument (for example, `snapshot-20261203-180500`). |
| `--targets` | Comma-separated target IDs | Must be a subset of `continuousProfilingSweep.profilerTargets`. |

**Omitted flags on `snapshot`:** Omit `--duration`, `--host-tracer-level`,
`--device-tracer-level`, and `--python-tracer-level`. A snapshot flushes the
existing in-memory circular buffer configured when the sweep started.

### `machine-learning-run stop-continuous-profiling` (Preview)

Accepts `--machine-learning-run`, `--location`, and `--project` only. Never pass
`--targets`; stopping a sweep stops all targets in the sweep and discards
uncaptured in-memory buffers while leaving previously saved snapshots in Cloud
Storage intact.

## Circular Buffer and Target Sizing

-   **Per-host buffer cap (`2 GB`):** Continuous profiling keeps the most recent
    device trace window in a `2 GB` in-memory circular buffer per profiled host.
    When the buffer fills, the profiler continuously overwrites older events
    until a snapshot flushes the buffer to Cloud Storage.
-   **On-demand host memory and upload sizing:** Capturing all hosts on a large
    multi-slice cluster simultaneously with
    `--host-tracer-level=host-tracer-level-verbose` or
    `--python-tracer-level=python-tracer-level-enabled` produces large trace
    files and increases host memory and upload latency. On large clusters,
    recommend selecting 1 to 4 representative hosts (such as slice-0 worker-0
    plus one peer or straggler host) and keeping `--duration` between `5s` and
    `30s` unless the user requests broader coverage.
-   **Changing continuous sweep parameters:** You cannot modify `--targets`,
    `--device-tracer-level`, or `--xprof-server-port` in place while a sweep is
    running. To change any parameter, obtain explicit user confirmation to run
    `stop-continuous-profiling`, then start a new sweep.

## Custom Port REST Escape Hatch for On-Demand Captures

The `gcloud alpha mldiagnostics profiler-session capture` CLI does not expose
`--xprof-server-port` for `on-demand` captures (unlike
`start-continuous-profiling`). If the workload XProf profiler server listens on
a custom port other than `9999` and the user confirms an on-demand capture, then
validate every interpolated identifier against strict allowlists (rejecting `.`,
`..`, `/`, `?`, `#`, quotes, and whitespace) before constructing the request:

-   `{project_id}`: `^[a-z][-a-z0-9]{4,28}[a-z0-9]$`
-   `{region}`: `^[a-z]+-[a-z]+[0-9]+$`
-   `{run_id}` and `{target_id}`: `^[A-Za-z0-9][A-Za-z0-9._-]{0,255}$` (must not
    be `.` or `..`)
-   `{session_id}` (new `POST` capture): `^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$`
-   `{port}`: integer in `1..65535`
-   `{duration_seconds}`: `^[0-9]+(\.[0-9]+)?s$`

Then follow [Usage Attribution](attribution.md) and call the **Cluster Director
API** `v1alpha` REST endpoint with `--proto =https --proto-redir =https`,
passing the bearer token via `curl --config -` on `stdin` (or a `0600` `mktemp`
file passed to `-K` and removed with `trap`, never on CLI `argv`):

```bash
ACCESS_TOKEN="$(CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-profile-capture)" gcloud auth print-access-token </dev/null)" || exit 1
[ -n "${ACCESS_TOKEN}" ] || exit 1

printf 'header = "Authorization: Bearer %s"\n' "${ACCESS_TOKEN}" | \
curl -sS --proto =https --proto-redir =https -X POST \
  --config - \
  -H "Content-Type: application/json" \
  -H "User-Agent: curl agent-skills/1.0 (skill:mldiagnostics-profile-capture)" \
  -d '{
    "kind": "KIND_ON_DEMAND",
    "duration": "{duration_seconds}",
    "profilerTargets": [
      "projects/{project_id}/locations/{region}/machineLearningRuns/{run_id}/profilerTargets/{target_id}"
    ],
    "xprofServerPort": {port},
    "hostTracerLevel": "HOST_TRACER_LEVEL_INFO",
    "deviceTracerLevel": "DEVICE_TRACER_LEVEL_ENABLED",
    "pythonTracerLevel": "PYTHON_TRACER_LEVEL_DISABLED"
  }' \
  "https://hypercomputecluster.googleapis.com/v1alpha/projects/{project_id}/locations/{region}/machineLearningRuns/{run_id}/profilerSessions?profilerSessionId={session_id}"
```

Omit `CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` and the custom `User-Agent` suffix
if the user opted out of usage attribution, and omit both from copy-pasteable
commands provided for user repositories. Format `{duration_seconds}` in
ProtoJSON seconds (such as `"10s"` or `"5.5s"`, not `"5000ms"`).

## Delete a Single Profiler Session with REST

The `gcloud alpha mldiagnostics profiler-session` command group exposes `list`,
`describe`, and `capture` only; there is no CLI command to delete a single
profiler session (only `machine-learning-run delete` exists in `gcloud`).

When a user explicitly confirms deleting a saved profile, **first** validate all
identifiers and the Cloud Storage folder URI against strict allowlists before
running any deletion command so storage artifacts are never orphaned or
wildcard-deleted:

-   `{project_id}`, `{region}`, and `{run_id}`: same allowlists as above.
-   `{session_id}` (existing `DELETE` target):
    `^[A-Za-z0-9][A-Za-z0-9._-]{0,255}$` (must not be `.` or `..`; accepts
    existing scanned, programmatic, and disaggregated RL session IDs such as
    timestamped or underscore-separated names).
-   `{storage_folder_uri}`:
    `` ^gs://[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]/[^\s"'$`*?\[\]{}\\]+$ `` (must not
    contain `..`; requires a non-empty folder prefix after the bucket name and
    rejects bucket roots `gs://{bucket}/`, wildcards, shell metacharacters, and
    whitespace).

After validation succeeds, remove the Cloud Storage trace folder using single
quotes (`gcloud storage rm -r --project='{project_id}' --
'{storage_folder_uri}'`) first, then delete the `ProfilerSession` metadata
entry using the **Cluster Director API** `v1alpha` REST endpoint (requires
`roles/hypercomputecluster.editor`). Pass the bearer token via `curl --config -`
on `stdin` (or a `0600` `mktemp` file via `-K`, never on CLI `argv`) with
`--proto =https --proto-redir =https`:

```bash
ACCESS_TOKEN="$(CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-profile-capture)" gcloud auth print-access-token </dev/null)" || exit 1
[ -n "${ACCESS_TOKEN}" ] || exit 1

printf 'header = "Authorization: Bearer %s"\n' "${ACCESS_TOKEN}" | \
curl -sS --proto =https --proto-redir =https -X DELETE \
  --config - \
  -H "User-Agent: curl agent-skills/1.0 (skill:mldiagnostics-profile-capture)" \
  "https://hypercomputecluster.googleapis.com/v1alpha/projects/{project_id}/locations/{region}/machineLearningRuns/{run_id}/profilerSessions/{session_id}"
```

Deleting the `ProfilerSession` removes ML Diagnostics database session and
target metadata only and does **not** delete Cloud Storage objects. If
`.xplane.pb` files remain in Cloud Storage, then subsequent
`profiler-session list` calls rediscover them as scanned sessions. Omit
`CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` and the custom `User-Agent` suffix if
the user opted out of usage attribution, and omit both from copy-pasteable
commands provided for user repositories.
