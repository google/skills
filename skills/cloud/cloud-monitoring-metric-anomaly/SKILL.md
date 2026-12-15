---
name: cloud-monitoring-metric-anomaly
metadata:
  version: "1.0.0"
  publisher: google
  category: CloudObservabilityAndMonitoring
description: >-
  Detects anomalies such as spikes, dips, level shifts, and drifts in a metric
  time series, fetched from Cloud Monitoring or provided by the user as a file,
  with the TimesFM forecasting model, and reports each anomaly's
  start time, end time, and deviation from the expected range. Use when asked
  to detect metric anomalies or to check whether a metric behaved unusually.
  Don't use for log anomalies, agent trajectory anomalies, metric discovery,
  PromQL query generation, alerting setup, or root-cause analysis.
---

# Cloud Monitoring Metric Anomaly Detection

Use this skill to find anomalies in a time series, either fetched from Cloud
Monitoring or provided by the user as a file (for example, JSON or CSV). The
bundled `scripts/detect_anomalies.py` script forecasts the expected range of the
time series with the TimesFM 2.5 model and reports the time ranges where the
observed values fall outside it.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or Model Context
Protocol (MCP) command, you MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Workflow

Keep the files of each run, such as saved responses and detector input files, in
a new directory for that run (for example, one made with `mktemp -d`), not in
the skill directory. Otherwise, sessions that run at the same time overwrite
each other's files. `<run_dir>` below stands for that directory.

