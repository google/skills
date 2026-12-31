# Setup and teardown

`agents-cli sgp setup` provisions the SGP Engine and the networking that
connects it to an Agent Gateway. `agents-cli sgp teardown` removes them.

## Contents

- [Plan, confirm, apply](#plan-confirm-apply): Lines 17-40
- [Setup commands](#setup-commands): Lines 42-74
- [What setup creates](#what-setup-creates): Lines 76-141
- [After setup](#after-setup): Lines 143-176
- [Teardown](#teardown): Lines 178-263
- [Attach or detach an agent](#attach-or-detach-an-agent): Lines 265-301
- [Model providers and streaming](#model-providers-and-streaming): Lines 303-346
- [Flags](#flags): Lines 348-368

## Plan, confirm, apply

`setup` and `teardown` both work in two steps, so that the user sees every
resource before anything changes:

1.  Run the command with `--plan`. It reads the live project, resolves resource
    names and subnet ranges, and prints a table of what it would create, reuse,
    delete, or keep. It changes nothing.
2.  Copy the whole plan table into your reply, because the user may see command
    output only collapsed or truncated. State the region. For `setup`, say that
    provisioning the SGP Engine takes from a few minutes to 15 minutes or more,
    and `setup` waits up to 45 minutes for it (under a minute when the region
    already has an ACTIVE SGP Engine), and that it grants the IAM roles
    listed in [IAM roles setup grants](#iam-roles-setup-grants). For
    `teardown`, offer the choice in [Teardown](#teardown) unless the user has
    already made it. Ask in plain text whether to proceed, and end your turn.
    Do this even when the user asked for the setup or teardown; the request
    is not approval of the plan.
3.  After the user agrees, run the same command with `--yes` instead of
    `--plan`, keeping any other flags.

Both commands are idempotent: rerunning `setup` on a partial or complete setup
creates only what is missing, and rerunning `teardown` treats resources that
are already gone as removed.

## Setup commands

```bash
# Step 1: preview.
agents-cli sgp setup --project={project_id} --region={region} --plan

# Step 3: apply, after the user agrees.
agents-cli sgp setup --project={project_id} --region={region} --yes
```

To use existing or custom-named resources, pass their names; to choose subnet
ranges, pass the CIDRs. Pass the same flags to `--plan` and to `--yes`:

```bash
agents-cli sgp setup --project={project_id} --region={region} --plan \
    --gateway-name=my-agent-gateway \
    --network=my-vpc --subnet=my-subnet --subnet-cidr=10.11.20.0/24 \
    --proxy-subnet=my-proxy-subnet --proxy-subnet-cidr=10.11.21.0/24
```

To clear stale authorization bindings after the SGP Engine was rebuilt, force
the authorization extension and policy to be recreated:

```bash
agents-cli sgp setup --project={project_id} --region={region} --recreate-authz --plan
```

`setup` provisions infrastructure only. It does not deploy agents and does not
create policies. When a user asks what setup does, name what it creates, from
the table in [What setup creates](#what-setup-creates): the Agent Gateway, the
SGP Engine, a VPC network and subnets, the PSC endpoint, a private DNS zone,
and the authorization extension and policy. Then give the steps after setup
in [After setup](#after-setup).

## What setup creates

| Resource | Default name |
| --- | --- |
| Egress Agent Gateway (`AGENT_TO_ANYWHERE`) and its base `allow-policy` | `sgp-agent-gateway` |
| SGP Engine (one per project and region) | `semanticGovernancePolicyEngine` |
| VPC network, agent subnet, managed proxy subnet | `agent-network`, `agent-subnet`, `agent-proxy-subnet` |
| Network attachment (`ACCEPT_AUTOMATIC`) | `sgp-nw-attachment` |
| Firewall rules for the region's ranges | `allow-proxy-to-backends-{region}`, `allow-health-checks-{region}`, `allow-internal-{region}` |
| Reserved internal IP and Private Service Connect (PSC) endpoint to the engine | `sgp-psc-ip`, `sgp-psc-endpoint` |
| Private Cloud DNS zone `{region}.internal.sgp.local.`, with an A record `sgp-service` for the PSC endpoint | `sgp-private-zone-{region}` |
| Authorization extension (fails closed) and the policy that sends model calls to it | `sgp-extension`, `sgp-authz-policy` |

The steps, in order:

1.  Checks that the project is ACTIVE, billing is enabled, and credentials work.
2.  Enables the required and recommended APIs (see
    [assess.md](assess.md#what-assess-checks)) and creates the AI Platform
    Service Agent, `service-{project_number}@gcp-sa-aiplatform.iam.gserviceaccount.com`.
3.  Grants IAM roles: it reads the project IAM policy first and calls
    `setIamPolicy` once, only if a binding (required or recommended) is
    missing. When every binding is already in place, for example because
    Terraform created them, setup makes no IAM change and does not need
    permission to set the IAM policy.
4.  Chooses the gateway. With `--gateway-name`, setup uses that gateway,
    creates it if it is absent, and fails if it exists but is not an egress
    gateway. Without it, setup adopts the region's only egress gateway, or the
    one the region's reasoning engines are bound to, or creates
    `sgp-agent-gateway` if there is none. If several exist and none is bound,
    setup fails and asks for `--gateway-name`.
5.  Provisions the SGP Engine and waits until it is ACTIVE. A FAILED engine is
    deprovisioned and provisioned again.
6.  Creates the networking. Setup picks the first unused pair of `/24` ranges
    on the network (`10.11.12.0/24` and `10.11.13.0/24` for the first region,
    `10.11.14.0/24` and `10.11.15.0/24` for the second), so several regions
    can share one network. An existing subnet keeps its range, even if
    `--subnet-cidr` or `--proxy-subnet-cidr` says otherwise. If the PSC
    endpoint exists but points at an old engine service attachment (after the
    engine was rebuilt), setup deletes and recreates it and updates the DNS A
    record.
7.  Wires the gateway: network egress, DNS peering for the SGP zone, and the
    regional Agent Registry. Creates the authorization extension and policy;
    the policy's `when` condition excludes gRPC and matches model-inference
    request paths. Streamed model responses are not supported at this time,
    and non-Gemini providers may need their request paths added to `when`; see
    [Model providers and streaming](#model-providers-and-streaming). When the
    engine or PSC endpoint was new or repointed, or with `--recreate-authz`,
    setup deletes the policy, then the extension, and recreates both, to
    clear stale bindings in the gateway's proxies.
8.  Runs `assess` to verify the result, unless `--skip-assess` is passed.

### IAM roles setup grants

Tell the user about these grants before applying. `roles/compute.networkAdmin`
and `roles/dns.admin` are broad roles on the project.

| Service account | Role | Why |
| --- | --- | --- |
| AI Platform Service Agent | `roles/aiplatform.serviceAgent` | Required. Lets the agent runtime bind a reasoning engine to the gateway. |
| AI Platform Service Agent | `roles/compute.networkAdmin` | Required. Manages the engine's network connection. |
| AI Platform Service Agent | `roles/dns.admin` | Required. Manages the engine's DNS records. |
| AI Platform Service Agent | `roles/cloudtrace.agent` | Recommended, so the SGP Engine can export a trace to Cloud Trace for each request it evaluates. Enforcement works without it. |
| Compute Engine default service account | `roles/aiplatform.user`, `roles/storage.objectViewer`, `roles/artifactregistry.writer`, `roles/artifactregistry.repoAdmin`, `roles/agentregistry.viewer` | Recommended, for deploying agents in this project. |

The user who runs `setup` needs permission to enable services, create the
resources above, and, when a binding is missing, set the project IAM policy
(`roles/resourcemanager.projectIamAdmin`).

## After setup

At the end, setup runs `assess`. On a project with no deployed agents, every
infrastructure section passes and the Agents section reports
`[FAIL] No agents registered in the Agent Registry`. Setup recognizes this and
exits `0`. This is the expected state; do not tear down or rerun setup.

Next steps:

1.  Deploy an agent that sends its traffic through the gateway, or attach an
    existing one. To be governed, the reasoning engine needs
    `identity_type=AGENT_IDENTITY` and an `agent_gateway_config`. If an
    existing engine already uses `AGENT_IDENTITY`, attach it in place by
    patching `spec.deploymentSpec.agentGatewayConfig` without redeploying; see
    [Attach or detach an agent](#attach-or-detach-an-agent). If it does not use
    `AGENT_IDENTITY`, recreate it, because `identity_type` cannot be added to
    an existing engine. See
    [Route Agent Runtime traffic through Agent Gateway](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/runtime/agent-gateway-runtime-deploy.md.txt).

    ```python
    "agent_gateway_config": {
        "agent_to_anywhere_config": {
            "agent_gateway": (
                f"projects/{PROJECT_ID}/locations/{REGION}/"
                "agentGateways/sgp-agent-gateway"
            )
        }
    }
    ```

2.  Create policies for the agent ([manage.md](manage.md)).
3.  Run `agents-cli sgp agents list --project={project_id} --region={region}`
    to confirm the agent shows as governed.
4.  Optionally, create the metrics dashboard ([metrics.md](metrics.md)).

## Teardown

`teardown` removes what setup created, in reverse dependency order. Before it
deletes anything, it reads every resource, and it stops if a read fails. When
you answer a question about teardown, say both: it deletes in reverse
dependency order, and it keeps a network or subnet that other resources still
use.

Offer the user this choice when you present the plan, and also when you only
answer a question about teardown:

-   **Remove everything**, including the Agent Gateway and its networking.
-   **Remove SGP only** with `--preserve-gateway`: delete the engine, the
    policies, the SGP authorization extension and policy, the PSC endpoint, and
    the SGP DNS zone, and keep the gateway, its other authorization policies
    (including `allow-policy`), and its network, subnets, network attachment,
    and firewall rules. Use this when the gateway existed before SGP or serves
    other traffic.

```bash
# Step 1: preview. Add --preserve-gateway if the user chose to keep the gateway.
agents-cli sgp teardown --project={project_id} --region={region} --plan

# Step 3: apply the option the user chose.
agents-cli sgp teardown --project={project_id} --region={region} --yes
agents-cli sgp teardown --project={project_id} --region={region} --preserve-gateway --yes
```

When the user wants to keep the gateway, pass `--preserve-gateway` to both
steps; `--yes` without it deletes the gateway.

What teardown does, in order:

1.  Deletes every SGP policy in the region.
2.  Deletes the gateway's authorization policies, then the SGP authorization
    extensions they use, waiting for each delete. With `--preserve-gateway`,
    only the policies that use the SGP extension.
3.  Deletes the Agent Gateway. With `--preserve-gateway`, removes only the SGP
    DNS domain from the gateway's DNS peering.
4.  Deletes the PSC endpoint, then deprovisions the SGP Engine.
5.  Deletes the reserved IP and the private DNS zones for the SGP domain.
6.  Deletes the network attachment, firewall rules, subnets, and network. A
    subnet or network that other resources still use, such as a VM, is kept
    and noted, and teardown still exits `0`; the network is also kept while
    other regions have subnets on it. With `--preserve-gateway`, all of this
    is kept.
7.  Deletes the region's metrics dashboard if `create-dashboard` made it. With
    `--preserve-dashboard`, keeps it.

When you present a teardown, say what it deletes unless a flag keeps it:
without `--preserve-gateway`, the gateway and its networking; without
`--preserve-dashboard`, the region's metrics dashboard, if `create-dashboard`
made it.

Teardown keeps project IAM bindings and enabled APIs, so other workloads keep
working. It also
keeps, and lists as a warning in the plan and in the `--json` `warnings`, any
resource that does not look like one setup created: an authorization policy on
another gateway, an extension or DNS zone outside the SGP domain, a Compute
resource on another network, an SGP Engine in an unexpected state, or a
dashboard with the SGP id but without the extension's label.

Without `--gateway-name`, teardown targets the region's egress gateway. If the
region has more than one, teardown stops before planning anything and asks for
`--gateway-name`; ask the user which gateway to tear down.

If agents still send their traffic through the gateway, teardown keeps the
gateway, its allow policy, and its networking, removes the rest of SGP, and
names those agents in a warning. The API refuses to delete a gateway that
agents use. Tell the user which agents are attached. If the user wants the
gateway removed, offer to detach them
([Attach or detach an agent](#attach-or-detach-an-agent)): say how long it
takes and what changes, detach only after the user agrees, then run teardown
again.

To also remove the service agent's SGP roles after teardown, run the commands
below. Other workloads in the project may depend on these grants, so ask the
user first:

```bash
for role in roles/compute.networkAdmin roles/dns.admin roles/cloudtrace.agent; do
  gcloud projects remove-iam-policy-binding {project_id} \
      --member="serviceAccount:service-{project_number}@gcp-sa-aiplatform.iam.gserviceaccount.com" \
      --role="$role"
done
```

## Attach or detach an agent

An agent's traffic goes through a gateway because its reasoning engine names
the gateway in `spec.deploymentSpec.agentGatewayConfig`. Detach agents before
teardown can delete their gateway. After setup creates a gateway, attach agents
to it if the user wants them governed. `agents list` shows each agent's engine
id and gateway.

If the agent's project source is available, redeploy it with
`agents-cli deploy --agent-gateway-egress={gateway_resource_name}` to attach,
or with an empty value to detach. Otherwise, change only the binding:

```bash
ENGINE="https://{region}-aiplatform.googleapis.com/v1/projects/{project_id}/locations/{region}/reasoningEngines/{engine_id}"
AUTH="Authorization: Bearer $(gcloud auth application-default print-access-token)"

# Detach: name the field in the mask and leave it out of the body.
curl -s -X PATCH -H "$AUTH" -H "x-goog-user-project: {project_id}" \
  -H "Content-Type: application/json" \
  "$ENGINE?updateMask=spec.deploymentSpec.agentGatewayConfig" \
  -d '{"spec": {"deploymentSpec": {}}}'

# Attach.
curl -s -X PATCH -H "$AUTH" -H "x-goog-user-project: {project_id}" \
  -H "Content-Type: application/json" \
  "$ENGINE?updateMask=spec.deploymentSpec.agentGatewayConfig" \
  -d '{"spec": {"deploymentSpec": {"agentGatewayConfig": {"agentToAnywhereConfig": {"agentGateway": "projects/{project_id}/locations/{region}/agentGateways/{gateway}"}}}}}'
```

-   Each request returns a long-running operation. Poll
    `https://{region}-aiplatform.googleapis.com/v1/{operation_name}` until
    `done` is `true`; each change took about 3.5 minutes when tested.
-   While an agent is detached, it reaches its model directly, without the
    gateway or SGP.
-   These steps were tested on an agent with `identityType: AGENT_IDENTITY`
    and no traffic split.
-   Both requests change the user's agent. Get the user's approval first.

## Model providers and streaming

The authorization policy's `when` condition controls which model calls the
gateway sends to the SGP Engine for inspection. Unmatched requests bypass SGP
and still reach their destination.

-   **No streaming.** The SGP Engine does not inspect streamed model responses
    at this time (`:streamGenerateContent`, `:streamRawPredict`,
    `"stream": true`, or Ollama streaming). A tool call in a streamed response
    may not be blocked. Configure agents to call their model without
    streaming, and set `"stream": false` for Ollama, which streams by default.
-   **Inspect and report coverage.** To see which providers the current
    authorization policy covers, describe it and read `httpRules[].when`:

    ```bash
    gcloud network-security authz-policies describe {authz_policy} \
      --location={region} --project={project_id}
    ```

    Translate the matched paths into plain English for the user rather than
    quoting raw CEL alone:

    | Path in `when` | What SGP inspects |
    | --- | --- |
    | `:generateContent` | Gemini models |
    | `:rawPredict` | Vertex AI `:rawPredict` endpoints (such as Claude and Mistral on Vertex AI) |
    | `/v1/messages` | Anthropic Messages API |
    | `/chat/completions` | OpenAI-compatible Chat Completions APIs (OpenAI, Mistral AI, Vertex OpenAI-compatible/Llama, vLLM) |
    | `/api/chat`, `/api/generate` | Ollama |

-   **Update for other providers.** If the policy's `when` condition omits a
    provider the user's agents call, or includes paths they do not want SGP to
    inspect, save the policy YAML from `describe`, update its `when`
    expression, and apply it after getting the user's approval. Keep the gRPC
    exclusion and use `contains()` rather than `endsWith()` because
    `request.path` includes query strings:

    ```yaml
    when: "!request.headers['content-type'].startsWith('application/grpc') && (request.path.contains(':generateContent') || request.path.contains(':rawPredict') || request.path.contains('/v1/messages') || request.path.contains('/chat/completions'))"
    ```

    ```bash
    gcloud network-security authz-policies import {authz_policy} \
      --source=authz-policy.yaml --location={region} --project={project_id}
    ```

## Flags

| Flag | Command | Meaning |
| --- | --- | --- |
| `--project`, `--region` | both | Required. |
| `--plan` | both | Show the plan and change nothing. |
| `-y`, `--yes`, `--auto-approve` | both | Apply without the interactive prompt. |
| `--json` | both | JSON output. |
| `--color`, `--no-color` | both | Force or disable colored output. |
| `--gateway-name` | both | Setup: the gateway to use, created if absent. Teardown: the gateway to remove. |
| `--network` | setup | VPC network. Default `agent-network`. |
| `--subnet`, `--proxy-subnet` | setup | Agent subnet and managed proxy subnet. Defaults `agent-subnet`, `agent-proxy-subnet`. |
| `--subnet-cidr`, `--proxy-subnet-cidr` | setup | CIDR ranges for subnets that setup creates (ranges setup picks itself are `/24`). |
| `--dns-zone` | setup | Private DNS zone base name; the region is appended. Default `sgp-private-zone`. |
| `--nw-attachment` | setup | Network attachment. Default `sgp-nw-attachment`. |
| `--psc-ip-name`, `--psc-endpoint` | setup | Reserved IP and PSC endpoint. Defaults `sgp-psc-ip`, `sgp-psc-endpoint`. |
| `--authz-ext`, `--authz-policy` | setup | Authorization extension and policy. Defaults `sgp-extension`, `sgp-authz-policy`. |
| `--recreate-authz` | setup | Delete and recreate the authorization policy and extension. |
| `--skip-assess` | setup | Skip the final `assess`. |
| `--preserve-gateway` | teardown | Keep the gateway, its non-SGP authorization policies, and its networking. |
| `--preserve-dashboard` | teardown | Keep the region's metrics dashboard. |
