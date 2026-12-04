# TypeScript / JavaScript Interactions API Gotchas

Requires **`@google/genai`** `>= 3.3.0, < 4`
(`npm install "@google/genai@^3.3.0"`; minimum `>= 2.32.0` for automatic Long
Decode continuation and `>= 3.3.0` for Gemini 4 and `xhigh` types). Legacy SDKs
(`@google-cloud/vertexai`, `@google/generative-ai`) are strictly unsupported.
For full TypeScript walkthroughs, see the
[Interactions Developer Guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/capabilities/interactions/developer-guide.md.txt).

## Contents

- [1. Client Init and Stateful Gotchas](#1-client-init-and-stateful-gotchas) (L16-L48)
- [2. Streaming and Structured Output](#2-streaming-and-structured-output) (L50-L80)
- [3. Function Calling and Managed Agents](#3-function-calling-and-managed-agents) (L82-L130)

## 1. Client Init and Stateful Gotchas

`new GoogleGenAI()` reads `GOOGLE_GENAI_USE_ENTERPRISE=true`,
`GOOGLE_CLOUD_PROJECT`, and `GOOGLE_CLOUD_LOCATION` (`global`, `us`, or `eu`;
single-region locations return `HTTP 400`). `store` defaults to `true` (pass
`store: false` for Zero Data Retention (ZDR), which disables
`previous_interaction_id` and `background`). Resend turn-scoped
`system_instruction`, `tools`, and lowercase `thinking_level` on every turn:

```typescript
import { GoogleGenAI } from "@google/genai";

const ai = new GoogleGenAI();
// Inline ADC:   new GoogleGenAI({ enterprise: true, project: "your-project-id", location: "global" });
// API Key Auth: new GoogleGenAI({ enterprise: true, apiKey: "YOUR_API_KEY" }); // omit project/location

const SYS = "Be concise.";
const turn1 = await ai.interactions.create({
    model: "gemini-4-hydrogen",
    system_instruction: SYS,
    input: "Hi! My name is John.",
    store: true,
    generation_config: { thinking_level: "high" }, // lowercase required
});
const turn2 = await ai.interactions.create({
    model: "gemini-4-hydrogen",
    system_instruction: SYS, // turn-scoped: resend every turn
    input: "What is my name?",
    previous_interaction_id: turn1.id,
    generation_config: { thinking_level: "high" },
});
console.log(turn2.output_text);
```

## 2. Streaming and Structured Output

*   **Streaming**: Iterate `for await (const event of stream)` and read
    `event.event_type === "step.delta"` when `event.delta.type === "text"`
    (ends at `event.event_type === "interaction.completed"`).
*   **Structured Output**: Pass a `TextResponseFormat` object with
    `mime_type: "application/json"` and `schema` (do not omit `mime_type` on a
    `TextResponseFormat` object):

```typescript
const BookSchema = {
    type: "object",
    properties: {
        title: { type: "string", description: "The title of the book" },
        author: { type: "string", description: "The book's author" },
        yearPublished: { type: "integer" },
    },
    required: ["title", "author", "yearPublished"],
};

const interaction = await ai.interactions.create({
    model: "gemini-4-hydrogen",
    input: "Recommend one famous sci-fi book.",
    response_format: {
        type: "text",
        mime_type: "application/json",
        schema: BookSchema,
    },
});
console.log(interaction.output_text);
```

## 3. Function Calling and Managed Agents

Declare flat `type: "function" as const` tools, iterate `turn1.steps ?? []` for
flat `step.type === "function_call"` fields (`step.id`, `step.name`,
`step.arguments`), collect all `type: "function_result" as const` items with
`call_id: step.id`, and send them in one follow-up call resending turn-scoped
`tools`. For background managed agents, pass
`agent: "deep-research-preview-04-2026"` with `background: true` (add
`environment: "remote"` for `antigravity-preview-09-2026` or custom agents) and
poll `ai.interactions.get(id)`:

```typescript
const stockTool = {
    type: "function" as const,
    name: "getStockPrice",
    description: "Gets the stock price for a given ticker symbol.",
    parameters: {
        type: "object",
        properties: { ticker: { type: "string" } },
        required: ["ticker"],
    },
};

const turn1 = await ai.interactions.create({
    model: "gemini-4-hydrogen",
    input: "What is the stock price of GOOG?",
    tools: [stockTool],
});
const toolResults = [];
for (const step of turn1.steps ?? []) {
    if (step.type === "function_call" && step.name === "getStockPrice") {
        toolResults.push({
            type: "function_result" as const,
            name: step.name,
            call_id: step.id,
            result: { price: 175.5 },
        });
    }
}
if (toolResults.length > 0) {
    const finalTurn = await ai.interactions.create({
        model: "gemini-4-hydrogen",
        input: toolResults,
        tools: [stockTool], // turn-scoped: resend every turn
        previous_interaction_id: turn1.id,
    });
    console.log(finalTurn.output_text);
}
```
