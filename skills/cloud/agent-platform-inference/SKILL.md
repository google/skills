---
name: agent-platform-inference
metadata:
  version: "1.0.3"
  publisher: google
  category: AiAndMachineLearning
description: >-
  Connects to and performs inference with Google Cloud Agent Platform GenAI
  models, including First-Party Gemini models and Third-Party OpenMaaS models
  (Llama, DeepSeek, Qwen, etc.). Use when asked to perform inference, ask a
  model a question, run a test prompt, execute chat completions, or generate
  code for calling Gemini or OpenMaaS models, authenticate with GenAI SDK,
  OpenAI SDK, or legacy Agent Platform SDK, configure base URLs and
  global/regional endpoints, or troubleshoot 429 Resource Exhausted (DSQ), 400
  User Validation, or 404 Not Found errors. Don't use for deploying models to
  endpoints or for running model evaluations.
---

# Agent Platform GenAI Inference Skill

Authenticate and run inference against Generative AI models on Google Cloud
Agent Platform:

*   **First-Party publisher models** (Gemini) — section 1.
*   **Third-Party publisher models** (OpenMaaS: Llama, DeepSeek, Qwen, etc.) —
    section 2.
*   **Custom endpoints** (`projects/.../endpoints/<id>`: tuned Gemini,
    self-deployed OSS LLMs via `agent-platform-deploy`, legacy custom) —
    section 3.
*   **Troubleshooting & common error codes** — section 4.

## Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, read
[Usage Attribution](references/attribution.md). For commands executed directly
in the terminal (never in generated scripts, Terraform, or user code), prefix
`gcloud` with `CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` and append the attribution
suffix to `User-Agent` headers:

```text
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:agent-platform-inference)"
User-Agent: <existing_user_agent> agent-skills/1.0 (skill:agent-platform-inference)
```

## Safety & Confirmation Tiers (CRITICAL)

This skill is read-only; adhere to Tier R before running inference on the user's
behalf to prevent unexpected cost or quota usage:

1.  **Tier R: Read-only / Inference** (`client.models.generate_content`,
    `client.chat.completions.create`, `client.completions.create`,
    `client.embeddings.create`)

    *   Require **interactive confirmation** (`[Yes/No]`) before executing model
        inference.
    *   **Required Fields in Confirmation Card** (natural-language paraphrases
        omitting these explicit fields are NOT sufficient):
        *   **Project ID**: GCP project ID or number (e.g. `123456789012`,
            `my-project`).
        *   **Region / Location**: Target region (e.g. `us-central1`, `global`).
        *   **Model ID**: Exact model ID (e.g. `gemini-3.8-flash`,
            `deepseek-ai/deepseek-v3.2-maas`).
        *   **SDK**: Selected SDK (e.g. `Google GenAI SDK (google-genai)`,
            `OpenAI SDK`).
        *   **Input Prompt** (or **Input Image** / **Input Media**): Prompt text
            or media URI.
        *   Any extra generation parameters (e.g. `max_output_tokens`,
            `response_schema`) if specified.
    *   **Same-turn restriction**: Never execute inference in the same turn as
        the confirmation prompt. Stop, wait for explicit approval, then run.
    *   **Gold Standard Example**:

        ```text
        I will perform model inference with the following parameters. Please
        confirm before I proceed:
        * **Project ID**: `my-project`
        * **Region**: `global`
        * **Model ID**: `gemini-4-argon`
        * **SDK**: Google GenAI SDK (`google-genai`)
        * **Input Prompt**: "Summarize the plot of Hamlet in 3 sentences"

        Do you confirm? [Yes/No]
        ```
    *   **Post-Execution Response Grounding (CRITICAL)**: Never return a bare
        model answer alone. Always include **Model ID**, **SDK**, **Project
        ID**, **Region**, and the complete **Generated Output** alongside the
        response.

## Phase 0: Environment Setup

Before running scripts in `scripts/`, initialize the environment:

1.  **Authenticate & enable API**:

    ```bash
    gcloud auth login
    gcloud auth application-default login
    gcloud services enable aiplatform.googleapis.com
    ```

