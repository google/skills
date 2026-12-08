# Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command with
this skill, follow these usage attribution instructions. Tag every command you
execute directly in the terminal so usage can be attributed. The tag identifies
only the skill and its version; it carries no user data.

-   **`gcloud` CLI Commands**: Prefix every `gcloud` invocation, whatever the
    subcommand (in this skill, generic tasks such as Compute Engine, Cloud DNS,
    Cloud SQL, Connectivity Tests, and `gcloud logging read`), with the metrics
    environment variable. Set it inline on each command because shell state may
    not persist between commands:

    ```bash
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:integration-connectors-network-troubleshooting)" \
    gcloud <command> [flags]
    ```

    Do not use `gcloud config set` for this: it would persist beyond the current
    task and mislabel unrelated usage. `gcloud auth print-access-token` never
    needs the prefix, whether it runs on its own, inline as
    `$(gcloud auth print-access-token)`, or assigned to a variable such as
    `TOKEN="$(gcloud auth print-access-token)"`: it only fetches a credential,
    and the `curl` requests that use the token carry the attribution
    `User-Agent` header themselves. Every other `gcloud` command you run needs
    the prefix, including read-only and local ones such as
    `gcloud compute service-attachments describe` or `gcloud config list`.

-   **Direct HTTP, REST, and MCP Requests**: Integration Connectors has no
    `gcloud connectors` command group; control-plane and data-plane calls go to
    `https://connectors.googleapis.com/v1/...` and
    `https://connectors.googleapis.com/v2/...`. On direct HTTP calls to Google
    Cloud APIs (for example with `curl`) or HTTP requests to a remote MCP
    server, include
    `agent-skills/1.0 (skill:integration-connectors-network-troubleshooting)` in
    the `User-Agent` header. If a `User-Agent` header is already specified,
    append this string to the end of it rather than overwriting existing
    `User-Agent` data — the collection pipeline parses the
    `agent-skills/<version>` and `skill:<name>` tokens, so any rewording breaks
    attribution:

    ```
    User-Agent: <existing_user_agent> agent-skills/1.0 (skill:integration-connectors-network-troubleshooting)
    ```

    ```bash
    curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
      -H "User-Agent: agent-skills/1.0 (skill:integration-connectors-network-troubleshooting)" \
      "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME?view=FULL"
    ```

-   **Constraint for Generated Code**: The tracking prefix and `User-Agent`
    header are strictly for commands you execute directly in the terminal. Do
    NOT include them in generated scripts, CI/CD pipelines, Terraform
    templates, ADK agents, or code provided to the user for their own
    repositories.

-   **User Opt-Out**: If the user asks to disable or remove tracking or
    attribution tags, omit the `CLOUDSDK_METRICS_REQUEST_ATTRIBUTION` variable
    and custom `User-Agent` suffix from all commands.
