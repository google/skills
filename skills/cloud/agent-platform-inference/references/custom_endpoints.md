# Custom Endpoint Inference Recipes

> [!NOTE] When executing inference in the sandbox on the user's behalf, use the
> Python SDK recipes below (per `SKILL.md` Parameter Grounding rule 4), not raw
> `curl`.

## Table of Contents

-   [Tuned Gemini REST Recipe](#tuned-gemini-rest-recipe): Lines 22-61
-   [Tuned Gemini Python Recipe (GenAI SDK)](#tuned-gemini-python-recipe-genai-sdk):
    Lines 62-83
-   [Self-Deployed OSS LLM REST Recipe](#self-deployed-oss-llm-rest-recipe):
    Lines 84-138
-   [Self-Deployed OSS LLM Python Recipe (OpenAI SDK)](#self-deployed-oss-llm-python-recipe-openai-sdk):
    Lines 139-183
-   [Legacy `:predict` REST Recipe](#legacy-predict-rest-recipe): Lines 184-215

## Tuned Gemini REST Recipe

Output of Gemini tuning is always an endpoint already deployed for you,
reachable on the shared host with `:generateContent`. Both `/v1/` (GA) and
`/v1beta1/` route to the same backend; these recipes use `/v1/`.

```bash
PROJECT_ID="my-project"
ENDPOINT_ID="1234567890123456789"
REGION="us-central1"
TOKEN=$(gcloud auth application-default print-access-token)

curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  "https://${REGION}-aiplatform.googleapis.com/v1/projects/${PROJECT_ID}/locations/${REGION}/endpoints/${ENDPOINT_ID}:generateContent" \
  -d '{
    "contents": [
      {"role": "user", "parts": [{"text": "Hello! Introduce yourself briefly."}]}
    ],
    "generationConfig": {
      "temperature": 0.2
    }
  }'
```

> [!WARNING] **Be generous with `maxOutputTokens` for thinking models.** Gemini
> 2.5 Pro and other thinking-enabled models emit "thoughts" tokens that count
> against `maxOutputTokens` BEFORE any user-visible text. With a small cap (e.g.
> 100), thoughts consume the entire budget and the response has empty `text`
> parts with non-zero `usageMetadata.candidatesTokenCount` and
> `finishReason: "MAX_TOKENS"`.
>
> Omit `maxOutputTokens` unless you need to cap output length. If you set it,
> use `>= 512` for chat-like replies and `>= 1024` for paragraph output.

## Tuned Gemini Python Recipe (GenAI SDK)

```python
from google import genai
import google.auth

_, project_id = google.auth.default()
client = genai.Client(vertexai=True, project=project_id, location="us-central1")

ENDPOINT_ID = "1234567890123456789"
response = client.models.generate_content(
    model=f"projects/{project_id}/locations/us-central1/endpoints/{ENDPOINT_ID}",
    contents="Hello! Introduce yourself briefly.",
    config={"temperature": 0.2},  # add max_output_tokens only if you need a cap
)
print(response.text)
```

## Self-Deployed OSS LLM REST Recipe

Self-deployed OSS LLMs (Llama, DeepSeek, Qwen, Gemma, Mistral, etc.) may live on
a **shared** or **dedicated** endpoint depending on `dedicated_endpoint_enabled`
at deploy time. Check `dedicatedEndpointDns` in the describe output to select
the host — dedicated endpoints cannot be reached via the shared
`<REGION>-aiplatform.googleapis.com` host.

```bash
PROJECT_ID="my-project"
ENDPOINT_ID="1234567890123456789"
REGION="us-central1"
TOKEN=$(gcloud auth application-default print-access-token)

# Step 1: discover host. dedicatedEndpointDns is empty for shared endpoints.
DEDICATED_DNS=$(gcloud ai endpoints describe "$ENDPOINT_ID" \
  --project="$PROJECT_ID" --region="$REGION" \
  --format="value(dedicatedEndpointDns)")

if [ -n "$DEDICATED_DNS" ]; then
  HOST="$DEDICATED_DNS"
else
  HOST="${REGION}-aiplatform.googleapis.com"
fi

# Step 2: call /chat/completions. Path is identical for both hosts.
curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  "https://${HOST}/v1/projects/${PROJECT_ID}/locations/${REGION}/endpoints/${ENDPOINT_ID}/chat/completions" \
  -d '{
    "messages": [
      {"role": "user", "content": "Hello! Introduce yourself briefly."}
    ]
  }'
```

> [!NOTE]
>
> -   Use `max_tokens` (NOT `maxOutputTokens`) — this endpoint uses
>     OpenAI-compatible vocabulary. Omit it unless you need to cap output.
> -   The `"model"` field can be omitted (or set to `""`) because the endpoint
>     already determines which model serves the request.
> -   The same endpoint also exposes `/completions` (legacy text completion) and
>     `/embeddings` (for embedding models).
> -   **Reasoning models** (DeepSeek-R1, Kimi-K2-Thinking, GLM-5 variants, etc.)
>     emit thinking tokens that count against `max_tokens` BEFORE the final
>     answer. If you get empty `choices[0].message.content` or
>     `finish_reason: "length"`, omit `max_tokens` or raise it (`>= 1024` for
>     chat, `>= 2048` for longer thinking chains).

## Self-Deployed OSS LLM Python Recipe (OpenAI SDK)

Mirrors the public
[Gemma deployment notebook](https://github.com/GoogleCloudPlatform/vertex-ai-samples/blob/main/notebooks/community/model_garden/model_garden_gemma_deployment_on_vertex.ipynb)
(which uses `/v1beta1/`; `/v1/` routes to the same backend).

```python
import google.auth
from google.auth.transport.requests import Request
from google.cloud import aiplatform
import openai

PROJECT_ID = "my-project"
ENDPOINT_ID = "1234567890123456789"
REGION = "us-central1"

aiplatform.init(project=PROJECT_ID, location=REGION)
endpoint = aiplatform.Endpoint(
    f"projects/{PROJECT_ID}/locations/{REGION}/endpoints/{ENDPOINT_ID}"
)
endpoint_resource_name = endpoint.resource_name  # full projects/.../endpoints/<id>
dedicated_dns = endpoint.gca_resource.dedicated_endpoint_dns  # empty if shared

host = dedicated_dns if dedicated_dns else f"{REGION}-aiplatform.googleapis.com"
base_url = f"https://{host}/v1/{endpoint_resource_name}"

creds, _ = google.auth.default()
creds.refresh(Request())

client = openai.OpenAI(base_url=base_url, api_key=creds.token)
response = client.chat.completions.create(
    model="",  # endpoint determines the served model
    messages=[{"role": "user", "content": "Hello! Introduce yourself briefly."}],
    # Omit max_tokens unless capping output (see notes above).
)
print(response.choices[0].message.content)
```

See also: `agent-platform-deploy` skill section "Verifying Deployment", which
uses the same host-discovery pattern post-deploy.

## Legacy `:predict` REST Recipe

For classification, regression, custom-trained, or non-OpenAI embedding models.
Uses the same shared/dedicated host discovery as the OSS LLM recipe:

```bash
PROJECT_ID="my-project"
ENDPOINT_ID="1234567890123456789"
REGION="us-central1"
TOKEN=$(gcloud auth application-default print-access-token)

DEDICATED_DNS=$(gcloud ai endpoints describe "$ENDPOINT_ID" \
  --project="$PROJECT_ID" --region="$REGION" \
  --format="value(dedicatedEndpointDns)")
HOST=${DEDICATED_DNS:-${REGION}-aiplatform.googleapis.com}

curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  "https://${HOST}/v1/projects/${PROJECT_ID}/locations/${REGION}/endpoints/${ENDPOINT_ID}:predict" \
  -d '{
    "instances": [{"key": "value"}],
    "parameters": {}
  }'
```

The exact `instances` shape is model-specific; consult the deployed model's
documentation or its Model Garden card.
