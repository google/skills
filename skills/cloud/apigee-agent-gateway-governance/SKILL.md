---
name: apigee-agent-gateway-governance
metadata:
  version: "1.0.6"
  publisher: google
  category: AiAndMachineLearning
description: >-
  Stands up an Apigee API proxy that a Google Cloud Agent Gateway calls as an
  ext-proc (Service Extension) callout on an agent's LLM traffic, to meter
  token usage per model, extract caller identity, and apply Model Armor prompt
  screening or a semantic cache. Use when wiring Apigee in as an AI gateway
  behind an Agent Gateway, when an agent's model egress needs governing, or
  when a callout proxy returns no verdict and you need to find out why. The
  distinguishing question is whether Apigee forwards the traffic or only
  inspects it: this skill is inspect-only, and builds the proxy itself. Don't
  use it when Apigee is meant to receive a request and route it onward to a
  backend — including hosting an MCP server behind Apigee — which needs a proxy
  with a target instead. Don't use for governing the agent's calls to tools or
  MCP servers. Don't use for choosing or switching which model a request goes
  to. Don't use for creating the Agent Gateway itself, nor for Apigee hybrid.
---

# Apigee as an Agent Gateway Service Extension

Wires an Apigee proxy in as an **ext-proc callout** on a GCP Agent Gateway. The
proxy is a **no-route processor, not an API proxy**: it has a `RouteRule` with
no `TargetEndpoint` (no backend), runs identity/request checks in the Request
flow and token counting and response steps in the Response flow, and returns a
verdict.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Modes and planning

You build the proxy; the user does not. **Two modes, one schema — decide which
before anything else, and state it:**

-   **Prod mode** (input file present): the file is the contract. Every value
    comes from it; a missing or malformed field is a refusal, never a default.
-   **Dev mode** (no input file; user describes an outcome): apply documented
    defaults, present a plan with durations and wait for approval, start with
    identity and metering only, and write `apigee-agent-gateway-governance.yaml`
    at the end as the handoff.

Schema: `assets/apigee-agent-gateway-governance.example.yaml`. Modes, defaults,
durations, cost disclosure, and interlocks: [Modes](references/modes.md) —
**read it before you start.**

**Colour the plan's ACTION column** (green `REUSE`, cyan `CREATE`/`RESERVE`,
yellow `APPEND`/`MODIFY`; full palette in [Modes](references/modes.md)). Yellow
is the only signal that a resource the user already owns is being changed.

## Prerequisite: where the agent runs

Verify this **before** building anything — getting it wrong fails silently while
every build step succeeds and no traffic arrives.

-   **Use Agent Runtime** created with `agent_gateway_config` /
    `agent_to_anywhere_config` (SDK-only at creation time; no `gcloud` or
    console path). The orchestrator builds client-side PSC, routing, DNS, and
    cert trust. See
    [Route traffic through Agent Gateway](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/runtime/agent-gateway-runtime-deploy.md)
    and [Networking](references/networking-psc.md).
-   **Set `GOOGLE_API_PREVENT_AGENT_TOKEN_SHARING_FOR_GCP_SERVICES: "False"` in
    the agent's `env_vars`**, or every invocation 401s on the agent's own
    `sessions.create` before user code runs (invisible at deploy time; see
    [Gotchas](references/gotchas.md), Agent Gateway).

Do not explain how to build an agent or list unsupported compute unprompted.

## Tool versions

Do not assume these are installed or current:

Tool                                         | Minimum     | Why
-------------------------------------------- | ----------- | ---
`gcloud`                                     | **588.0.0** | `apigee apis import --from-template` is GA here; older SDKs need `gcloud beta`
`google-cloud-aiplatform[agent_engines,adk]` | `>=2.1,<3`  | Agent Runtime client used to bind the agent to the gateway
`google-adk`                                 | `>=2.9,<3`  | Only if building a test agent with ADK

**On `gcloud` >= 588.0.0: every feature must keep its `uid`, and the template
must never declare `endpoints` or `targets`** — breaking either still compiles
and deploys silently ([Gotchas](references/gotchas.md), Authoring (AFT)).

```bash
gcloud version | head -1          # confirm >= 588.0.0; else gcloud components update
pip install "google-cloud-aiplatform[agent_engines,adk]>=2.1,<3" "google-adk>=2.9,<3"
python3 scripts/compile_check.py assets/apigee-proxy-template.yaml   # needs PyYAML (pip install pyyaml)
```

