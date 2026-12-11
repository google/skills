# OpenMaaS Models Reference

For the complete, up-to-date list of supported OpenMaaS models and regions, see
[Use Open Models on Agent Platform](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/maas/use-open-models).

## Model ID & Location Examples

> [!NOTE] This list is **INCOMPLETE** and examples only. Always verify the Model
> ID and Region in
> [Use Open Models on Agent Platform](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/maas/use-open-models)
> before generating code.

Model Family  | Model ID Examples                              | Location      | Notes
:------------ | :--------------------------------------------- | :------------ | :----
**Llama 4**   | `meta/llama-4-maverick-17b-128e-instruct-maas` | `us-east5`    |
**Llama 4**   | `meta/llama-4-scout-17b-16e-instruct-maas`     | `us-east5`    |
**Llama 3.3** | `meta/llama-3.3-70b-instruct-maas`             | `us-central1` |
**DeepSeek**  | `deepseek-ai/deepseek-v3.2-maas`               | `global`      | Global ONLY
**DeepSeek**  | `deepseek-ai/deepseek-v3.1-maas`               | `us-west2`    | US-West2 ONLY
**DeepSeek**  | `deepseek-ai/deepseek-r1-0528-maas`            | `us-central1` |
**Qwen 3**    | `qwen/qwen3-coder-480b-a35b-instruct-maas`     | `global`      |
**Qwen 3**    | `qwen/qwen3-next-80b-a3b-instruct-maas`        | `global`      |
**Kimi**      | `moonshotai/kimi-k2-thinking-maas`             | `global`      |
**MiniMax**   | `minimaxai/minimax-m2-maas`                    | `global`      |
**GLM**       | `zai-org/glm-4.7-maas`, `zai-org/glm-5-maas`   | `global`      |

## Finding Definitive Inference Examples

For the definitive inference snippets (especially Chat Completions payload
structure):

1.  Consult the
    [Use Open Models on Agent Platform](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/maas/use-open-models)
    list.
2.  Click your specific model (e.g., "DeepSeek-V3") to open its **Model Garden**
    page.
3.  Use the **"Sample Code"** or **"Use this model"** button for the exact
    `curl` or Python snippet for that model version.

## Environment Variables Alternative (OpenAI SDK)

Instead of passing `base_url` and `api_key` in code, set environment variables
in your shell and initialize the client with `client = OpenAI()`:

```bash
export OPENAI_BASE_URL="https://aiplatform.googleapis.com/v1/projects/${PROJECT_ID}/locations/global/endpoints/openapi"
export OPENAI_API_KEY="$(gcloud auth application-default print-access-token)"
```

> [!NOTE] Access tokens expire after ~1 hour; refresh `OPENAI_API_KEY` before
> re-running in long-lived shells.

## Legacy Completions API

The following models support the legacy Completions API: `zai-org/glm-5-maas`,
`moonshotai/kimi-k2-thinking-maas`, `minimaxai/minimax-m2-maas`,
`deepseek-ai/deepseek-v3.1-maas`, and `deepseek-ai/deepseek-v3.2-maas`.

```python
response = client.completions.create(
    model="deepseek-ai/deepseek-v3.2-maas",
    prompt="Once upon a time",
    max_tokens=100,
)
print(response.choices[0].text)
```

## Self-Deployment for Control

If you need **dedicated hardware** (GPUs/TPUs), **guaranteed capacity**, or
**specific regional placement** not offered by MaaS, self-deploy the model to an
Agent Platform Endpoint. Search for the model in Model Garden and click
**"Deploy"** to select a machine type, or use the `agent-platform-deploy` skill.
To invoke the resulting self-deployed endpoint, follow section 3 (Custom
Endpoints) in `SKILL.md` (call `/chat/completions` on the endpoint host, NOT the
OpenMaaS publisher URL).
