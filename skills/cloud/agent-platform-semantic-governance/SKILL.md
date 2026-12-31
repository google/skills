---
name: agent-platform-semantic-governance
metadata:
  version: "1.0.0"
  category: AiAndMachineLearning
  publisher: google
description: >-
  Provisions, inspects, and manages Semantic Governance (SGP) on Agent Gateway
  in Gemini Enterprise Agent Platform through the agents-cli sgp extension: the
  policy engine and its networking, natural-language governance policies, MCP
  server registration, dry-run enforcement, policy verdicts, and usage metrics.
  Use when a user asks to set up or tear down Semantic Governance, to check
  whether it is configured correctly or which agents it governs, to write,
  review, update, or delete a governance policy, to turn dry run on or off, to
  find out why a tool call was blocked or allowed, to count Semantic Governance
  requests, denials, tokens, or latency, or to create or remove its metrics
  dashboard. Don't use for building, deploying, or evaluating agents (use
  google-agents-cli-onboarding), for Agent Gateway security with Model Armor or
  Identity-Aware Proxy (use google-cloud-solution-multi-agent-security), or for
  Agent Gateway 403 egress errors caused by IAM policies (use
  agent-platform-troubleshooting).
---

# Semantic Governance with agents-cli

Semantic Governance is a feature of Gemini Enterprise Agent Platform. A
policy engine evaluates each tool call that an agent's model proposes against
natural-language policies, and allows or denies it. The engine attaches to an
egress Agent Gateway; agents send their model traffic through that gateway.
Overview:
[Semantic Governance](https://docs.cloud.google.com/gemini-enterprise-agent-platform/govern/policies/semantic-governance-overview.md.txt).

The `sgp` extension for `agents-cli` (`agents-cli sgp`) provisions the engine
and its networking, checks the setup, manages policies and MCP servers,
switches dry-run enforcement, and reads verdicts and metrics. The extension and
its output say "SGP" (Semantic Governance Policy) and call the policy engine
the "SGP Engine"; this skill uses the same terms.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Prerequisites

Complete these once per machine and project. Ask the user before installing
software, signing in, or enabling APIs, and end your turn; run the command
only after the user agrees.

1.  Install the Google Cloud CLI, version 581.0.0 or newer:
    [Install the gcloud CLI](https://docs.cloud.google.com/sdk/docs/install-sdk.md.txt).
2.  Install `agents-cli` 1.6.1 or newer, and Python 3.11 or newer as `python3`.
    With `uv` installed, run `uvx google-agents-cli setup` to install it, or
    `uv tool upgrade google-agents-cli` to upgrade an older version; otherwise
    follow [github.com/google/agents-cli](https://github.com/google/agents-cli).
3.  Install the extension:

    ```bash
    agents-cli extension add google/agent-workforce-toolkit#agents-cli-extensions/semantic-governance --global --yes
    ```

4.  Authenticate. The extension uses Application Default Credentials first and
    the active `gcloud` account as a fallback:

    ```bash
    gcloud auth login
    gcloud auth application-default login
    ```

5.  Choose the project. Pass its ID to every `agents-cli sgp` command as
    `--project={project_id}`.

6.  Confirm that the project has an active billing account:
    [Enable billing for a project](https://docs.cloud.google.com/billing/docs/how-to/modify-project.md.txt).
    `setup` checks this and stops if billing is disabled.

7.  Enable the required APIs. `setup` enables them itself, and `assess` reports
    any that are missing, with the reason each one is needed:

    ```bash
    gcloud services enable aiplatform.googleapis.com agentregistry.googleapis.com networkservices.googleapis.com networksecurity.googleapis.com compute.googleapis.com dns.googleapis.com --project={project_id}
    ```

### Region

Semantic Governance is regional, and currently it is offered only in
`us-central1`, `us-east1`, `us-east4`, `us-west1`, `europe-southwest1`,
`europe-west1`, `europe-west4`, and `europe-west8` (see
[Supported locations](https://docs.cloud.google.com/gemini-enterprise-agent-platform/govern/policies/configure-semantic-governance.md.txt)
and [Google Cloud locations](https://cloud.google.com/about/locations)).
Choose one of these regions (default to `us-central1` when the user does not
specify one) and pass it to every `agents-cli sgp` command as
`--region={region}`.

### Cost

`setup` creates billable resources (the SGP Engine, an Agent Gateway, a Private
Service Connect endpoint, and a private Cloud DNS zone), and every policy
evaluation consumes model tokens. Do not quote prices, because they change
and differ by region; point the user to
[Agent Platform pricing](https://cloud.google.com/products/gemini-enterprise-agent-platform/pricing)
and [Google Cloud pricing](https://cloud.google.com/pricing). To remove the
resources, run `teardown` with `--plan` first
([setup.md](references/setup.md#teardown)).

## Route the request

Read the reference for the task before running commands. Each one lists the
commands, flags, and output for its area.

| User goal                                                                                     | Reference                                     | Commands                                                                                                               |
|-----------------------------------------------------------------------------------------------|-----------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| Provision SGP on a project, or remove it; attach or detach an agent's gateway                 | [setup.md](references/setup.md)               | `setup`, `teardown`                                                                                                    |
| Check whether SGP is set up correctly, find a broken link, list agents and which are governed | [assess.md](references/assess.md)             | `assess`, `agents list`, `agents describe`                                                                             |
| Create, read, review, update, or delete a policy; who changed a policy, and when              | [manage.md](references/manage.md)             | `policy create`, `policy list`, `policy describe`, `policy review`, `policy update`, `policy delete`, `policy history` |
| Register, list, export, or unregister an MCP server                                           | [manage.md](references/manage.md#mcp-servers) | `mcp register`, `mcp list`, `mcp get-toolspec`, `mcp unregister`                                                       |
| Turn dry run on or off, or check whether enforcement is on                                    | [manage.md](references/manage.md#dry-run)     | `dryrun status`, `dryrun enable`, `dryrun disable`                                                                     |
| A policy request fails on a resource name, or a request is built by hand                      | [resource-ids.md](references/resource-ids.md) | none                                                                                                                   |
| Why a request was blocked or allowed; whether a policy fired                                  | [verdicts.md](references/verdicts.md)         | `verdicts list`, `verdicts timeline`                                                                                   |
| How much traffic, how many denials, token consumption, latency; the metrics dashboard         | [metrics.md](references/metrics.md)           | `metrics get-summary`, `metrics get-dashboard`, `metrics create-dashboard`, `metrics delete-dashboard`                 |

All commands start with `agents-cli sgp`, for example
`agents-cli sgp policy list --project={project_id} --region={region}`.

## Rules for every command

-   **Run `agents-cli sgp` commands directly.** Do not run `which agents-cli`,
    `agents-cli extension list`, or read the extension's source first; the
    error handling below covers a missing installation.
-   **Do not run `-h` to discover commands.** The references document every
    command and flag of the extension; run `agents-cli sgp` with the syntax
    they give. A command that is not in them is not supported by this skill.
-   **Pass `--project` and `--region` on every command** (except
    `mcp get-toolspec --url`), **and say which region you used** when the user
    did not give one. SGP resources are regional, so
    "no agents" or "no policies" in one region says nothing about another.
    The `verdicts` commands also require `--region`, but they read the whole
    project's verdicts whatever region you pass. Tell the user this only when
    the project has Semantic Governance in more than one region.
-   **Get the user's approval in chat before any command that changes
    resources.** A request to make a change, such as "tear down SGP" or
    "remove this MCP server", is not approval; approval is the user's answer
    after they have seen the plan or the draft. These commands prompt in a
    terminal and, in an agent session, fail without `--yes`: `setup`,
    `teardown`, `policy delete`, `mcp register`
    (when it updates or replaces a server), `mcp unregister`, `dryrun enable`,
    `dryrun disable`, and `metrics delete-dashboard`. `policy create` and
    `policy update` have no prompt and write immediately, and neither does
    `mcp register` for a new server, so show the draft and get approval before
    running them. `metrics create-dashboard` only adds a dashboard; run it when
    the user asks for one. Show what will change, ask in plain text,
    and end your turn; run with `--yes` only after the user approves. Do not ask
    through a question or multiple-choice tool, because some interfaces hide
    the text that accompanies it, and the user would not see the plan. One
    exception: an explicit request to turn dry run on or off is itself the
    approval; state the region-wide effect and run it
    ([manage.md](references/manage.md#dry-run)). This applies when you answer
    a question too: when the answer includes a command that changes
    resources, including a `gcloud` command from a fix line, give the command
    and offer to run it once the user approves, rather than leaving it to the
    user. When a sequence of steps includes such commands, mark the approval
    in the sequence. With `--json` and without
    `--yes`, these commands never prompt: they print `"status":
    "CONFIRMATION_REQUIRED"` on stdout and exit `1`. That means the user has
    not approved yet; ask, and do not add `--yes` until they do.
-   **Add `--json` when you parse the output** rather than show it to the user.
    A command that fails exits `1`. With `--json`, stdout holds
    `{"status": "ERROR", "error": "..."}`; without it, the error is on
    stderr.

## Errors from agents-cli

| Error | Action |
| --- | --- |
| `Not authenticated to Google Cloud`, or `HTTP 401` / `HTTP 403` | Stop. Report the error, including the `Caller` and `Quota project` lines if shown, and ask the user to run `gcloud auth login --update-adc` or to fix the missing permission. Do not read extension source files or probe environment variables. |
| `Error: No such command 'sgp'` | `agents-cli` is installed without the extension. Give the user the install command in [Prerequisites](#prerequisites), ask, and end your turn; install only after the user agrees. |
| `agents-cli: command not found` (exit code 127) | Check `~/.local/bin/agents-cli`. If it exists, run it by that path and tell the user to add `~/.local/bin` to `PATH`. If not, tell the user to install `agents-cli` (step 2). |
| Exit code 2 with a Python version message | The `python3` on `PATH` is older than 3.11. Tell the user. |

## How the pieces relate

-   Agents and the SGP Engine each attach to the Agent Gateway independently.
    There is no direct binding between an agent and the engine; the gateway
    sends each model response to the engine through an authorization
    extension.
-   One SGP Engine serves a project and region. Dry run is a property of the
    engine's attachment to the gateway, so enabling it suspends enforcement of
    every policy in that region.
-   `assess`, `agents list`, and `policy review` read configuration. They can
    show that an agent is governed, not that a policy fired. Only
    `verdicts list` and `verdicts timeline` show what the engine decided about
    real requests, and only `metrics get-summary` counts all of those
    decisions.

## Gotchas that span workflows

-   **An empty result is not an all-clear.** No verdicts or no metrics in a
    window means that the engine evaluated nothing in that window, not that it
    allowed everything. Traffic is sparse on most projects, so widen `--since`
    before drawing a conclusion.
-   **Counts come from metrics, content from verdicts.** Answer "how many" with
    `metrics get-summary`. `verdicts list` is capped by `--limit`, so counting
    its lines gives a wrong total.
-   **"Why wasn't that blocked?" has a fixed order.** Run `dryrun status` first;
    in dry run, a DENY is logged but does not block. Then run
    `verdicts list --since=1h` to see whether the engine evaluated the request
    and what it decided. If there is no verdict, run `assess` to find the broken
    link. Details are in [verdicts.md](references/verdicts.md#why-wasnt-that-blocked).
-   **A new setup has no agents.** After `setup`, `assess` reports a FAIL under
    Agents until an agent is deployed through the gateway. That is expected; see
    [setup.md](references/setup.md#after-setup).
-   **Single-quote policy text.** In double quotes the shell expands `$250` to
    `50`, and the policy stores the wrong number without an error. See
    [manage.md](references/manage.md#quote-the-constraint).