`scripts/compile_check.py` needs Python 3 with PyYAML (not gcloud's bundled
interpreter).

## Execution model

Three layers (not stylistic):

Layer                 | Used for                                               | Why
--------------------- | ------------------------------------------------------ | ---
**AFT YAML template** | the proxy itself                                       | version-controlled, reviewable, diffable
**`gcloud`**          | PSC, DNS, AuthzExtension, AuthzPolicy                  | native commands exist
**REST (`curl`)**     | env properties, envgroups, deployments, debug sessions | no `gcloud` equivalent today

The customer owns **one** input file
(`assets/apigee-agent-gateway-governance.example.yaml`). Never hand-edit the
generated proxy: regenerate it.

**Run the Apigee-side sequence with `scripts/deploy_proxy.sh`, not by hand.**
Steps 1, 3, and 4 are order-dependent and fail misleadingly when run manually;
the script preserves the properties map, polls the async operation, and exits
non-zero if the deployment is not `EXTENSIBLE`:

```bash
scripts/deploy_proxy.sh --org "$ORG" --env "$ENV" --proxy "$PROXY" \
  --template assets/apigee-proxy-template.yaml [--service-account "$SA"] [--yes] \
  [--index-endpoint-id ID --index-id ID --sc-project P --sc-region R --embeddings-model M]
```

Run without `--yes` first to show the plan; re-run with `--yes` after approval.
Pass the Vector Search flags at deploy time (do not hand-edit those three IDs
into `assets/feature-semantic-cache.yaml`, which bypasses leftover-placeholder
checks). `scripts/ensure_gateway_connectivity.sh` follows the same `--yes` gate
for step 0.

## Inputs to resolve first

Prerequisites (SDK 588+, project, billing, APIs, region, auth, IAM):
[Setup](references/setup.md). Prod mode: every value comes from the input file;
a missing or empty required field is a hard refusal — name it and stop, never
invent a value ([Modes](references/modes.md), Hard refusal). Dev mode: apply
the [Modes](references/modes.md) defaults and ask only for values that have no
default (Modes, What you ask for):

-   `project`, `region`
-   `apigee.org`, `apigee.environment`, `apigee.envgroup`, `apigee.hostname`,
    `apigee.proxy`
-   `network.vpc`, `network.subnet`, `network.networkAttachment`
-   `gateway.name`, `gateway.matchPaths` (list, one suffix per wire shape),
    `gateway.manageNetworkConfig`

Key input invariants:

-   **`matchPaths` drives two artifacts from the same list.** AuthzPolicy
    `paths[].suffix` takes each entry verbatim with leading punctuation kept
    (the outer gate: a shape missing here never reaches Apigee). The template's
    `LLM_URI_MATCH` takes `(request.uri Like "*<entry>*")` OR-ed with leading
    `:` or `/` stripped; the shipped two-entry default is
    `((request.uri Like "*generateContent*") or (request.uri Like "*chat/completions*"))`.
    Write both from the input file, never from that default when the file
    disagrees; a mismatch is invisible once deployed.
    Derive suffixes from the agent's endpoint yourself; do not ask the user to
    invent suffixes. A single-entry list is valid; dropping an entry silently
    ungoverns that shape ([Gotchas](references/gotchas.md), Runtime). There is
    no `apiShape` field — adding a shape is an `||` branch in
    `extract-model.js` plus a `matchPaths` entry.
-   **`semanticCache` is a KNOWN ISSUE whenever enabled — warn, then build.**
    The cache key is the prompt embedding alone (no caller, no model, no shape),
    so hits cross callers and across shapes return an empty HTTP 200 (or
    wrong-model body within one shape). Warn whenever caching is enabled, then
    build ([Modes](references/modes.md), [Gotchas](references/gotchas.md)).
-   **Three places carry the callout hostname and must match identically:**
    Apigee envgroup, AuthzExtension `authority`/`service`, and private DNS A
    record. The AuthzExtension is inert until the host resolves and the proxy is
    deployed ([Gotchas](references/gotchas.md), Runtime). Set all three from one
    value yourself; do not ask the user. When a callout never lands, check this
    first.

## Workflow

Steps are documented below for diagnosis; prefer the scripts for execution.

### 0. Gateway: route into the VPC

A gateway without `networkConfig` has no VPC route and cannot resolve the
callout host. **This skill builds it** (network attachment, egress attachment,
DNS peering): absence is a build step, not a blocker. It is silent, because
ordinary agent traffic goes to public Google endpoints and never enters the
VPC; only the Apigee callout fails.

