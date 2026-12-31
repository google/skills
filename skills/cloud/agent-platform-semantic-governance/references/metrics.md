# Metrics and the metrics dashboard

`metrics get-summary` aggregates SGP activity from Cloud Monitoring: how many
requests the engine inspected and evaluated, the ALLOW and DENY split, token
use, and latency. `metrics get-dashboard`, `metrics create-dashboard`, and
`metrics delete-dashboard` report on and manage a Cloud Monitoring dashboard of
the same metrics for one region. All four need the Cloud Monitoring API
(`monitoring.googleapis.com`).

## Contents

- [Counts here, content in verdicts](#counts-here-content-in-verdicts): Lines 18-28
- [Summary command](#summary-command): Lines 30-38
- [Read the summary](#read-the-summary): Lines 40-80
- [Cautions](#cautions): Lines 82-96
- [Dashboard](#dashboard): Lines 98-140

## Counts here, content in verdicts

| Question | Command |
| --- | --- |
| "How many denials this week?" | `metrics get-summary` |
| "Why was that request denied?" | `verdicts list` ([verdicts.md](verdicts.md)) |
| "How many tokens is SGP consuming?" | `metrics get-summary` |
| "What did the engine say about it?" | `verdicts list` |

Do not answer a "how many" question by counting verdict-log lines: the log is
for reading decisions, and its output is capped by `--limit`.

## Summary command

```bash
agents-cli sgp metrics get-summary --project={project_id} --region={region}
agents-cli sgp metrics get-summary --project={project_id} --region={region} --since=24h
```

`--since` takes `30m`, `12h`, `7d`, or an RFC 3339 timestamp; the default is
`7d`. Reading the metrics needs `roles/monitoring.viewer` or equivalent.

## Read the summary

```
Inspected:  9 request(s) handed to the engine
Evaluated:  3  (33% of inspected)
    ALLOW   2
    DENY    1
    6 inspected request(s) contained no tool call, so the judge was never invoked.
    deny rate 33%

Tokens:     6,083 (input 5,870, output 213)
            ~2,028 per evaluation -- consumption tracks tool-calling turns, not traffic

Latency (seconds)
  evaluation  n=3     mean=0.70  p50=0.50 p95=0.95 p99=0.99
  request     n=9     mean=1.76  p50=3.00 p95=4.80 p99=4.96
```

**Inspected and evaluated count different things.** The Agent Gateway hands
the engine every model response it intercepts; those are inspected. The engine
evaluates a response only when it contains tool calls; a reply with no tool
call passes through. So evaluated divided by inspected is the tool-call rate,
and a large gap means the agent mostly answers in text. Do not report the gap
as dropped or failed requests.

**Token consumption follows tool-calling turns, not traffic.** Each evaluation's
tokens are mostly input, and the count per evaluation is fairly constant. To
change token consumption, change how often the agent calls tools.

**Latency is in seconds.** Of the latency figures, `n` (the number of
observations) and the mean are exact. The p50, p95, and p99 values are
estimates that the extension interpolates from the metric's histogram
buckets. A percentile is reliable when at least 10 observations lie above
it: n of 20 or more for p50, 200 or more for p95, and 1,000 or more for p99.
When you report latency:

-   State the unit (seconds) and the sample count, for example
    `mean 0.70 s (n=3)`.
-   Treat the mean as the measurement; describe percentiles as estimates.
-   When `n` is below the threshold for a percentile, say that the
    percentile is approximate.

## Cautions

-   **Zero is not the same as no data.** When a metric returns nothing, the
    summary prints a `note:` line instead of `0`. "Never reported" usually
    means that nothing is emitting the metric; "reported zero" means it is
    working and idle. Keep the two apart when summarizing.
-   **An empty window is not an all-clear.** When nothing reached the engine,
    the summary says so. That does not mean requests were allowed. Widen
    `--since` before drawing a conclusion.
-   **Metrics and the verdict log can differ slightly.** They come from
    different pipelines. A small difference over a long window is normal; use
    metrics for counts and the log for content, and do not try to reconcile
    them exactly.
-   **A mean hides the shape.** A week's mean says little about the slowest
    requests, and the percentiles need a large sample (see above).

## Dashboard

`create-dashboard` creates a Cloud Monitoring dashboard of these metrics for
one region, with the id `sgp-quickstart-{region}` and the label
`managed-by: agents-cli-sgp`. It prints the console link.

```bash
# Whether it exists, whether this extension created it, and its version.
agents-cli sgp metrics get-dashboard --project={project_id} --region={region}

# Preview what create-dashboard would create, and create nothing.
agents-cli sgp metrics create-dashboard --project={project_id} --region={region} --plan

# Create. Default display name: "Semantic Governance ({region})".
agents-cli sgp metrics create-dashboard --project={project_id} --region={region}
agents-cli sgp metrics create-dashboard --project={project_id} --region={region} \
    --display-name='SGP us-central1'

# Delete, after the user agrees.
agents-cli sgp metrics delete-dashboard --project={project_id} --region={region} --yes
```

-   `get-dashboard` only reads. When there is no dashboard, it says so, gives
    the `create-dashboard` command, and exits `0`. It exits `1` when it cannot
    read the dashboard or the Cloud Monitoring API is disabled; that does not
    mean there is no dashboard.
-   `create-dashboard` only creates. If the dashboard exists, it changes
    nothing, prints the link, and exits `0`. It has no prompt; it adds a
    dashboard and changes nothing else.
-   `delete-dashboard` deletes the dashboard only if it has the
    `managed-by: agents-cli-sgp` label. If the dashboard is absent or lacks the
    label, it reports that, deletes nothing, and exits `0` without prompting.
    Otherwise it requires `--yes` in an agent session; get the user's approval
    first.
-   When `get-dashboard`, or `assess` under Metrics dashboard, reports an
    older version, run `delete-dashboard`, then `create-dashboard`.
    `delete-dashboard` needs the user's approval: show both commands, ask,
    and add `--yes` only after the user agrees.
-   `teardown` also deletes the dashboard, under the same label rule, unless
    `--preserve-dashboard` is passed.
-   Creating or deleting needs `roles/monitoring.dashboardEditor`. Reading it,
    as `get-dashboard` and `assess` do, needs
    `roles/monitoring.dashboardViewer`.