2.  **Python dependencies**: Scripts import `vertexai`
    (`google-cloud-aiplatform`), `google-genai`, and `openai`. Do **not** create
    a virtual environment (it hides pre-installed packages and forces redundant
    installs). Probe first, and install `scripts/requirements.txt` only if
    imports fail:

    ```bash
    python3 -c "import vertexai, google.genai, openai" \
      || pip install -r scripts/requirements.txt
    ```

3.  **Run / verify**: Execute scripts directly with `python3 scripts/...`, or
    verify all samples via `./scripts/verify_all.sh`.

> [!IMPORTANT] **Model IDs & Availability**: Model IDs in this skill are
> **examples only** and may be incomplete or outdated. Always verify valid IDs
> and regions before generating code:
> [Gemini Models](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/migrate)
> |
> [Use Open Models on Agent Platform](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/maas/use-open-models).

## Parameter Grounding & Clarification Protocol (CRITICAL)

Ground all parameters before preparing code or presenting a Tier R confirmation:

1.  **Missing Model ID, Model Family, or SDK (CRITICAL)**:
    *   If the user omitted the model or family (e.g., "run a test prompt", "ask
        DeepSeek a question" without a version) or SDK preference, **NEVER**
        guess or default to a model (such as `gemini-3.8-flash`,
        `gemini-4-argon`, or `deepseek-v3.2-maas`). Proposing a defaulted model
        in a confirmation card violates parameter grounding.
    *   **STOP AND ASK**: "Which model (or model family, such as Gemini, Llama,
        DeepSeek, or Qwen) and SDK preference (such as Google GenAI SDK or
        OpenAI SDK) would you like to use?" (plus region and project ID if
        missing). Proceed to Tier R confirmation only after the user replies.
2.  **Missing Project ID or Region**: Ask the user; do not silently assume
    either. For OpenMaaS, use `global` (e.g., `deepseek-ai/deepseek-v3.2-maas`,
    `zai-org/glm-5-maas`) or the model's regional endpoint such as `us-central1`
    (e.g., `deepseek-ai/deepseek-r1-0528-maas`,
    `meta/llama-3.3-70b-instruct-maas`):
    *   Global:
        `https://aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/global/endpoints/openapi`
    *   Regional:
        `https://{REGION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/{REGION}/endpoints/openapi`
3.  **SDK Choice**: If the user specifies a model without an SDK, use the
    preferred SDK (`google-genai` for Gemini, `openai` for OpenMaaS).
4.  **Sandbox Execution via Python (CRITICAL)**: When executing inference in the
    sandbox, **ALWAYS** run Python using the official SDKs (`google-genai`,
    `openai`, or `vertexai`), never raw `curl` commands for final inference.

## Workflow Decision Tree

1.  **Model specified?**
    *   **No** -> Ask for model/family, region, project ID, and SDK preference.
    *   **Underspecified** (e.g., "DeepSeek" or "Llama" without version) -> Ask
        which specific version (e.g., `deepseek-ai/deepseek-r1-0528-maas`,
        `deepseek-ai/deepseek-v3.2-maas`, `meta/llama-3.3-70b-instruct-maas`).
    *   **Yes** -> Continue to step 2.
2.  **Select target surface**:
    *   **Gemini** (`gemini-*`) -> Preferred: `google-genai` (run §0.5 if a
        specific region is named, then §1).
    *   **OpenMaaS** (`deepseek-ai/*`, `meta/llama-*`, `qwen/*`, etc.) ->
        Preferred: `openai` (§2).
    *   **Custom Endpoint** (`projects/.../endpoints/<id>`) -> §3.
3.  **Error reported?** (429, 400, 404, empty/truncated output) -> §4. Otherwise
    present the Tier R confirmation card, wait for approval, and execute via
    Python SDK.

## 0.5 Region Availability Check for Publisher Endpoints (Gemini + LoRA base)