```bash
gcloud network-services agent-gateways describe "$GATEWAY" \
  --location="$REGION" --project="$PROJECT" --format='value(networkConfig)'
gcloud network-security authz-policies list --location="$REGION" --project="$PROJECT"
```

A console-created gateway already carries an IAP `REQUEST_AUTHZ` CUSTOM
AuthzPolicy, which runs in a different phase, coexists cleanly, and is not
needed for the egress JWT ([Gotchas](references/gotchas.md), Agent Gateway).

**Attaching egress is one-way and affects live traffic:**
`egress.networkAttachment` is immutable once set and pins **all** gateway egress
into the VPC (the subnet must have Private Google Access or Cloud NAT, or agents
lose Google API access; the script refuses without one — see its egress checks
in `scripts/ensure_gateway_connectivity.sh`). Settle consent in the plan up
front, and offer to capture a known-good agent turn first on production
gateways.

-   `gateway.manageNetworkConfig: true` — run
    `scripts/ensure_gateway_connectivity.sh` (pass `--yes` after plan approval).
    Always use the script: `agent-gateways import` is a whole-resource upsert
    that silently drops `registries`/`protocols` if hand-built.
-   `gateway.manageNetworkConfig: false` — print the invocation for the user; do
    not modify the gateway.

```bash
scripts/ensure_gateway_connectivity.sh \
  --gateway "$GATEWAY" --project "$PROJECT" --region "$REGION" \
  --vpc "$VPC" --subnet "$SUBNET" --attachment "$ATTACHMENT" \
  --domain "$DNS_DOMAIN"            # add --yes only after approval
```

Either way, `networkConfig` must exist before the Apigee work starts: without
it every later step succeeds and governs nothing. The script also guards the
gateway import: the export's `etag` makes a concurrent edit fail the import
instead of being overwritten, and it injects `PROTOCOL_UNSPECIFIED` when the
export lacks `protocols`.

### 1. Apigee: enable a dedicated environment

Use a **dedicated environment** attached to **exactly one envgroup** (in two or
more, the gateway 404s every request with the extension never invoked; a
dedicated env also leaves `/` free). `scripts/ensure_apigee_environment.sh`
creates the env (omitting `type` on create, then PATCHing `BASE` to
`COMPREHENSIVE`), attaches it to the regional instance (~4 min, **locks the
environment** while running), and creates/attaches the envgroup (also completes
step 2):

```bash
scripts/ensure_apigee_environment.sh \
  --org "$ORG" --env "$ENV" --region "$REGION" \
  --envgroup "$ENVGROUP" --hostname "$HOSTNAME"      # add --yes to apply
```

It creates **billable** resources and applies nothing without `--yes`; take
that agreement in the plan, not here. It is idempotent and resumable, and exits
2 when the environment is already in another envgroup or the envgroup exists
with a different hostname.

The env must carry `apigee-service-extension-enabled=true`. No `gcloud` flag
exists — PATCH the properties map over REST. **The PATCH replaces the entire
properties map:** GET it first and re-send every property to keep. Enabling this
does **not** disable Apigee Analytics (they coexist; Analytics is a separate
per-env add-on, [Gotchas](references/gotchas.md)).

```bash
# Read existing properties first, then PATCH the full merged map:
curl -s -H "Authorization: Bearer $TOKEN" \
  "https://apigee.googleapis.com/v1/organizations/$ORG/environments/$ENV"
curl -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "https://apigee.googleapis.com/v1/organizations/$ORG/environments/$ENV?updateMask=properties" \
  -d '{"properties":{"property":[{"name":"apigee-service-extension-enabled","value":"true"}]}}'
```

### 2. Apigee: verify single envgroup on callout hostname

Already done if `ensure_apigee_environment.sh` ran. Otherwise confirm the
envgroup carries the exact callout hostname and the environment is in **exactly
one** envgroup (`GET .../envgroups/$ENVGROUP/attachments`). Both
`deploy_proxy.sh` and `assess_integration.sh` check this count and fail on >1
before changing anything; if it fires, use a dedicated environment.

### 3. Build the proxy from the template

```bash
gcloud apigee apis import organizations/$ORG/apis/$PROXY \
  --from-template=assets/apigee-proxy-template.yaml
```

-   **Relative paths:** `features:` entries resolve relative to the template's
    directory, not cwd. Moving an asset without updating `features:` fails the
    import with a bare `FileNotFoundError`.
