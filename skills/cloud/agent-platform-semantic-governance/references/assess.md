# Assess a setup and list governed agents

Two read-only commands answer "is SGP set up correctly?" and "which agents does
it govern?". Neither changes anything or prompts, so both are safe to run
without asking.

## Contents

- [Choose one command](#choose-one-command): Lines 16-32
- [Commands](#commands): Lines 34-60
- [What assess checks](#what-assess-checks): Lines 62-119
- [Read the report](#read-the-report): Lines 121-161
- [Support bundle](#support-bundle): Lines 163-192
- [Find the region](#find-the-region): Lines 194-205

## Choose one command

Run one of these, not both:

-   **Setup health, status, or diagnosis** ("Is SGP healthy?", "Why isn't SGP
    working?", "Tell me about my SGP setup"): run `assess`. It already checks
    the Agent Registry and the policies along with the infrastructure. Run
    `agents list` as well only if the user asks for the per-agent table.
-   **Agent inventory** ("Which agents exist?", "Which are governed?"), a first
    look at whether SGP exists on a project, or a check right after deploying an
    agent: run `agents list`. It reports and always exits `0`. `assess` treats
    every gap as a problem: a missing SGP Engine is a FAIL and the exit code is
    non-zero.

For "why isn't SGP governing my agent?", start with `agents list` to see whether
the agent is on a gateway and has a policy. If the inventory looks right, run
`assess`.

## Commands

```bash
# Setup health: one report; exits non-zero if any check fails.
agents-cli sgp assess --project={project_id} --region={region}

# Only one gateway (default: every gateway in the region).
agents-cli sgp assess --project={project_id} --region={region} --gateway-name={gateway}

# Agent inventory: every agent and the policies that govern it. Always exits 0.
agents-cli sgp agents list --project={project_id} --region={region}

# One agent, by display name or Agent Registry id.
agents-cli sgp agents describe {agent} --project={project_id} --region={region}
```

| Flag | Command | Meaning |
| --- | --- | --- |
| `--project`, `--region` | all | Required. |
| `--gateway-name` | `assess` | Assess one gateway. |
| `--support-bundle [PATH]` | `assess` | Write a support bundle; see [Support bundle](#support-bundle). |
| `--json` | all | JSON output. |
| `--color`, `--no-color` | all | Force or disable colored output. |

`agents list` combines the Agent Registry (what is registered), the reasoning
engines (what is deployed, and which gateway each sends traffic through), and
the policies (what governs what).

## What assess checks

`assess` discovers the live resources, starting from each Agent Gateway, and
checks that they are consistent with each other. It reports resource names but
does not require particular names: a name that differs from the setup default
is reported as INFO and is not a problem. Do not suggest renaming or
recreating a working resource because of its name.

Sections, in report order:

1.  **Google Cloud APIs.** Each required API that is disabled is a FAIL; each
    recommended one is a WARN. Every missing API is listed with the reason it
    is needed and its `gcloud services enable` command; when two or more are
    missing, an INFO line gives one command that enables them all. Give the
    user that one command, and offer to run it once they approve.
    -   Required: `aiplatform`, `agentregistry`, `networkservices`,
        `networksecurity`, `compute`, `dns` (all `.googleapis.com`).
    -   Recommended: `logging` (for `verdicts list`), `monitoring` (for
        `metrics get-summary` and the dashboard), `cloudtrace` (request
        traces), `cloudresourcemanager` (for `setup`, and for the IAM
        roles check), and `run`, `cloudbuild`, `artifactregistry`, `storage`
        (for deploying agents in this project).
2.  **IAM roles.** Whether the service accounts hold the roles that setup
    grants ([setup.md](setup.md#iam-roles-setup-grants)). A missing required
    role is a FAIL and a missing recommended role is a WARN, each with the
    `gcloud projects add-iam-policy-binding` command that grants it. The check
    is a SKIP when the Cloud Resource Manager API is disabled, or when the
    caller cannot read the IAM policy (that needs
    `resourcemanager.projects.getIamPolicy`, for example in
    `roles/iam.securityReviewer`).
3.  **SGP Engine.** It exists, is ACTIVE, and is attached to an Agent Gateway.
4.  **SGP policies.** The policies loaded in the engine (WARN if none), and
    whether each policy's agent exists in the Agent Registry.
5.  **Agents and reasoning engines.** At least one agent is registered, and
    every registry entry backed by a reasoning engine resolves to a live one.
6.  **Each Agent Gateway**, in sections labeled with the gateway name:
    -   It is an egress (`AGENT_TO_ANYWHERE`) gateway.
    -   Its network attachment is registered and `ACCEPT_AUTOMATIC`; the subnet,
        network, and a managed proxy subnet exist in the region.
    -   Firewall rules allow health checks and proxy-to-backend traffic.
    -   DNS peering is registered and targets the same network.
    -   An Agent Registry for this project and region is bound.
    -   The PSC endpoint targets the engine's service attachment, and the
        hostname the authorization extension calls resolves to that endpoint's
        IP. A gateway without a PSC endpoint, private zone, or DNS peering is
        reported as not configured for SGP (INFO), and its SGP checks are
        skipped.
    -   Authorization: a base ALLOW (`REQUEST_AUTHZ`) policy, an allow rule for
        Google APIs, and a CUSTOM `CONTENT_AUTHZ` policy wired to an extension
        whose hostname matches the DNS record, that fails closed
        (`failOpen=false`), and that is scoped so it does not intercept gRPC or
        other non-model traffic.
7.  **Metrics dashboard.** PASS with a link when the region's dashboard exists
    and is current. INFO, with the command to run, when it is missing, when it
    is an older version (run `metrics delete-dashboard`, then
    `metrics create-dashboard`), or when a dashboard with that id was not
    created by the extension. SKIP when the Cloud Monitoring API is disabled.
8.  **Discovery notes.** Reads that failed, with the cause.

## Read the report

| Tag | Meaning |
| --- | --- |
| `[PASS]` | A requirement or consistency check held. |
| `[FAIL]` | A required piece is missing or inconsistent. A `-> fix:` line follows. The exit code becomes `1`. |
| `[WARN]` | A recommended condition is not met. A `-> fix:` line follows. |
| `[INFO]` | A discovered name or value, or a suggestion. |
| `[SKIP]` | The check could not run; the cause is under Discovery notes. |

The last line is `SETUP OK` (exit `0`) or `PROBLEMS FOUND` (exit `1`), with a
count of each tag.

When the correct value follows from other resources, for example a DNS record
that must match the PSC endpoint IP, the `-> fix:` line is the exact command to
run. Show it to the user and get agreement before running it. When the right
answer depends on the user's intent, the fix line says so and gives no command.

Two fix lines start a workflow instead of a single command:

-   `agents-cli sgp setup ...`, for an SGP Engine that is INACTIVE, FAILED, or
    missing, or a region with no Agent Gateway. Follow
    [Plan, confirm, apply](setup.md#plan-confirm-apply): run it with `--plan`,
    show the plan, and add `--yes` only after the user approves.
-   `agents-cli sgp policy create ... --agent=AGENT --name=NAME
    --constraint=TEXT`, when the region has no policies. The capitalized words
    are placeholders; draft the policy with the user as in
    [Create a policy](manage.md#create-a-policy).

For an engine that is PROVISIONING, the fix line says to wait for
provisioning to finish; for one that is DEPROVISIONING, it says to wait and
then run `setup`.
One case gets a suggested command anyway: a CUSTOM authorization policy with no
`when` condition sends all traffic, including gRPC, to the engine and breaks
agent startup, so the report offers a starting condition and notes that a host
filter is an alternative.

A clean report shows that the resources are wired together and that policies
are attached. It does not show that any policy blocks anything: enforcement may
be in dry run ([manage.md](manage.md#dry-run)), and only the verdict log shows
what the engine decided ([verdicts.md](verdicts.md)).

## Support bundle

For a support case, generate a bundle with the report, the structured findings,
the discovered resources (engine, policies, agents, gateways, and the Agent
Registry's MCP servers, endpoints, and bindings),
the versions in use, and the last 7 days of policy rollouts, verdicts, and
metrics:

```bash
agents-cli sgp assess --project={project_id} --region={region} --support-bundle
```

Generating a bundle takes longer than `assess` alone, from about 20 seconds to
a minute or more, because it also reads the last 7 days of logs and metrics.
It prints nothing until it finishes; wait for it, and do not run it again.

Without a path, it writes
`sgp-support-bundle-{project}-{region}-{timestamp}-contains-pii.zip` to the
current directory and prints the path to stderr. `--support-bundle=PATH`
chooses the file name. `--support-bundle=-` prints the bundle as JSON to
stdout, for pasting, and writes no file. If the file cannot be written,
stderr says `Failed to write support bundle` and the exit code is `1`, even
when every check passed; that exit code does not mean `PROBLEMS FOUND`.

The bundle contains personal information and sensitive data: the user's
account email, the text of their policies, the URLs of their MCP servers and
other registered endpoints, and verdict rationales that can quote what their
users asked. Tell the user this when you give them the bundle, and ask them
to treat it appropriately and review it before they share it. Do not upload,
attach, or paste the bundle anywhere yourself; the user decides where it goes.

## Find the region

If the user does not know the region, list the Agent Gateways in a candidate
region (add `-H "x-goog-user-project: {project_id}"` when a separate quota
project is in use):

```bash
curl -s -H "Authorization: Bearer $(gcloud auth application-default print-access-token)" \
  "https://networkservices.googleapis.com/v1/projects/{project_id}/locations/{region}/agentGateways"
```

Repeat for each supported region until one returns gateways.
