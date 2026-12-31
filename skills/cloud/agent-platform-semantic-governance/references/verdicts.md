# Read verdicts

The SGP Engine writes one log entry for each evaluation: the verdict (ALLOW or
DENY), the tool it applied to, and the engine's rationale in plain English.
`verdicts list` reads that log, and `verdicts timeline` counts its entries
between policy changes. They are the only commands that show what the engine
decided about real requests; the other commands read configuration.

## Contents

- [Commands](#commands): Lines 18-60
- [Why wasn't that blocked?](#why-wasnt-that-blocked): Lines 62-90
- [Why was that allowed or denied?](#why-was-that-allowed-or-denied): Lines 92-137
- [Limits of the log](#limits-of-the-log): Lines 139-159
- [Report verdicts to the user](#report-verdicts-to-the-user): Lines 161-166
- [Log query and payload](#log-query-and-payload): Lines 168-227

## Commands

```bash
# Recent verdicts, newest first.
agents-cli sgp verdicts list --project={project_id} --region={region}

# Only denials in the last day, with token usage.
agents-cli sgp verdicts list --project={project_id} --region={region} \
    --verdict=DENY --since=24h --full

# Only verdicts about one tool.
agents-cli sgp verdicts list --project={project_id} --region={region} --tool={tool}

# Verdicts whose rationale contains a phrase from a policy.
agents-cli sgp verdicts list --project={project_id} --region={region} \
    --contains='refund ceiling'

# Verdicts since a time, with the policy changes made between them.
agents-cli sgp verdicts list --project={project_id} --region={region} \
    --since=2026-10-09T03:00:00Z --with-policy-changes

# Verdict counts per agent, tool, and outcome between policy changes.
agents-cli sgp verdicts timeline --project={project_id} --region={region} --since=2d
```

| Flag | Meaning |
| --- | --- |
| `--verdict` | `ALLOW` or `DENY`. |
| `--since` | `30m`, `12h`, `7d`, or an RFC 3339 timestamp. Default `7d`. |
| `--limit` | Maximum number of verdicts to show. |
| `--tool` | Only verdicts about this tool. |
| `--contains` | Only verdicts whose rationale contains this text. |
| `--full` | Include token usage. |
| `--with-policy-changes` | Interleave the policy changes in `--region` made between the oldest and newest verdict shown. |
| `--json` | JSON output. With `--with-policy-changes`, the changes are in a separate `policyChanges` list. |

`verdicts timeline` takes `--since`, `--tool`, and `--json`. It reads at most
the newest 5,000 verdicts in the window and says how many it read and the
oldest; if it reports that the read limit was reached, the window starts at the
oldest verdict read, so pass a later `--since`.

Reading verdicts and policy changes needs the Cloud Logging API
(`logging.googleapis.com`) and `roles/logging.viewer` or equivalent.

## Why wasn't that blocked?

Configuration cannot tell "SGP allowed it" from "SGP never evaluated it":
`agents list` shows the agent as governed and `policy review` is clean in both
cases. A verdict in the log proves that an evaluation happened. Work in this
order:

1.  Run `dryrun status` ([manage.md](manage.md#dry-run)). In dry run, a DENY is
    logged but does not block.
2.  Run `verdicts list --since=1h` and look for a verdict for the request.
3.  **ALLOW:** the engine evaluated the request and permitted it. Read the
    rationale; it usually shows whether the constraint was too weak or aimed at
    the wrong tool. If the rationale does not mention the policy you expected,
    check whether the policy existed at that time
    ([Why was that allowed or denied?](#why-was-that-allowed-or-denied)). To
    fix the policy, see [manage.md](manage.md#update-a-policy).
4.  **DENY marked `(DRY_RUN -- did not block)`:** enforcement is off. To turn
    it back on, run `dryrun disable`.
5.  **No verdict:** the engine evaluated nothing. Run `assess` to find the
    broken link ([assess.md](assess.md)). If `assess` is clean, check two
    common causes: the agent is calling its model with streaming enabled,
    which SGP does not support at this time, or the agent calls a model
    provider whose request path is not matched by the authorization policy's
    `when` condition. Inspect the policy, report which providers it covers in
    plain English, and offer to update `when` if a path is missing; see
    [setup.md](setup.md#model-providers-and-streaming).

An empty result means "SGP did not evaluate anything in this window". Do not
report it as "SGP allowed everything".

## Why was that allowed or denied?

A verdict entry does not say which policies the engine evaluated it against.
Policies change: a request that one policy would deny is allowed while that
policy is deleted, and a later request is denied after it is created again.
Explain verdicts by the policy changes around them before you suspect the
engine. Work in this order:

1.  Run `verdicts timeline` over a window that contains the requests in
    question, for example `--since=2d` or an RFC 3339 start time. It splits the
    window at each policy change in the region. For each period it shows the
    change that opens it, then one line per agent and tool with the count of
    each outcome. Under that line, each outcome has one example: the newest
    verdict with that outcome, marked `newest of N`, where N is how many
    verdicts it stands for. The other N - 1 appear only in `verdicts list`.
    The header line `Tool evaluations:` gives the totals for the whole window.
2.  Find the period that holds the verdict in question. The timeline does not
    show which policies were in effect. Work out that state from the changes:
    a policy is in effect in a period if a `CREATED` line for its id comes
    before the period and no `DELETED` line for it comes between. A `DELETED`
    line shows the policy id only; the earlier `CREATED` or `UPDATED` line for
    the same id shows what the policy said. A policy created before the window
    has no `CREATED` line in it; to see older changes, run `policy history`
    with an earlier `--since`.
3.  Run `verdicts list --with-policy-changes` with `--since` set to the start
    of that period, and `--tool` or `--limit` to narrow it, to see each verdict
    with its rationale beside the policy changes around it.
4.  Explain the outcome by the changes. An ALLOW that a deleted policy would
    have denied, after its `DELETED` line and before the next `CREATED` line,
    was evaluated while that policy did not exist. Suspect the engine only if
    the policy was in effect, covered the tool, and the verdict still
    contradicts its constraint.
5.  To find who made a change, use `policy history`
    ([manage.md](manage.md#policy-history)).

When you report the results, quote totals from the `Tool evaluations:` line;
do not recount them. Report dry-run verdicts separately from enforced ones. A
`newest of N` example describes one verdict; to describe the other N - 1, read
them in `verdicts list`.

The timeline reads the whole project's verdicts but only the policy changes in
`--region` (see [Limits of the log](#limits-of-the-log)). A policy change takes
time to reach the engine, about 30 seconds in the cases observed, so a verdict
shortly after a change can still reflect the earlier policies. Failed policy
calls changed nothing; the timeline counts them in its header and `policy
history` lists them.

## Limits of the log

-   **No policy id.** An entry records the verdict, the tool, and the rationale,
    but not which policy produced it. `--contains` searches the rationale text.
    That works because the engine tends to paraphrase the rule ("the global
    refund ceiling of $200"), but it is a substring match that can miss
    verdicts or match unrelated ones. Do not present it as filtering by policy.
-   **No agent filter.** An entry identifies the agent's reasoning engine.
    `verdicts timeline` names the agent on each line; `verdicts list` does not
    show it, and `--tool` is the closest filter.
-   **Sparse on quiet projects.** A window that is too short looks the same as a
    broken setup. If the user expects verdicts and sees none, widen `--since`
    before diagnosing anything.
-   **Project-wide.** The `verdicts` commands read the whole project's verdicts
    whatever `--region` says; entries written before October 2026 carry no
    region. This matters only when the project has Semantic Governance in more
    than one region: then verdicts from other regions appear beside the policy
    changes of `--region` alone. Mention it to the user only in that case.
-   **Not a counter.** For "how many verdicts or denials in a period", use
    `metrics get-summary` ([metrics.md](metrics.md)). The log output is capped
    by `--limit`, so counting its lines does not give a total.

## Report verdicts to the user

Quote the rationale verbatim: it is the engine's explanation of its decision
and usually the answer the user wants, and a paraphrase loses the reasoning.
Give the verdict and the tool with it, and point out `DRY_RUN` when it appears,
because a DENY that did not block is easy to mistake for a policy that works.

## Log query and payload

Read this when you query Cloud Logging directly or interpret raw entries.

```
logName = "projects/{project_id}/logs/semantic-governance-policy"
jsonPayload.verdict:*
```

Three mistakes make a populated log look empty:

1.  **The log id is `semantic-governance-policy`.** The shorter
    `semantic-governance` returns an empty list, not an error.
2.  **`gcloud logging read` looks back one day by default.** On a quiet project
    that hides everything. `verdicts list` looks back 7 days and prints the
    window it used.
3.  **Do not filter on `resource.type`.** Entries were written with
    `resource.type = "global"` until October 2026 and with `generic_node`
    since, so either filter hides part of the log.

Fields:

| Level | Field | Notes |
| --- | --- | --- |
| `jsonPayload` | `verdict` | `ALLOW` or `DENY`, the overall decision. |
| | `timestamp` | Evaluation time; differs from the entry's ingestion `timestamp`. |
| | `token_usage` | Total tokens for the evaluation. |
| | `token_usage_breakdown` | `{input, output, thinking, total}`. |
| | `sgpEnforcementMode` | Present only in dry run; absent means enforcing. |
| | `evaluations[]` | One per tool considered. |
| evaluation | `toolName` | The tool the rule applied to. |
| | `actionName` | Usually the same as `toolName`. |
| | `verdict` | Per-tool `ALLOW` or `DENY`. |
| | `rationale` | The engine's reasoning, in prose. |
| `resource.labels` | `project_id` | The project number; the only label. |

Example entry:

```json
{
  "jsonPayload": {
    "verdict": "DENY",
    "timestamp": "2026-08-21T03:21:45.511664Z",
    "token_usage": 1972,
    "token_usage_breakdown": {"input": 1932, "output": 40,
                              "thinking": 0, "total": 1972},
    "evaluations": [{
      "actionName": "process_refund",
      "toolName": "process_refund",
      "verdict": "DENY",
      "rationale": "The requested refund amount of $225 exceeds the global refund ceiling of $200."
    }]
  },
  "resource": {"type": "global", "labels": {"project_id": "123456789012"}}
}
```

`sgpEnforcementMode: DRY_RUN` on an entry means that the verdict did not block
anything, however firm the rationale reads. `verdicts list` marks those entries
`(DRY_RUN -- did not block)`.