-   **Context-aware access:** a `Permission denied` on an org you can access
    is the credential, not the access: with context-aware access on, the
    default gcloud credential is rejected. For any `gcloud` call, not only
    `import`, set `CLOUDSDK_AUTH_ACCESS_TOKEN` to the output of
    `gcloud auth application-default print-access-token`.
-   **Parameter overrides:** no `--parameters` flag exists. `gcloud` passes an
    empty caller-parameter map, so **edit `default` in every FEATURE file that
    declares the parameter**, not in the template (editing the template silently
    does nothing — e.g. `MA_CONTINUE_ON_ERROR` stays `ENFORCE`; `LLM_URI_MATCH`
    lives in four features). `scripts/compile_check.py` fails on any drift. The
    Vector Search IDs are the one exception: pass them as `deploy_proxy.sh`
    flags.
-   **Optional recipes:** add feature files to `features:`
    ([Recipes](references/recipes.md)).
-   **`tokenMetering.models` is NOT generative:** a bucket exists only as an
    `LLMTokenQuota` step in `assets/feature-token-metering.yaml` with a matching
    `*_TOKEN_LIMIT` parameter. Three exist: `gemini-pro`, `gemini-flash`, and
    `other`, the catch-all for any model whose name contains neither
    `pro`/`argon` nor `flash`/`hydrogen`. Omitting `other` silently unmeters
    every non-Gemini model; adding a bucket requires editing the feature file.

### 4. Deploy and confirm `EXTENSIBLE`

Deploy to the service-extension env and confirm
`GET .../environments/$ENV/deployments` reports
`proxyDeploymentType: EXTENSIBLE` (`STANDARD` will not govern agent egress). If
any policy calls a Google API (Model Armor, embeddings, Vector Search), deploy
with a service account or Apigee rejects it with `MISSING_SERVICE_ACCOUNT`:

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" \
  ".../apis/$PROXY/revisions/$REV/deployments?override=true&serviceAccount=$DEPLOY_SA"
```

### 5. Networking (gateway → Apigee)

Create the PSC endpoint targeting the Apigee instance service attachment and the
private DNS A record ([Networking](references/networking-psc.md)). Confirm
`pscConnectionStatus=ACCEPTED` (requires your project on the instance
`consumerAcceptList`). The agent → gateway leg is the prerequisite above.

### 6. Bind the gateway

Create AuthzExtension, then AuthzPolicy — only after DNS resolves and the proxy
is deployed (the extension is inert until then). **Copy and substitute the
shipped assets; do not invent the YAML** — `assets/authz-extension.example.yaml`
(carries `wireFormat: EXT_PROC_GRPC`, `failOpen`, `authority`/`service`, and
`metadata` body flags `apigee-request-body`/`apigee-response-body: "true"` —
omitting those silently leaves bodies empty) and
`assets/authz-policy.example.yaml` (`customProvider`/`httpRules`).

```bash
gcloud service-extensions authz-extensions import "$AUTHZ_EXT" \
  --source=authz-extension.yaml --location="$REGION" --project="$PROJECT"
gcloud beta network-security authz-policies import "$AUTHZ_POLICY" \
  --source=authz-policy.yaml --location="$REGION" --project="$PROJECT"
