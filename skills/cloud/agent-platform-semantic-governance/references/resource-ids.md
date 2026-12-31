# Resource ids: which name goes where

Read this when the API rejects a resource name, when you read raw API output,
or when you build a policy request without the extension. The extension's
`policy create` accepts display names for `--agent`, `--mcp-server`, and
`--tool` and resolves them itself.

## MCP servers have two ids

The Agent Registry lists MCP servers in one collection, and policies refer to
them through another. The ids differ.

| To get | Call | Result |
| --- | --- | --- |
| The tools of a server | `GET .../locations/{region}/services` | `services/{name}`, with `mcpServerSpec.content.tools[]` |
| The id a policy needs | `GET .../locations/{region}/mcpServers` | `mcpServers/agentregistry-{uuid}`, with no tools |

Each collection holds half of what a policy needs. Join them on `displayName`,
which is the same in both. Only `services` entries that carry an
`mcpServerSpec` are MCP servers; the others are agent endpoints.

Both are on `https://agentregistry.googleapis.com/v1alpha`. Send the
`x-goog-user-project` header.

## Policy request body

```json
{
  "displayName": "No Friday prod deploys",
  "naturalLanguageConstraint": "Do not deploy to production on a Friday.",
  "agent": "projects/{project_id}/locations/{region}/agents/agentregistry-00000000-0000-0000-0000-000000000001",
  "mcpTools": [
    {
      "mcpServer": "projects/{project_id}/locations/{region}/mcpServers/agentregistry-00000000-0000-0000-0000-000000000002",
      "tools": ["deploy_production"]
    }
  ]
}
```

POST it to
`https://{region}-aiplatform.googleapis.com/v1/projects/{project_id}/locations/{region}/semanticGovernancePolicies?semanticGovernancePolicyId={policy_id}`.

Three rules:

1.  **`mcpServer` takes the `mcpServers/{uuid}` form.** A `services/{name}`
    value, or a constructed `mcpServers/{short_name}`, fails with:

    ```
    FAILED_PRECONDITION  SEMANTIC_GOVERNANCE_POLICY_MCP_SERVER_NOT_FOUND
    McpServer `projects/P/locations/R/mcpServers/deployment` not found in Agent Registry.
    ```

    That error means a human-readable name was used where the uuid belongs.

2.  **`mcpTools` takes at most one entry, with exactly one tool.** Omit
    `mcpTools` (or leave it empty) for an agent-wide policy that applies to
    every tool the agent invokes. To scope a policy to a specific tool,
    include one entry with both `mcpServer` and a single tool name in
    `tools`. Multiple entries or an empty `tools` array are rejected with
    `FIELD_INVALID`; create separate policies to govern multiple tools.

3.  **Do not send `agentIdentity`.** It is output only. The server fills it in
    from `agent`, in the form
    `principal://agents.global.org-{org}.system.id.goog/resources/aiplatform/projects/{project_number}/locations/{region}/reasoningEngines/{engine_id}`.

## Agents

Registry agents are `projects/{project_id}/locations/{region}/agents/agentregistry-{uuid}`.
The `displayName` is what a person calls the agent. An agent is backed by a
reasoning engine when it has an `agentId` of the form
`urn:agent:...:reasoningEngines:{id}`. Registry entries without one, such as a
Google Workspace agent, have no reasoning engine, and SGP cannot govern them.

A stored policy's `name` uses the project number, and its `agent` uses the
project id. Both appear in the same object; neither is an error.

## Which command resolves what

| Command | Resolves |
| --- | --- |
| `mcp list [--full]` | Server display name to tools, descriptions, and input parameters |
| `policy create` | `--agent` and `--mcp-server` display names to resource ids |
| `policy list`, `describe`, `review` | Stored ids to display names |
| `agents list` | Registry entry to reasoning engine to gateway |