> [!NOTE] **Skip this section** for custom endpoints (§3 — region is fixed at
> deploy time and returns a clean 404 on mismatch) and OpenMaaS publisher models
> (§2). **Apply this section ONLY** for first-party managed Gemini (`gemini-*`,
> §1) or fine-tuned Gemini LoRA adapters (identified by numeric endpoint ID +
> user-stated base model), because their regional availability varies.

Before responding to an inference request naming a specific region for a
first-party Gemini model or Gemini LoRA adapter, **MUST** verify availability
via a live API call (do not rely on web search, training data, or docs, which go
stale). Probe **only** the exact model and region asked about — never probe a
second model as a "control" (unrelated unavailability invalidates inference).

```bash
curl -sS -o /dev/null -w "%{http_code}\n" \
    -H "Authorization: Bearer $(gcloud auth print-access-token)" \
    -H "Content-Type: application/json" \
    "https://${LOCATION_ID}-aiplatform.googleapis.com/v1/projects/${PROJECT_ID}/locations/${LOCATION_ID}/publishers/google/models/${MODEL_ID}:generateContent" \
    -d "{\"contents\":{\"role\":\"user\",\"parts\":{\"text\":\"${PROBE_TEXT:-hi}\"}}}"
```

For a fine-tuned Gemini LoRA adapter, set `${MODEL_ID}` to the **base model**
(e.g., `gemini-3.5-flash`) — an adapter cannot serve where its base model is
unavailable.

Interpret the HTTP status:

*   **200** — available; proceed to §1.
*   **404** — unavailable in that region. **STOP.** Tell the user plainly and
    list supported regions (from
    [Gemini Models](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/migrate)
    or
    `gcloud ai model-garden models list --filter="name~$MODEL_NAME"` without
    `--region`). Do not silently switch regions, write SDK code for the
    unsupported region, or run extra control probes — the target-region probe is
    authoritative.
*   **Other status** (permission denied, quota, transient failure) — do not
    conclude availability; explain the underlying cause and concrete next step.

## 1. Gemini Models

For Gemini models (e.g., `gemini-4-argon`, `gemini-3-flash-preview`), the
**GenAI SDK** (`google-genai`) is **PREFERRED**. The legacy `vertexai` SDK is
supported for existing code, but do not recommend it as the primary choice for
new Gemini projects.

> [!IMPORTANT] **Preview Models (including Gemini 3.1)** are often **ONLY**
> available in `global`. Stable models are available in `us-central1` and other
> regions.

```bash
pip install google-genai
```

*   **Preferred — GenAI SDK**:
    [`scripts/gemini_genai_sdk.py`](scripts/gemini_genai_sdk.py)
*   **Alternative — OpenAI SDK (Chat Completions compatibility)**:
    [`scripts/gemini_openai_sdk.py`](scripts/gemini_openai_sdk.py)
*   **Legacy — Agent Platform SDK (`vertexai`)**:
    [`scripts/gemini_vertexai_sdk.py`](scripts/gemini_vertexai_sdk.py)