If the user provides the data as a file, skip to
[Prepare the Input File](#prepare-the-input-file). Otherwise, fetch it from
Cloud Monitoring as described in the next section.

### Fetch Cloud Monitoring Data

If the user asks about a Cloud Monitoring metric and doesn't provide the data,
fetch it with the Cloud Monitoring remote MCP server (MCP server endpoint:
`https://monitoring.googleapis.com/mcp`). Use the `query_range` tool if the user
provides a Prometheus Query Language (PromQL) query or asks for PromQL, and the
`list_timeseries` tool otherwise.

The metric data is stored in a Google Cloud project, so you need its project ID
and access to it:

*   **Project**: Use the project that the user names, and ask for it if the user
    doesn't name one. The project needs an active billing account. Pass the
    project in each request. If a `gcloud` command needs a default project, ask
    the user before you run `gcloud config set project <project_id>`, because
    it changes the default project for later commands.
*   **API**: The Cloud Monitoring API is enabled by default on new projects. If
    a request fails because the API is disabled, ask the user before you run
    `gcloud services enable monitoring.googleapis.com`.
*   **Access**: The user must be signed in with `gcloud auth login` and
    `gcloud auth application-default login`, or with
    `GOOGLE_APPLICATION_CREDENTIALS`. To call the REST API, the user needs the
    Monitoring Viewer role (`roles/monitoring.viewer`) or a custom role with
    the `monitoring.timeSeries.list` permission. To use the MCP tools, the user
    needs the MCP Tool User role (`roles/mcp.toolUser`) and the Monitoring Admin
    role (`roles/monitoring.admin`), as listed in
    [Use the Cloud Monitoring MCP server](https://docs.cloud.google.com/monitoring/docs/use-monitoring-mcp.md#required-roles).
*   **Google Cloud CLI**: The MCP tools don't need the Google Cloud CLI
    (`gcloud`). You need `gcloud` only to sign in, enable the API, or call the
    REST API. If you need it and it isn't installed, tell the user, link to the
    [Google Cloud CLI installation guide](https://docs.cloud.google.com/sdk/docs/install-sdk.md),
    and ask whether they want to install it. Do not install it without the
    user's explicit approval.

If the `list_timeseries` and `query_range` tools aren't available, ask the user
whether to configure the Cloud Monitoring MCP server; the
`cloud-monitoring-metric-selection` skill describes how. If the user declines,
the configuration fails, you can't ask the user, or an MCP tool call fails with
a permission error, call the Cloud Monitoring REST API directly: the
[`projects.timeSeries.list`](https://docs.cloud.google.com/monitoring/api/ref_v3/rest/v3/projects.timeSeries/list.md)
method instead of `list_timeseries`, or the PromQL `query_range` endpoint
instead of `query_range`:

```
https://monitoring.googleapis.com/v1/projects/<project_id>/location/global/prometheus/api/v1/query_range
```

Follow [Usage Attribution](references/attribution.md) for these requests.

1.  **Prepare the Request**: If the user provides a ListTimeSeries request, use
    it as is. Otherwise, build one with the
    `cloud-monitoring-list-time-series-request` skill. If you do not know the
    metric type, use the `cloud-monitoring-metric-selection` skill to find it
    first. When you build the request, make sure that it specifies the
    following fields:

    *   `interval`: `endTime` at the end of the range to check, and `startTime`
        early enough for the history (see the next sections): 14 days or twice
        the length of that range before its start, whichever is longer. For the
        default 24-hour investigation window, that is the last 15 days: 14 days
        of history plus the 24 hours. For a 7-day window, it is the last 21
        days, and for a 14-day window, the last 42 days.
    *   `aggregation`: A `perSeriesAligner` that gives one number per point,
        such as `ALIGN_MEAN` for a `GAUGE` metric, or `ALIGN_RATE` for a `DELTA`
        or `CUMULATIVE` metric with `INT64` or `DOUBLE` values. Set
        `alignmentPeriod` to the alignment period from
        [Choose the Alignment Period](#choose-the-alignment-period) (for example
        `"300s"`).
    *   `view`: `FULL`.

    For PromQL, if the user provides a complete QueryRange request, use it as
    is. Otherwise, use the query that the user provides, or build one with the
    `cloud-monitoring-promql-query` skill, and call `query_range` with the
    following parameters:

    *   `name`: `projects/<project_id>`.
    *   `query`: A query that gives one number per point and has a
        `monitored_resource` label matcher with the metric's monitored resource
        type, `{monitored_resource="<resource_type>"}`. If the step is longer
        than 5 minutes, average over the step so that each point is not a single
        sample: wrap a bare metric selector in
        `avg_over_time(<selector>[<step>])`, or for an aggregated or function
        expression (such as `sum(rate(...))` or `histogram_quantile(...)`),
        widen the inner range window to `[<step>]` or use subquery syntax
        `avg_over_time((<query>)[<step>:])`.
    *   `start`, `end`: The same time range as `interval` above, as RFC 3339
        timestamps.
    *   `step`: The alignment period from
        [Choose the Alignment Period](#choose-the-alignment-period) (for example
        `"5m"`).

2.  **Fetch the Data**: Call the MCP tool or send the REST API request, then
    handle the result:

    *   **Data**: If the output was too long and your environment saved the full
        output to a file, use that file. Otherwise, write the result to a file,
        such as `<run_dir>/ts_page1.json`, exactly as returned. If the response
        has a `nextPageToken`, send the same request again with `pageToken` set
        to that token, and save each page to its own file.
    *   **Error**: Fix the request as the error describes (for example, the
        project, filter, query, interval, or aligner) and send it again, at most
        once per error. If a `query_range` error has no message, verify that the
        PromQL query is valid and has a `monitored_resource` matcher, that
        `start` is before `end`, and that `step` gives at most 11,000 points per
        time series.
    *   **No time series**: Compare the request with what the user asked for. If
        they differ (for example, a typo in the project or metric type, or a
        different time range), correct that difference and send the request
        again once. Otherwise, or if the response is still empty, stop and tell
        the user that the request returned no data. Do not investigate further,
        for example by trying other metric types or queries.

3.  **Convert the Response**: Run `scripts/convert_time_series.py` on all saved
    pages. It needs only the Python standard library:

    ```bash
    python3 scripts/convert_time_series.py --input <run_dir>/ts_page1.json [<run_dir>/ts_page2.json ...] --output_dir <run_dir>/series
    ```

    It writes one detector input file per time series
    (`<run_dir>/series/series_001.json`, and so on), and prints a JSON summary
    with each file's metric and resource labels and number of points. Pass on
    its `warnings` to the user. On failure, it prints an error to stderr and
    exits with code 1. Fix the cause as below, and retry at most once per error,
    as in the Fetch the Data step:

    *   No time series or no points: handle it as in the No time series case of
        the Fetch the Data step. For no points, also verify that `view` is
        `FULL`.
    *   Distribution values: fetch again with the aligner that the error
        suggests.
    *   A missing page: fetch the page for the `nextPageToken` in the error.
    *   An API error: fix the request as the error describes. For a permission
        error, tell the user which permission is missing.

4.  **Analyze Each Time Series**: Run `scripts/detect_anomalies.py` on each
    written file, as described in the next sections. If there are several time
    series, state which time series (its labels) each anomaly belongs to.

### Prepare the Input File

1.  **Get the Time Series**: Use the file or data the user provides, or the
    files that `convert_time_series.py` wrote (see the previous section).
2.  **Convert the Format**: `detect_anomalies.py` reads a JSON list of points,
    each with an ISO 8601 `timestamp` and a numeric `value`:

    ```json
    [
      {"timestamp": "2026-08-20T00:00:00Z", "value": 120.5},
      {"timestamp": "2026-08-20T00:05:00Z", "value": 118.2}
    ]
    ```

    *   If the data is a Cloud Monitoring ListTimeSeries or QueryRange response,
        convert it with `scripts/convert_time_series.py` (see the previous
        section).
    *   If the data is in another shape (such as CSV), write a short script that
        converts it and saves the result to a file in `<run_dir>`. Do not copy
        the points through your own output.
    *   The points can be in ascending or descending time order.
    *   Timestamps without a UTC offset are read as UTC.
    *   Points with an invalid timestamp or value, and duplicate timestamps, are
        dropped with a warning.
    *   Do not fill in missing points (gaps) yourself. `detect_anomalies.py`
        fills gaps in the history, reports gaps in the investigation window, and
        warns about both.
3.  **One Time Series per File**: `detect_anomalies.py` analyzes a single time
    series. If the data contains several time series (for example, one per
    instance), write each to its own file and run `detect_anomalies.py` on each.
4.  **Include Enough History**: `detect_anomalies.py` needs at least 33 valid
    points: 32 for the history (the model reads its context in blocks of 32
    points) and at least 1 to check. With `--missing_as_zero`, the 0s that
    `detect_anomalies.py` fills in also count toward these 33 points. For how
    much history to fetch, see the next section.

### Choose the History and Investigation Windows

`detect_anomalies.py` splits the time series into two windows:

*   **History window**: The leading part of the time series. The model uses it
    as context to learn the normal pattern, such as daily cycles. Points in the
    history window are never flagged.
*   **Investigation window**: The rest of the time series. Only these points are
    checked for anomalies.

By default, `detect_anomalies.py` investigates the last 24 hours. If the user
asks about the last N hours (for example, "the last 6 hours"), pass
`--investigation_hours`. If the user asks about a specific time range (for
example, "since 10:00 yesterday"), pass `--investigation_start` with the start
of that range. In all modes, the history is the data right before the
investigation window, capped at 336 hours (14 days) by default; older data is
ignored. The history needs at least 32 points.

When you fetch the data, fetch 14 days of history or twice the length of the
investigation window, whichever is longer. Many metrics have higher values on
weekdays than on weekends, such as request rates, and with less than two weeks
of history the model can flag normal Mondays or Saturdays. A long window also
needs a history longer than the window itself. For data that the user provides,
use the history it has.

If the history is longer than 336 hours (for example, for an investigation
window longer than 7 days, or user-provided data with more than 14 days of
history), pass `--max_history_hours` with its length, so that
`detect_anomalies.py` uses all of it. If the data turns out to have less history
than you pass, `detect_anomalies.py` warns; run it anyway and pass on the
warning.

Flag                    | Default  | Description
:---------------------- | :------- | :----------
`--data`                | Required | Path to the JSON input file.
`--investigation_hours` | `24`     | Length of the investigation window, in hours.
`--investigation_start` | Not set  | ISO 8601 start of the investigation window.
`--max_history_hours`   | `336`    | Cap on the history length, in hours.
`--confidence_level`    | `0.99`   | Coverage of the expected range, in (0, 1).
`--k`                   | `2`      | Minimum consecutive points above (or below) the expected range.
`--missing_as_zero`     | Not set  | Treat missing points as 0, for `DELTA` counts.
`--interval_seconds`    | Not set  | Time between points, in seconds, for `--missing_as_zero`.
`--start_time`          | Not set  | Start of the fetched range, for `--missing_as_zero`.
`--end_time`            | Not set  | End of the fetched range, for `--missing_as_zero`.

Keep `--confidence_level` and `--k` at their defaults unless the user asks
otherwise. For discrete signals, such as binary probe results, use `--k 1`,
because a single failed point can be a real anomaly.

For metrics that count events, such as request or error counts (fetched as
counts or rates), with metric kind `DELTA` and value type `INT64` or `DOUBLE`,
Cloud Monitoring omits points when the count is 0. Pass `--missing_as_zero` to
treat missing points as 0, and take the other flags from the ListTimeSeries or
PromQL request you fetched with: `--interval_seconds` with the alignment period
(for example, `300` for `"300s"`), and `--start_time` and `--end_time` with the
start and end of its time range. Verify the kind and value type of the metric
type itself (from its metric descriptor), not `convert_time_series.py`'s
`metric_kind`, which is `GAUGE` for data fetched with `ALIGN_RATE`. Do not pass
`--missing_as_zero` for other metrics, such as `GAUGE` or `CUMULATIVE` metrics
or `DISTRIBUTION`-valued metrics like latencies, even when their metric kind is
`DELTA`: there, a missing point means no data. For data that the user provides,
pass it only if the user says that it is a `DELTA` count or that missing points
mean 0, with `--start_time` and `--end_time` if the user gives the time range.

### Choose the Alignment Period

The alignment period is the time between consecutive points in the fetched time
series: Cloud Monitoring averages the raw points in each period into one aligned
point (`alignmentPeriod` in a ListTimeSeries request, or `step` in a PromQL
query). The model forecasts at the same spacing. For data that the user
provides, the spacing is the time between its points.

The model forecasts at most 1,024 points, and its results get less reliable as
the investigation window gets close to that limit: both false and missed
anomalies. Keep the investigation window at about 700 points or fewer. When you
fetch the data, pick the alignment period from the length of the investigation
window:

Investigation window | Alignment period
:------------------- | :---------------
Up to 56 hours       | 5 minutes
Up to 112 hours      | 10 minutes
Up to 168 hours      | 15 minutes
Up to 336 hours      | 30 minutes
Up to 672 hours      | 1 hour
Up to 1,008 hours    | 2 hours

*   Use 5 minutes even if the metric is written more often, such as every
    minute: 24 hours of 1-minute points is 1,440 points, which is too many.
*   If the metric is written less often than the period in the table, use the
    metric's own sampling period.
*   Fetch the history at the same period, in the same request. History and
    investigation window together must stay under 16,000 points; at a 5-minute
    alignment period, that is about 55 days.
*   For an investigation window longer than 1,008 hours, tell the user that it
    is too long to check at once, and suggest a shorter range.
*   If you use a period longer than 5 minutes, tell the user which period you
    used and why (the length of the range), and that each point is an average
    over that period, so spikes much shorter than the period can be hidden.
*   If the user provides the data and its investigation window has more than
    about 700 points, do not resample the data yourself. Run
    `detect_anomalies.py`, and tell the user that the window is longer than the
    model forecasts reliably, so the results can be wrong, with false or missed
    anomalies. Suggest fetching the data again at the period in the table.

### Run the Detector

Run the commands in this section from the directory that contains this
`SKILL.md` file, because the `scripts/` and `.venv` paths are relative to it.

#### Python Dependencies

Before running `scripts/detect_anomalies.py`, install its dependencies in the
`.venv` virtual environment in this directory, which the detection command
activates. A virtual environment is needed because many systems block
`pip install` into the system Python. If `.venv` exists, reuse it. Do not create
a virtual environment anywhere else: `.venv` is shared by all runs, unlike the
per-run files in `<run_dir>`. If `.venv` or `timesfm` is missing, obtain the
user's explicit approval before creating `.venv`, installing packages, or
downloading the TimesFM model checkpoint from Hugging Face on first run (show
the commands below so the user can also run them directly). In non-interactive
sessions where you cannot prompt the user, run the commands directly. The
commands below create `.venv` and install the packages only if they are
missing. They install the CPU-only build of `torch` first; otherwise `pip`
installs the default build, which includes several GB of CUDA libraries that
`detect_anomalies.py` does not use.

Linux and macOS:

```bash
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
python3 -c "import timesfm" || { pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -r scripts/requirements.txt; }
```

Windows (PowerShell):

```powershell
if (-not (Test-Path .venv)) { python -m venv .venv }
.venv\Scripts\python.exe -c "import timesfm"
if ($LASTEXITCODE -ne 0) { .venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu; if ($LASTEXITCODE -eq 0) { .venv\Scripts\python.exe -m pip install -r scripts\requirements.txt } }
```

#### Detection Procedure

1.  **Run `detect_anomalies.py`**: Use the `.venv` environment in the same
    command, because each command may run in a new shell:

    ```bash
    source .venv/bin/activate && python3 scripts/detect_anomalies.py --data <input_file> [--investigation_hours <hours> | --investigation_start <iso_time>] [--max_history_hours <hours>] [--missing_as_zero --interval_seconds <seconds> --start_time <iso_time> --end_time <iso_time>]
    ```

    On Windows (PowerShell), with the same options:

    ```powershell
    .venv\Scripts\python.exe scripts\detect_anomalies.py --data <input_file>
    ```

    *   **Let `detect_anomalies.py` Decide**: Do not scan the data points
        yourself to find or adjust anomalies. Reasoning over thousands of points
        costs many tokens and is less accurate than the model.
    *   **Run Time**: Each run takes about 20 seconds in Cloud Shell. Run
        `detect_anomalies.py` once per time series instead of trying several
        settings. If there is more than one time series, tell the user before
        the first run how many there are and about how long they will take in
        total. The first run also downloads the model checkpoint from Hugging
        Face.
    *   **Expected Warning**: A warning about a missing `HF_TOKEN` can be
        ignored; the model is public.

2.  **Handle Errors**: On failure, `detect_anomalies.py` prints an error to
    stderr and exits with code 1. Fix the cause and run it again:

    *   Too few points: fetch again with `startTime` 14 days or twice the
        window's length before the investigation window, whichever is longer,
        and keep `endTime` and the alignment period. Then pass the window from
        the user's request (for example, `--investigation_hours 2` for the last
        2 hours), and `--max_history_hours` if the fetched history is longer
        than 336 hours; the extra data is only history.
    *   Too few points before `--investigation_start`: fetch more data before
        `--investigation_start`, and pass the same `--investigation_start`
        again. If there is no older data, tell the user, and suggest a later
        start.
    *   Missing package: repeat the Python Dependencies steps.

    Retry at most once per error. If the same error occurs again, stop and
    report the error to the user. If the dependency installation fails, do not
    retry it or install the packages another way, and do not look for or reuse
    packages from other Python environments; stop and report the error to the
    user.

### Report the Results

`detect_anomalies.py` prints a JSON object to stdout with an `anomalies` list
and a `metadata` object. Each anomaly has:

*   **`start`, `end`**: Timestamps of the first and last anomalous points (UTC).
*   **`direction`**: `above` or `below` the expected range.
*   **`peak_sigma`**: The largest distance outside the expected range, in
    standard deviations beyond the range edge (not from the forecast median).
*   **`percentage_change`**: Change of the observed mean from the expected mean.
    It is `null` when the expected mean is close to zero.
*   **`severity`**: `CRITICAL` (at least 5σ or more than 200% change), `HIGH`
    (at least 3σ or more than 100%), `MEDIUM` (at least 2σ or more than 50%),
    otherwise `LOW`. When `percentage_change` is `null`, the absolute change
    stands in for it (for example, going from 0 to 5 counts as 500%).

Start the answer with what was checked, whether or not there are anomalies: the
time series (its metric type and labels, or the file name), the investigation
window (`metadata.investigation_start` to `metadata.investigation_end`), and the
time between points (`metadata.interval_seconds`).

If there are anomalies, report them in a Markdown table with the columns
"Start", "End", "Direction", "Peak Deviation (σ)", "Change (%)", and "Severity",
using the values from `detect_anomalies.py`. Otherwise, state that no anomalies
were found in the investigation window, without a table. Pass on any
`metadata.warnings`, such as a shortened history or gaps in the investigation
window that were not checked. Also, if `metadata.investigation_end` is earlier
than the end of the range you fetched or the user asked about, tell the user
there is no data after that time (without `--end_time`, `detect_anomalies.py`
only sees up to the last point, so it cannot warn about trailing missing data
itself). Do not report anomalies in the history window; `detect_anomalies.py`
does not check those points.

## References

*   [Cloud Monitoring REST API Reference: projects.timeSeries.list](https://docs.cloud.google.com/monitoring/api/ref_v3/rest/v3/projects.timeSeries/list.md)
*   [Cloud Monitoring PromQL Documentation](https://docs.cloud.google.com/monitoring/promql.md)
*   [TimesFM GitHub Repository](https://github.com/google-research/timesfm)
*   [TimesFM 2.5 Model Card](https://huggingface.co/google/timesfm-2.5-200m-pytorch)
