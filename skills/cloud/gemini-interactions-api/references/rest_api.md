# Accessing the Interactions API via REST

Use raw HTTP/REST (`curl`) for shell scripts, debugging, or non-Python/JS
environments. For full REST request/response schemas, see the
[Interactions Developer Guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/capabilities/interactions/developer-guide.md.txt)
and
[Interactions API Reference](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/interactions-api.md.txt).

## Table of Contents

- [1. Endpoint, Auth, and Payload Gotchas](#1-endpoint-auth-and-payload-gotchas) (L15-L42)
- [2. Streaming Output with curl (SSE)](#2-streaming-output-with-curl-sse) (L44-L74)
- [3. Managed Agent Background Payload](#3-managed-agent-background-payload) (L76-L98)

## 1. Endpoint, Auth, and Payload Gotchas

```http
POST https://aiplatform.googleapis.com/v1beta1/projects/{PROJECT_ID}/locations/{LOCATION}/interactions
```

*   **Endpoints and Data Residency**: Use `locations/global`
    (`aiplatform.googleapis.com`), or multi-region `locations/us`
    (`aiplatform.us.rep.googleapis.com`) and `locations/eu`
    (`aiplatform.eu.rep.googleapis.com`) for data residency and
    Customer-managed encryption keys (CMEK). Single-region endpoints (such as
    `us-central1` or `europe-west1`) are **not supported** (`HTTP 400`).
*   **Auth**: Use `Authorization: Bearer $(gcloud auth print-access-token)`
    with Application Default Credentials (ADC), or for API Key Auth send `POST`
    to `https://aiplatform.googleapis.com/v1beta1/locations/global/interactions`
    with `-H "x-goog-api-key: YOUR_API_KEY"`.
*   **Step Shape and Turn-Scoped Fields**: Send `"input"` items with
    `"type": "user_input"` (never `"role": "user"`); responses return
    `"type": "model_output"` steps. Pass lowercase `"thinking_level"` inside
    `"generation_config"` (`"low"`, `"medium"`, `"high"`, or `"xhigh"` on
    Neon/Hydrogen). For multi-turn state, pass `"store": true` and
    `"previous_interaction_id"`, and resend turn-scoped `"system_instruction"`
    and `"tools"` on every request.

```bash
PROJECT_ID="your-project-id"  # Or: PROJECT_ID=$(gcloud config get-value project)
ACCESS_TOKEN=$(gcloud auth print-access-token)
```

## 2. Streaming Output with curl (SSE)

Pass `"stream": true` with either `"model"` (e.g., `"gemini-4-hydrogen"`) or
`"agent"` (e.g., `"my-support-agent"`):

```bash
curl -X POST "https://aiplatform.googleapis.com/v1beta1/projects/${PROJECT_ID}/locations/global/interactions" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "agent": "my-support-agent",
    "stream": true,
    "input": [{
      "type": "user_input",
      "content": [{
        "type": "text",
        "text": "Summarize the latest system status."
      }]
    }]
  }'
```

Each event begins with `data: ` containing JSON with `event_type` and step
deltas.

> **How `curl` handles streaming:**
> When `"stream": true` is passed, the server responds with
> `Transfer-Encoding: chunked` and `Content-Type: text/event-stream`
> (Server-Sent Events). `curl` keeps the connection open and prints incoming
> data chunks to `stdout` continuously in real time without polling until the
> interaction completes.

## 3. Managed Agent Background Payload

For asynchronous Deep Research jobs, set `"background": true` (omit
`"environment"` for `deep-research-preview-04-2026`; add
`"environment": "remote"` when targeting `antigravity-preview-09-2026` or
custom managed agents):

```bash
curl -X POST "https://aiplatform.googleapis.com/v1beta1/projects/${PROJECT_ID}/locations/global/interactions" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "agent": "deep-research-preview-04-2026",
    "background": true,
    "input": [{
      "type": "user_input",
      "content": [{
        "type": "text",
        "text": "Analyze competitive positioning for solar energy providers."
      }]
    }]
  }'
```