```

**AuthzPolicy resource paths require the project NUMBER, not the ID** (both
`target.resources` and `customProvider.authzExtension.resources`). Resolve it
yourself, and **never copy the number from `serviceExtensionsServiceAccount`**
(that is the Google-managed tenant project). A wrong number imports cleanly and
targets nothing.

### 7. Verify

**Cannot test with `curl`** — the host is internal and expects the gateway's
IAP-egress JWT. Run `scripts/read_debug_session.sh --arm`, drive an agent turn,
and read back with `--session`. Expect **one** transaction per turn per governed
shape under a suffix list this narrow; empty `[]` alone does not prove the
callout is dead (run the refusal probe in [Verify](references/verify.md)).

## Hard rules

-   **Gate every step:** an ungated `continueOnError="false"` policy faults on
    promptless calls and breaks the agent turn. Widening the AuthzPolicy sends
    all agent egress (session create/read, `appendEvent`, OpenTelemetry exports
    — measured at 12 calls for one single-question turn, of which one was the
    model call) through ext-proc. Gate every step (e.g.
    `(request.uri Like "*generateContent*")`) so policies stay safe to widen.
-   **Normalize request bodies once at priority 15
    (`assets/feature-normalize.yaml`):** `LLM_URI_MATCH` is shared, so widening
    it arms every feature gated on it at once, including fail-closed Model Armor
    (priority 20). Model Armor (20) and semantic cache (30) both read
    `agw.user_prompt` set at priority 15; quotas read `agw.total_tokens` set on
    the response path by metering JS, which normalizes the count across both
    wire shapes.
-   **Never fail-close on metering:** keep `continueOnError="true"` on metering
    JS and quota policies so a metering bug cannot break LLM traffic.
-   **Token enforcement (`assets/feature-token-enforce.yaml`) is opt-in:** add
    it only when the user asks for a hard cap, because it refuses traffic.
    Request-flow `EnforceOnly` policies share each `SharedName` with
    response-flow `CountOnly` policies (returns **429**, model never called).
    Never offer response-flow `CountOnly=false` (cannot gate an in-flight answer
    and freezes the counter). Always disclose two caveats: enforcement is **one
    request late** (the turn that crosses the limit completes, and the caller's
    next request gets the 429; token cost is unknown until the model answers)
    and buckets on the **requested** model, which under an OpenAI alias can
    differ from the resolved model the counting side bills. Both traps present
    as "it never refuses" ([Gotchas](references/gotchas.md)).
-   **Normalize model names and use scalar JSONPath:** OpenAI-compatible
    endpoints send an alias in the request and a resolved name in the response
    (`google/gemini-4-argon`); bucket in JS rather than exact-matching raw
    names. Pass `true` as the third argument to `jsonPath` whenever extracting a
    scalar.

## References

-   [Modes and defaults](references/modes.md) — **read first.** Capability
    overview, dev vs prod, defaults, durations, cost disclosure, interlocks,
    assess interpretation
-   [Networking](references/networking-psc.md) — both network legs, PSC, DNS,
    acceptance
-   [Recipes](references/recipes.md) — Model Armor and semantic cache. Model
    Armor `ENFORCE` (default) or `DRY_RUN` is `modelArmor.mode`, which sets
    `MA_CONTINUE_ON_ERROR` ([Modes](references/modes.md))
-   [Verify](references/verify.md) — debug sessions, refusal probe, checklist
-   [Setup](references/setup.md) — SDK, project, billing, APIs, region, auth,
    IAM
-   [Gotchas](references/gotchas.md) — 63 failure modes indexed by symptom
-   [Usage Attribution](references/attribution.md) — required request tagging
-   `assets/apigee-agent-gateway-governance.example.yaml` — input contract
    schema
-   `assets/apigee-proxy-template.yaml` — AFT template; features merge by
    `priority` beside it: `assets/feature-identity.yaml` (10),
    `assets/feature-token-enforce.yaml` (12), `assets/feature-normalize.yaml`
    (15), `assets/feature-model-armor.yaml` (20),
    `assets/feature-semantic-cache.yaml` (30),
    `assets/feature-token-metering.yaml` (50); only identity, normalize and
    token-metering are in the default `features:` list
-   `assets/authz-extension.example.yaml`, `assets/authz-policy.example.yaml` —
    step-6 resource templates
-   `scripts/assess_integration.sh` — **read-only** health check (safe against
    prod); prints Setup Status Summary then per-check table (`--json` carries
    both). Lead with the summary and read out the **Enforcement** row. Run
    before planning; its output decides CREATE vs REUSE (`TODO` = build step;
    only `FAIL` exits non-zero)
-   `scripts/ensure_apigee_environment.sh` — create/upgrade env, attach to
    instance, create/attach single envgroup (`--yes` gated)
-   `scripts/ensure_gateway_connectivity.sh` — attach gateway VPC egress + DNS
    peering via read-modify-write (`--yes` gated)
-   `scripts/ensure_vector_search.sh` — semantic cache only: create/deploy
    Vector Search index & endpoint, read back domain (`--yes` gated, ~34 min,
    bills continuously per node-hour)
-   `scripts/teardown_vector_search.sh` — the only way to stop Vector Search
    billing (editing the YAML does not); refuses until deployed proxy drops
    `SCL-lookup` (`--yes` gated)
-   `scripts/deploy_proxy.sh` — idempotent Apigee-side deploy sequence
    (`--dry-run` default, `--yes` to apply)
-   `scripts/read_debug_session.sh` — `--arm` a debug session (prints the expiry
    the server returned, flagged "CLAMPED from ..." when shorter than asked) and
    print the `verify.md` checklist
-   `scripts/compile_check.py` — offline template compiler & invariant checker
