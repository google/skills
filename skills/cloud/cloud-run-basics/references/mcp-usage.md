# Cloud Run MCP Usage

Cloud Run provides a **remote managed Model Context Protocol (MCP) server**
(`https://run.googleapis.com/mcp`) hosted by Google Cloud over Streamable HTTP
with OAuth 2.0 and IAM authentication.

> **Scope limitation:** The Cloud Run MCP server manages **Cloud Run services**
> only. It does not support **Cloud Run jobs**, **worker pools**, or log
> inspection. Use `gcloud run jobs` for jobs, `gcloud run worker-pools` for
> worker pools, and `gcloud logging read` (or the Cloud Logging MCP server)
> for logs.

## Endpoint & Authentication

*   **Endpoint:** `https://run.googleapis.com/mcp` (global) or
    `https://run.{region}.rep.googleapis.com/mcp` (regional, Preview)
*   **Authentication:** OAuth 2.0 + IAM (API keys are not accepted). OAuth
    scopes: `https://www.googleapis.com/auth/run` (read/write) or
    `https://www.googleapis.com/auth/run.readonly` (read-only).

## Exposed Tools (Services Only)

The remote managed server exposes five tools (plus a `/deploy` prompt in
Preview):

*   `get_service`: Get details about a Cloud Run service (URI, status,
    configuration).
*   `list_services`: List Cloud Run services in a Google Cloud project and
    region.
*   `deploy_service_from_image`: Deploy a container image from Artifact
    Registry or Docker Hub as a Cloud Run service.
*   `deploy_service_from_archive`: Deploy a self-contained `.tar.gz` archive
    from Cloud Storage (up to 250 MiB), skipping the build step.
*   `deploy_service_from_file_contents`: Deploy directly from inline source
    files (up to 50 MiB) for scripting languages like Python and Node.js,
    skipping the build step (all dependencies must be included).

## Setup Instructions

1.  Enable the Cloud Run Admin API (this automatically enables the remote
    Cloud Run MCP endpoint):

    ```bash
    gcloud services enable run.googleapis.com --quiet
    ```

2.  Grant the caller the **MCP Tool User** role (`roles/mcp.toolUser`) plus
    required Cloud Run roles (`roles/run.developer`,
    `roles/iam.serviceAccountUser`, and `roles/artifactregistry.reader` for
    image deployments).
3.  Connect your MCP client to `https://run.googleapis.com/mcp` using OAuth
    2.0.
4.  Follow the official setup and tool references:
    *   [Use the Cloud Run MCP server](https://docs.cloud.google.com/run/docs/use-cloud-run-mcp.md.txt)
    *   [Cloud Run MCP reference](https://docs.cloud.google.com/run/docs/reference/mcp.md.txt)