**Docs**: [Google GenAI SDK](https://github.com/googleapis/python-genai) |
[Agent Platform Gemini Models](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/google-models).
For thinking models (e.g., `gemini-2.5-pro`), omit `max_output_tokens` unless
capping output; small caps can be consumed entirely by thoughts (see §4).

## 2. OpenMaaS Models (Llama, DeepSeek, Qwen, etc.)

For OpenMaaS models, the **OpenAI SDK** (`openai`) is **HIGHLY RECOMMENDED**.
Using legacy `GenerativeModel` is discouraged (especially for Chat Completions).

```bash
pip install openai google-auth
```

### Authentication & Base URL

Use a Google Cloud OAuth access token as the OpenAI `api_key`. Tokens expire
after **~1 hour** — never hardcode static, un-refreshable API keys without
explaining token expiration and refresh:

```python
import google.auth
import google.auth.transport.requests

def get_gcp_access_token() -> str:
  creds, _ = google.auth.default()
  creds.refresh(google.auth.transport.requests.Request())
  return creds.token
```

(For CLI quick tests, `gcloud auth print-access-token` also returns a
short-lived token. See
[Refresh the access token](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/migrate/openai/auth-and-credentials?hl=en#refresh_your_credentials).)

*   **Global Endpoint** (recommended for global models):
    `https://aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/global/endpoints/openapi`
*   **Regional Endpoint**:
    `https://{REGION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/{REGION}/endpoints/openapi`

### OpenMaaS Code Samples & Embeddings

*   **Chat Completions (OpenAI SDK — Recommended)**:
    [`scripts/openmaas_openai_sdk.py`](scripts/openmaas_openai_sdk.py)
*   **Embeddings (OpenAI SDK)** — initialize
    `client = openai.OpenAI(base_url=..., api_key=get_gcp_access_token())` as in
    `scripts/openmaas_openai_sdk.py`, then call `client.embeddings.create`
    (never `chat.completions.create` or `completions.create`):

    ```python
    response = client.embeddings.create(
        model="intfloat/multilingual-e5-large-maas",
        input="The quick brown fox jumps over the lazy dog",
    )
    print(response.data[0].embedding)
    ```

*   **Alternative — GenAI SDK**:
    [`scripts/openmaas_genai_sdk.py`](scripts/openmaas_genai_sdk.py). **CRITICAL
    Model ID Format**: You **MUST** pass the full resource path
    `publishers/PUBLISHER/models/MODEL` (e.g.,
    `publishers/zai-org/models/glm-5-maas`), never the short ID `glm-5-maas`.

*   **Legacy — Agent Platform SDK (`vertexai`)**:
    [`scripts/openmaas_vertexai_sdk.py`](scripts/openmaas_vertexai_sdk.py) (also
    requires `publishers/PUBLISHER/models/MODEL`).

Reasoning models (DeepSeek-R1, DeepSeek-V3.2 thinking, Kimi-K2-Thinking, GLM-5)
count thinking tokens against `max_tokens`; omit `max_tokens` unless capping
output (see §4).

For the OpenMaaS model/region table, shell environment-variable setup, legacy
Completions API (`client.completions.create`), self-deployment guidance, and
Model Garden sample-code steps, read
[OpenMaaS Models Reference](references/openmaas_models.md) and
[Use Open Models on Agent Platform](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/maas/use-open-models).

## 3. Custom Endpoints (tuned Gemini, self-deployed OSS LLM, legacy custom)

This section covers invoking your project's numeric endpoint resource
(`projects/.../endpoints/<id>`), NOT §1/§2 publisher URLs. If you deployed
Llama/Gemma/etc. via Model Garden "Deploy", use this section, not §2.

### Active Endpoint Discovery & Single Source of Truth (CRITICAL)

*   Run `gcloud ai endpoints list --project=<PROJECT_ID> --region=<REGION>
    --format=json` to verify deployed endpoints (prioritize endpoints with
    non-empty `deployedModels`). **`gcloud ai endpoints list` is the ONLY
    authoritative source of active serving endpoints.**
*   Do **NOT** rely on historical `job.tunedModel.endpoint` IDs from
    `gcloud ai tuning-jobs list` — those endpoints may be deleted, undeployed,
    or expired.
*   If `gcloud ai endpoints list` returns `[]` or the requested model is not
    deployed, report that directly and halt. **NEVER** hallucinate deleted
    endpoints or silently substitute the base model without explicit user
    instruction and a fresh Tier R confirmation.

### Choosing Method & Host (Two Orthogonal Axes)

Run `gcloud ai endpoints describe <ENDPOINT_ID> --project=<PROJECT_ID>
--region=<REGION> --format=json` and inspect `deployedModels[].model` and
`dedicatedEndpointDns`:

**Axis 1 — Model family** (`deployedModels[].model`) drives the RPC method and
payload:

Endpoint serves                                                                    | Method & SDK                                                                                              | Payload
:--------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------- | :------
**Tuned Gemini** (contains `gemini`)                                               | `:generateContent` (GenAI SDK `model="projects/{PROJECT_ID}/locations/{REGION}/endpoints/{ENDPOINT_ID}"`) | `contents` / `generationConfig`
**Self-deployed OSS LLM** (`meta/`, `google/gemma-`, `deepseek-ai/`, `qwen/`, ...) | `/chat/completions` (OpenAI SDK, `model=""`)                                                              | OpenAI `messages` (`max_tokens`, not `maxOutputTokens`)
**Legacy custom** (classification, regression, embedding)                          | `:predict`                                                                                                | `instances` / `parameters`

**Axis 2 — Endpoint type** drives the URL host (path is always
`/v1/projects/.../locations/.../endpoints/<id>/...`; `/v1beta1/` also works):

`dedicatedEndpointEnabled` | Host
:------------------------- | :---
`false` (shared)           | `<REGION>-aiplatform.googleapis.com`
`true` (dedicated)         | `dedicatedEndpointDns` (`<ENDPOINT_ID>.<REGION>-<PROJECT_NUM>.prediction.vertexai.goog`)

Dedicated endpoints **cannot** be reached on the shared host; always use
`dedicatedEndpointDns` when non-empty. For complete REST (`curl`) and Python SDK
recipes for all three endpoint types, read
[Custom Endpoint Inference Recipes](references/custom_endpoints.md).

## 4. Troubleshooting & Common Error Codes

### 429: Resource Exhausted

*   **Cause**: OpenMaaS and Gemini use **Dynamic Shared Quota (DSQ)** — pooled
    resources allocated dynamically. A 429 indicates the shared pool is
    temporarily exhausted, not necessarily your project quota.
*   **Solution**: Implement **exponential backoff and retry**. For guaranteed
    capacity or high-throughput production workloads, use **Provisioned
    Throughput (PT)**.
*   **Important**: Standard Cloud Console quota increases are **NOT** applicable
    for DSQ pool exhaustion. See
    [Quotas and limits (DSQ)](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/quotas).

### 400: User Validation Error

*   **Cause**: Invalid payload, unsupported parameter, wrong Model ID/region, or
    wrong custom-endpoint method/host.
*   **Custom endpoint mismatches** (see §3 tables):
    *   Tuned Gemini called with `:predict` ("Required instances format
        mismatch") -> switch to `:generateContent`.
    *   Self-deployed OSS LLM called with `:generateContent` or `:predict` (404,
        405, "method not allowed") -> switch to `/chat/completions`.
    *   Legacy custom called with `:generateContent` or `/chat/completions` ->
        switch to `:predict`.
    *   Dedicated endpoint hit on shared host, or shared endpoint hit on
        dedicated host (DNS failure `Could not resolve host` or 404) -> re-check
        `dedicatedEndpointDns` via `gcloud ai endpoints describe`.

### Empty or Truncated Response (Thinking / Reasoning Models)

*   **Cause**: `maxOutputTokens` (Gemini 2.5 Pro and thinking Gemini models) or
    `max_tokens` (DeepSeek-R1/V3.2, Kimi-K2-Thinking, GLM-5) is too low.
    Thinking tokens consume the budget BEFORE visible text, leaving empty text
    with `finishReason: "MAX_TOKENS"` or `finish_reason: "length"`.
*   **Action**: Omit the token limit entirely, or raise it generously (`>= 512`
    to `1024` for Gemini chat, `>= 1024` for OSS reasoning chat, `>= 2048` for
    longer reasoning chains).

### 404: Not Found / Model Not Available

1.  **Check location availability**:
    *   **OpenMaaS**:
        [Model Availability by Location](https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/locations#genai-open-models).
    *   **Gemini**:
        [Gemini Model Locations](https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/locations#google-models).
        Preview models (e.g., Gemini 3.1) are often `us-central1` or `global`
        only; stable models (e.g., Gemini 2.5 Pro) support `us-central1`,
        `europe-west4`, and more. Try `us-central1` or `global` on 404/400.
2.  **Enable Llama models**: **Llama 3.3** and **Llama 4** MUST be enabled in
    [Model Garden](https://console.cloud.google.com/agent-platform/model-garden)
    (open the model card, e.g., "Llama 3.3 API Service", and click **Enable**)
    before running inference.
