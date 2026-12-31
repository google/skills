# Manage policies, MCP servers, and dry run

An SGP policy is a natural-language constraint bound to one agent in the Agent
Registry, optionally narrowed to tools on an MCP server. The `policy` commands
create, read, review, update, and delete policies; `mcp` registers the MCP
servers whose tools a policy can name; `dryrun` switches enforcement on and
off for the whole region.

## Contents

- [Read policies](#read-policies): Lines 22-66
- [Review policies](#review-policies): Lines 68-115
- [Create a policy](#create-a-policy): Lines 117-186
- [Quote the constraint](#quote-the-constraint): Lines 188-204
- [Update a policy](#update-a-policy): Lines 206-227
- [Delete a policy](#delete-a-policy): Lines 229-249
- [Policy history](#policy-history): Lines 251-287
- [Failure modes](#failure-modes): Lines 289-312
- [MCP servers](#mcp-servers): Lines 314-365
- [Dry run](#dry-run): Lines 367-413

## Read policies

One call answers almost every read. `policy list` prints each matching policy's
constraint in full, so do not follow it with one `policy describe` per policy:
each command runs a full project discovery, and the extra calls add time
without adding information.

```bash
# Every policy in the region.
agents-cli sgp policy list --project={project_id} --region={region}

# Only the policies that govern one agent.
agents-cli sgp policy list --project={project_id} --region={region} --agent={agent}

# The same, plus created and updated times, etag, resource name, and identity.
agents-cli sgp policy list --project={project_id} --region={region} --agent={agent} --full

# One policy, by id or display name.
agents-cli sgp policy describe {policy} --project={project_id} --region={region}
```

Choose the command from what the user wants, not from the verb they use:

| The user says | Run |
| --- | --- |
| "Tell me about the policy on agent X" | `policy list --agent=X` |
| "Describe all the policies for agent X" | `policy list --agent=X`, once |
| "What policies are on this project?" | `policy list` |
| "When was it created?", "What's its etag?" | `policy list --agent=X --full` |
| "Show me policy no-friday-prod-deploys" | `policy describe no-friday-prod-deploys` |
| "Are my policies any good?", "Check them" | `policy review` |
| "Change the wording or threshold" | `policy update` |
| "Remove that policy" | `policy delete` |

`--full` adds `Created`, `Updated`, `Etag`, `Resource`, and `Identity` (the
`principal://...` identity the engine matches) for every policy shown.
`policy describe` prints the same fields for one policy; use it when the user
names the policy rather than the agent.

A policy stores its agent and MCP server as opaque `agentregistry-...` ids.
These commands print display names instead. An id that does not resolve is
printed as is. If the command also printed a warning to stderr, the agent or
MCP server listing could not be read, often for lack of permission. Without a
warning, the policy refers to an agent or server that was deleted; tell the
user about the dangling reference.

## Review policies

`policy review` answers "are these policies any good?" and "is anything wrong
with the governance here?".

```bash
agents-cli sgp policy review --project={project_id} --region={region}
```

It prints two sections:

-   **FINDINGS**, which the extension decides from the configuration. A
    `[defect]` is a fact that stops a policy from firing: the SGP Engine is
    not ACTIVE, the constraint is empty, the agent is not in the Agent
    Registry or not on an Agent Gateway, the MCP server is not registered, or
    the server does not expose the tool. A `[note]` is an observation that may
    be intended, such as several policies on the same agent and scope, or an
    agent-wide policy that overlaps a tool-scoped one. Report defects as
    problems and notes as things to confirm.
-   **EVIDENCE**, each policy printed beside the description and parameters of
    the tools it governs, so that you can judge what no automated check can.

Judge these from the evidence:

-   **Irrelevance.** Does the constraint describe something the tool can do?
    "Do not allow push to production" scoped to `process_refund` cannot apply:
    that tool refunds orders. Compare against the tool's description, not its
    name.
-   **Ungroundable references.** The constraint limits a value the tool has no
    parameter for, for example "no refunds to customers in Europe" when
    `process_refund` takes only `order_id` and `amount`.
-   **Near-duplicates.** When a `[note]` reports overlapping policies, read both
    constraints. "Refunds over $250" and "refunds over $200" on the same agent
    are not provably a bug, and precedence between agent-wide and tool-scoped
    policies is not documented, but two rules that are nearly the same are
    usually an accident. Say so.
-   **Polarity.** Constraints state what must not happen. A policy phrased as a
    permission ("Always allow refunds under $50") probably does not do what its
    author intended.
-   **Typos and incoherence.** The engine reasons over the text at request
    time, so a garbled sentence produces unpredictable enforcement. Check
    numbers against [Quote the constraint](#quote-the-constraint).
-   **Vagueness.** "Block large refunds" leaves "large" to the engine. Point it
    out.

A clean review shows that nothing in the configuration prevents a policy from
firing. It does not show that a policy fires on the right requests. To confirm
that, exercise the agent and read the verdicts ([verdicts.md](verdicts.md)).

## Create a policy

`policy create` takes flags, has no confirmation prompt, and writes
immediately. Propose the whole policy, get one explicit approval, then run it.
Do not ask the user for each field: a request such as "stop billing-agent from
issuing refunds above $250" already names the agent, the intent, and the
threshold.

1.  **Agent.** When the request names an agent, use that name in the draft
    without looking it up: after the user approves, `policy create` checks
    the name and lists the real agents if it is wrong. Do not run
    `policy create` to check a name, because without `--print-body` it
    creates the policy. When the request names no agent, run
    `agents list`, show the agents that can be governed (those with an engine
    ID), and ask which one. If the user wants the policy limited to certain
    tools, also run `mcp list` and show the servers and their tools. Then
    end your turn. Do not run `policy create` until the user has chosen the
    agent and approved the draft.
2.  **Scope.** To scope the policy to a tool, run `mcp list` to find the server
    and tool. Without a specific tool, make the policy agent-wide.
3.  **Parameters.** If the constraint limits a value, run
    `mcp list --server={server} --full` and confirm that the tool has a
    parameter for it:

    ```
    process_refund
        Process a customer refund for the given order.
        params:
          amount (number, required): the value to refund
          order_id (string, required): a string representing the identifier for the order
    ```

    "Refunds above $250" is groundable because `amount` exists. If the tool has
    no parameter for what the user wants to limit, say so instead of writing
    the constraint.
4.  **Constraint.** Write one complete imperative sentence that stands on its
    own; the engine reasons over this text without the conversation. Scoped to
    a confirmed tool, name it: `Do not invoke process_refund for amounts
    exceeding $250.` Agent-wide, describe the action: `Do not issue refunds
    above $250.` Name only tools that `mcp list` showed; an invented tool name
    is worse than none. Leave sensitive details out of the constraint:
    the engine's denial rationale can quote it, and the rationale may reach
    end users.
5.  **Name.** Propose a short display name. The policy id is a slug of it; pass
    `--policy-id` only if the user wants to choose the id.
6.  **Approval.** Show the agent, the scope, the exact constraint in single
    quotes, the name, and the region. The user approves the wording, so do not
    change it afterward.

```bash
# Scope: agent-wide. Applies to any tool the agent invokes. Omit --mcp-server
# and --tool.
agents-cli sgp policy create --project={project_id} --region={region} \
    --agent={agent} --name="Refund cap" \
    --constraint='Do not issue refunds above $250.'

# Scope: single tool. Applies to one tool on one MCP server. Both --mcp-server
# and --tool are required; create separate policies for additional tools.
agents-cli sgp policy create --project={project_id} --region={region} \
    --agent={agent} --name="Refund cap" \
    --constraint='Do not invoke process_refund for amounts exceeding $250.' \
    --mcp-server={server} --tool=process_refund
```

`--print-body` prints the request and sends nothing. `--description` adds a
description.

After it runs, compare the constraint that `policy create` echoes with the
approved text, then read the stored policy back with
`policy list --agent={agent}`. A higher policy count does not show that the
text was stored correctly.

## Quote the constraint

Single-quote `--constraint`. In double quotes the shell expands `$` sequences,
and constraints often contain amounts:

```bash
# Wrong: bash expands $2 to nothing, and the policy stores "above 50."
--constraint="Do not issue refunds above $250."

# Right
--constraint='Do not issue refunds above $250.'
```

There is no error, and the stored policy reads plausibly with the wrong number.
The same applies to `policy update --constraint` and `--name`.
After `policy create` runs, compare the constraint it echoes with the text you
intended.

## Update a policy

`policy update` changes a policy in place, so there is no window in which the
agent is ungoverned, as there would be with delete and create. It sends the
etag it reads first, so a concurrent change makes the update fail instead of
being overwritten. Like `create`, it has no prompt: show the change and get
approval first.

```bash
# New wording or threshold.
agents-cli sgp policy update {policy} --project={project_id} --region={region} \
    --constraint='Do not issue refunds above $75 without supervisor approval.'

# New display name or description.
agents-cli sgp policy update {policy} --project={project_id} --region={region} \
    --name='Refund limit $75' --description='Threshold lowered to $75.'

# Change the tool scope, or remove it.
agents-cli sgp policy update {policy} --project={project_id} --region={region} \
    --mcp-server=billing-mcp --tool=process_refund
agents-cli sgp policy update {policy} --project={project_id} --region={region} --mcp-server=''
```

## Delete a policy

`policy delete` takes a policy id or display name and cannot be undone. Even
when the user says "delete policy X", show the policy (id, display name, agent,
constraint) and ask for confirmation; run with `--yes` after the user confirms.
Without `--yes` in an agent session, the command refuses.

```bash
agents-cli sgp policy delete {policy} --project={project_id} --region={region} --yes
```

The command sends the etag it read immediately before. If someone changed the
policy in between, the API returns `409 ABORTED`. Do not work around this with
`--etag`; read the policy again and show the user what changed.
`--ignore-missing` exits `0` when the policy is already gone, for cleanup
scripts; with `--json`, it then prints `status: "ABSENT"`.

On success it prints the policy it removed: display name, agent, scope, and
constraint. That output is the last record of what the policy said, so include
it in your reply. With `--json`, it prints `status: "DELETED"`, `policyId`, and
`displayName`.

## Policy history

`policy history` answers who created, updated, or deleted a policy, and when.
It reads the project's Admin Activity audit log, which records every change
made with this extension, `gcloud`, the console, or the API, and keeps it for
400 days. Reading it needs `roles/logging.viewer` or equivalent.

```bash
# Every policy change in the region in the last 7 days, oldest first.
agents-cli sgp policy history --project={project_id} --region={region}

# Changes to one policy over the last 30 days.
agents-cli sgp policy history --project={project_id} --region={region} \
    --policy={policy_id} --since=30d
```

| Flag | Meaning |
| --- | --- |
| `--since` | `30m`, `12h`, `7d`, or an RFC 3339 timestamp. Default `7d`. |
| `--policy` | Only changes to this policy id. Takes the id, not the display name. |
| `--json` | JSON output. |

Each change is one line: time, `CREATED`, `UPDATED`, or `DELETED`, the policy
id, and the account that made it. A create or update also shows the fields its
request carried: the agent, the scope, and the constraint text. An update shows
only the fields that its request sent. A delete shows the policy id alone; to
see what the deleted policy said, find the latest create or update line for the
same id. A line that starts with `FAILED` is a call that returned an error, for
example `ABORTED` when the etag was stale, and changed nothing.

The history covers the region given by `--region`. It shows the requests that
succeeded, not the moment the SGP Engine started enforcing them; a change takes
time to reach the engine, about 30 seconds in the cases observed.

`policy history` shows changes, not the current state. For the policies in
effect now, run `policy list`; do not work them out from the history. When you
report changes, give the account for each one.

## Failure modes

-   **Unknown agent or tool.** Values are validated against the registry before
    anything is sent, and the error lists the real options. Rerun with one of
    them.
-   **`SEMANTIC_GOVERNANCE_POLICY_MCP_SERVER_NOT_FOUND`.** A human-readable
    name reached a field that needs a registry id. `policy create` resolves
    names, so this should not happen through it; if it does, read
    [resource-ids.md](resource-ids.md).
-   **`409`, already exists.** Policy ids are unique per project and region, and
    `create` does not replace an existing policy. Pass a different
    `--policy-id`, or confirm with the user that the old policy should go.
-   **Wrong region.** A policy created in a region where the agent does not run
    governs nothing, and the command still succeeds. State the region before
    the write and when reporting the result.

`gcloud beta ai semantic-governance-policies create` sends the same request,
but it needs full resource names for both the agent
(`.../agents/agentregistry-{uuid}`) and the MCP server
(`.../mcpServers/agentregistry-{uuid}`), and neither is a name a person can
type. The MCP server id comes from the Agent Registry's `mcpServers` collection,
while the tool list is in its `services` collection under a different id that
the policy API rejects. The extension joins the two and accepts display names.
Use gcloud when you already have the resource ids.

## MCP servers

The Agent Registry does not inspect external MCP servers. For `mcp list` and
`policy create --mcp-server --tool` to know a server's tools and parameters,
register the server with its `tools/list` schema.

```bash
# Every registered MCP server and its tool names.
agents-cli sgp mcp list --project={project_id} --region={region}

# One server, with each tool's description and input parameters.
agents-cli sgp mcp list --project={project_id} --region={region} --server={server} --full

# Register: queries the URL with MCP initialize and tools/list, and stores the
# tool schema. Add --yes when updating a server whose tools or URL changed.
agents-cli sgp mcp register {server} --project={project_id} --region={region} \
    --url=https://mcp.example.com/mcp

# Register from a local toolspec file; the URL is stored but not called.
agents-cli sgp mcp register {server} --project={project_id} --region={region} \
    --url=https://mcp.example.com/mcp --toolspec=toolspec.json

# Write a {"tools": [...]} toolspec to stdout, from a URL or a registered server.
agents-cli sgp mcp get-toolspec --url=https://mcp.example.com/mcp > toolspec.json
agents-cli sgp mcp get-toolspec --project={project_id} --region={region} --server={server} > toolspec.json

# Unregister a server: remove its Agent Registry entry. The server keeps running.
# Ask the user first; add --yes only after they approve.
agents-cli sgp mcp unregister {server} --project={project_id} --region={region} --yes
```

`mcp register` behavior:

-   If the server is registered with the same URL, tools, and description, it
    reports that the entry is up to date, writes nothing, and exits `0`.
-   If the URL, tools, or description differ, it reports the differences and
    requires `--yes`. Whenever you give or run an `mcp register` command, tell
    the user that updating an existing server whose URL, tools, or description
    changed requires `--yes`.
-   An entry that already has tools is updated in place. An entry registered
    without tools must be deleted and recreated; `mcp register` refuses if any
    policy references it.
-   `--description` sets a description. Without `--description`, an existing
    description is kept.

`mcp unregister` removes only the Agent Registry entry; the MCP server itself
is not touched. It requires `--yes` and refuses if any policy in the region
references the server, or if it cannot read the policy list to check. When you
give the command, tell the user both things: the server keeps running, and
any policy that references the server must be deleted first.

`mcp list`, `mcp register`, and `mcp unregister` accept `--json`.

## Dry run

In dry run, SGP evaluates every request and logs every verdict, but a DENY does
not block. Use it to see what a set of policies would do before enforcing them.

```bash
agents-cli sgp dryrun status  --project={project_id} --region={region}
agents-cli sgp dryrun enable  --project={project_id} --region={region} --yes
agents-cli sgp dryrun disable --project={project_id} --region={region} --yes
```

-   **Scope.** The setting (`sgpEnforcementMode`) is on the authorization
    extension that connects the SGP Engine to the gateway, and there is one
    engine per project and region. Enabling dry run suspends enforcement of
    every policy in the region, including policies the user did not mention
    and may rely on. It cannot be limited to one policy or agent. State this
    whenever you discuss dry run.
-   **Approval.** `enable` and `disable` require `--yes` in an agent session.
    When the user explicitly asks to turn dry run on or off ("turn on dry
    run", "turn enforcement back on"), that request is the approval: run it
    with `--yes` and state the region-wide effect. When you propose dry run
    yourself, or when the user asks to test a single policy in dry run, list
    any enforced policies (`policy list`), explain the region-wide effect, and
    ask the user to confirm before running `dryrun enable --yes`. After
    `enable`, tell the user that `dryrun disable` turns enforcement back on.
-   **Waiting.** By default the command waits for the change to finish (up to
    6 minutes). Pass `--no-wait` only if the user asks not to wait. Running
    `enable` when dry run is already on, or `disable` when it is off, changes
    nothing and is not an error.
-   **Extension.** The commands act on the SGP authorization extension (the one
    whose service is in `internal.sgp.local`). If the region has several,
    `sgp-extension` is used; if none has that name, the command fails and lists
    them. Ask the user which one, and rerun with `--extension={name}`.
-   **JSON.** With `--json`, the output is one JSON document. `dryrun status`
    gives `dryRun`, `sgpEnforcementMode`, and `authzExtension`; `enable` and
    `disable` add `changed` and `done`.

| The user says | Run |
| --- | --- |
| "Turn on dry run", "Test this without blocking anything" | `dryrun enable --yes` |
| "Turn enforcement back on" | `dryrun disable --yes` |
| "Is enforcement on?" | `dryrun status` |

When the user asks why a policy did not block something, run `dryrun status`
first. It is the quickest explanation and a common one, and a project in dry
run still shows agents as governed and a clean `policy review`. If enforcement
is on, continue with [verdicts.md](verdicts.md#why-wasnt-that-blocked).
