---
name: google-ads-api-mcp-setup
description: >-
  Guides developers through installing and configuring the official open-source
  Google Ads MCP Server (local stdio or Cloud Run HTTP). Use when a user wants
  to connect an AI assistant (such as Antigravity, Gemini CLI, Claude, or
  Cursor) to Google Ads for reporting, metadata discovery, and guarded asset,
  video upload, and label mutations. Don't use for writing Google Ads API
  client-library or raw REST code (use google-ads-api-quickstart instead) or
  for diagnosing account performance issues once MCP is configured (use
  google-ads-api-account-diagnostics instead).
compatibility: Python 3.10+, pipx
metadata:
  author: google-ads-api-team
  version: "1.2.2"
  publisher: google
  category: GoogleAds
---
# Google Ads API MCP Server Installation

This skill guides developers through installing, authenticating, and
integrating the official open-source **[Google Ads Model Context Protocol (MCP)
Server](https://github.com/googleads/google-ads-mcp)** (`google-ads-mcp`)
locally over `stdio` or remotely on Cloud Run over `streamable-http`.

## System Requirements & Compatibility (Agent Action: State Prerequisites)

When answering questions about installing or setting up the MCP server, you
**MUST** explicitly state that **Python 3.10+** and **`pipx`** are required
prerequisites (plus the [Google Cloud CLI (`gcloud`
CLI)](https://docs.cloud.google.com/sdk/docs/install-sdk.md) to generate
user Application Default Credentials for local `stdio` mode, and outbound HTTPS
access to `googleads.googleapis.com` and PyPI).

## Prerequisites: Google Cloud Project & Authentication Mode

> [!WARNING]
> **Google Cloud Project Access Level:** The server requires a Google Cloud
> project with the Google Ads API enabled. Enabling the API grants **Test
> access** (test accounts only). To access production accounts, the project
> owning your OAuth client or service account must hold **Explorer**,
> **Basic**, or **Standard** access on the [Google Ads API Overview
> page](https://console.cloud.google.com/google/ads-apis/overview); otherwise
> production calls fail with
> `AuthorizationError.CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION`. Developer
> tokens (`GOOGLE_ADS_DEVELOPER_TOKEN`) were sunset on September 9, 2026 and
> are not used.
>
> If the user does not yet have an API-enabled Google Cloud project or an
> OAuth 2.0 client JSON file, transition to the **`google-ads-api-quickstart`**
> skill first to create them, then return here.

Choose the authentication model that matches the deployment mode:

*   **Local `stdio` mode (recommended for single-user desktop/IDE setups):**
    Uses **Application Default Credentials (ADC)** via `google.auth.default()`
    with the `https://www.googleapis.com/auth/adwords` scope (user OAuth ADC
    from `gcloud auth application-default login` or a service account), plus
    `GOOGLE_CLOUD_PROJECT` and optional `GOOGLE_ADS_LOGIN_CUSTOMER_ID`.
*   **Remote `streamable-http` mode (Cloud Run / shared service):** Uses
    FastMCP's OAuth 2.0 proxy with a **Web application** OAuth client
    (`GOOGLE_ADS_MCP_OAUTH_CLIENT_ID` and
    `GOOGLE_ADS_MCP_OAUTH_CLIENT_SECRET`).

> [!IMPORTANT]
> **Do NOT use legacy client-library env vars:** `google-ads-mcp` ignores
> `GOOGLE_ADS_CLIENT_ID`, `GOOGLE_ADS_CLIENT_SECRET`,
> `GOOGLE_ADS_REFRESH_TOKEN`, and `GOOGLE_PROJECT_ID`.
> `GOOGLE_ADS_DEVELOPER_TOKEN` was sunset on September 9, 2026 and is not used
> by the API—do not set any of them. Local `stdio` authentication reads ADC
> (`GOOGLE_APPLICATION_CREDENTIALS` or default `gcloud` CLI ADC) and
> `GOOGLE_CLOUD_PROJECT`.

## Step 1: Prepare Credentials (Local `stdio` Mode)

1.  **Generate User ADC with the Google Ads Scope:** Run the `gcloud` CLI with
    an OAuth 2.0 **Desktop app** (`"installed"`) client secret JSON file from
    the API-enabled Google Cloud project (Web application JSON files are
    rejected):

    ```bash
    gcloud auth application-default login \
      --scopes=https://www.googleapis.com/auth/adwords,https://www.googleapis.com/auth/cloud-platform \
      --client-id-file=PATH_TO_CLIENT_SECRET_JSON
    ```

    Copy the saved file path printed as `Credentials saved to file:
    [PATH_TO_CREDENTIALS_JSON]` (typically
    `~/.config/gcloud/application_default_credentials.json` on Linux/macOS; see
    the [Application Default Credentials
    guide](https://docs.cloud.google.com/docs/authentication/application-default-credentials.md)).
    Run `gcloud auth application-default set-quota-project PROJECT_ID` (or set
    `GOOGLE_CLOUD_QUOTA_PROJECT`) if `quota_project_id` is missing or wrong.

    *Service account alternative:* Add the service account email as a user in
    Google Ads (**Admin > Access and security > Users**) to avoid
    `USER_PERMISSION_DENIED`, then point `GOOGLE_APPLICATION_CREDENTIALS` to a
    service account key JSON file or run `gcloud auth application-default login
    --impersonate-service-account=SERVICE_ACCOUNT_EMAIL` (omit
    `--client-id-file`).

2.  **Verify Account IDs:**
    *   **Client Customer ID:** 10 digits, **no hyphens** (e.g., `1234567890`,
        not `123-456-7890`).
    *   **Login Customer ID (Optional; required for Manager Account / MCC
        hierarchies):** 10-digit Manager Account ID, **no hyphens**
        (`GOOGLE_ADS_LOGIN_CUSTOMER_ID`).

## Step 2: Install Prerequisites (Python 3.10+ & `pipx`)

Verify prerequisites before proposing installation commands:

1.  Check Python version: `python3 --version` (must be `3.10+`).
2.  Check `pipx`: `pipx --version`.

If `pipx` is missing, propose the OS-appropriate install command:

*   **macOS:** `brew install pipx && pipx ensurepath` (or `pip install pipx &&
    pipx ensurepath`)
*   **Windows (PowerShell):** `scoop install pipx` (or `pip install pipx &&
    pipx ensurepath`)
*   **Linux (Ubuntu/Debian):** `sudo apt install pipx && pipx ensurepath`

After running `pipx ensurepath`, instruct the user to restart their terminal or
reload their shell profile before proceeding to Step 3.

## Step 3: Install and Verify the Google Ads MCP Server

By default, install the stable release from PyPI. Only install from GitHub if
the user explicitly requests the development version:

```bash
# Stable release from PyPI (default)
pipx install google-ads-mcp

# Development version from GitHub (only if explicitly requested)
pipx install git+https://github.com/googleads/google-ads-mcp.git
```

### Verification Phase (Do NOT Run `--help`)

> [!CAUTION]
> **Never run `google-ads-mcp --help` to verify installation.** The server
> entrypoint parses no CLI flags; invoking `google-ads-mcp --help` immediately
> starts the `stdio` MCP server and blocks indefinitely waiting on `stdin`.

Verify installation non-blockingly instead:

```bash
# macOS / Linux
pipx list
which google-ads-mcp
```

```powershell
# Windows (PowerShell)
pipx list
Get-Command google-ads-mcp
```

Confirm `google-ads-mcp` appears in `pipx list`. If `which google-ads-mcp` (or
`Get-Command google-ads-mcp` on Windows) returns nothing, check
`~/.local/bin/google-ads-mcp` on macOS/Linux (`ls
~/.local/bin/google-ads-mcp`) and reload your shell configuration (`source
~/.bashrc` or `source ~/.zshrc`), or restart your terminal/PowerShell session so
the `pipx` bin directory is on `PATH`.

### Communication Protocol: Stdio Transport

> [!IMPORTANT]
> **Mandatory Agent Directive (Installation & Protocol Checklist):**
> When a user asks how to install, download, or set up the official Google Ads
> MCP server, your response **MUST** systematically include all of the
> following:
> 1. [ ] **State Prerequisites:** Explicitly state that **Python 3.10+** and
>    **`pipx`** are required prerequisites.
> 2. [ ] **Provide Official Install Command:** Direct the developer to install
>    the official `google-ads-mcp` package using `pipx install google-ads-mcp`.
>    Do not suggest third-party unvetted servers.
> 3. [ ] **Explain Stdio Transport:** Explicitly state that the MCP server
>    communicates via the **Model Context Protocol (MCP)** using **standard
>    input/output (`stdio`) transport** (the host client launches it as a
>    subprocess using stdin/stdout piping with no network ports; all logs go to
>    `stderr`, never `stdout`).
> 4. [ ] **Safe Verification:** Use `pipx list` / `which google-ads-mcp` (never
>    `google-ads-mcp --help`).

## Step 4: Configure Environment Variables

Configure environment variables in one of two ways (and **never** recommend
hardcoding credentials inside the MCP server's Python source scripts):

*   **Method A (Recommended):** Pass variables in the MCP client's JSON
    configuration `env` object so isolated IDEs inherit them reliably.
*   **Method B (Alternative):** Export variables in your shell profile
    (`~/.bashrc`, `~/.zshrc`, or Windows Environment Variables).

### Local `stdio` Environment Variables

| Variable | Description | Requirement / Format |
|---|---|---|
| `GOOGLE_CLOUD_PROJECT` | Default Google Cloud project context in `google-auth` (ADC quota billing `x-goog-user-project` uses `quota_project_id` in the ADC JSON or `GOOGLE_CLOUD_QUOTA_PROJECT`). | Recommended / Alphanumeric project ID |
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to ADC JSON from `gcloud auth application-default login` (optional if using default `~/.config/gcloud/application_default_credentials.json`) or a service account key JSON. | Required unless default ADC exists / File path |
| `GOOGLE_ADS_LOGIN_CUSTOMER_ID` | Manager Account (MCC) ID when accessing client accounts via a manager hierarchy. | Optional (required for MCC) / 10 digits, no hyphens |
| `GOOGLE_ADS_MCP_TOOLS_CONFIG` | Path to a custom `tools_config.yaml` (e.g., to enforce read-only mode or customize namespace prefixes). | Optional / File path |

### Remote `streamable-http` (Cloud Run) Environment Variables

For the full remote variable reference, see the [Google Ads MCP Server
guide](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server.md).
Key settings and gotchas:

*   **Required:** `GOOGLE_ADS_MCP_OAUTH_CLIENT_ID`,
    `GOOGLE_ADS_MCP_OAUTH_CLIENT_SECRET` (via Secret Manager `--set-secrets`),
    and `GOOGLE_ADS_MCP_BASE_URL` (Cloud Run `https://...` URL, no `/mcp`
    suffix).
*   **Multi-instance / scaling:** `GOOGLE_ADS_MCP_JWT_SIGNING_KEY` (Secret
    Manager) and `GOOGLE_ADS_MCP_STORAGE_TYPE` (`redis` or `firestore`; pair
    with optional `GOOGLE_ADS_MCP_STORAGE_ENCRYPTION_KEY` when using an explicit
    storage backend so rotating fallback secrets does not invalidate tokens).
*   **Omit:** `FASTMCP_HOST` (server binds `0.0.0.0` on `PORT`, default `8080`)
    and `GOOGLE_PROJECT_ID`.

### Method B: Shell Profile Example (Local `stdio`)

```bash
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/application_default_credentials.json"
# Optional: required only for Manager Account (MCC) hierarchies
export GOOGLE_ADS_LOGIN_CUSTOMER_ID="YOUR_MANAGER_ACCOUNT_ID"
```

## Step 5: Integrate with Your AI Developer Tool (Local `stdio`)

### 1. Claude Desktop

> [!IMPORTANT]
> **Mandatory Agent Directive (Claude Desktop Configuration Checklist):**
> When a user asks how to configure Claude Desktop for the Google Ads MCP
> server, your response **MUST** include:
> 1. [ ] **OS-Specific Paths:** Explicitly list **macOS**
>    (`~/Library/Application Support/Claude/claude_desktop_config.json`) and
>    **Windows** (`%APPDATA%\Claude\claude_desktop_config.json`), plus Linux
>    (`~/.config/Claude/claude_desktop_config.json`).
> 2. [ ] **Valid JSON Config:** Provide the full JSON block using `"command":
>    "pipx"` and `"args": ["run", "google-ads-mcp"]`.
> 3. [ ] **ADC Auth Env Vars:** Configure `GOOGLE_CLOUD_PROJECT` and
>    `GOOGLE_APPLICATION_CREDENTIALS` (from `gcloud auth application-default
>    login` with the `adwords` scope) plus optional
>    `GOOGLE_ADS_LOGIN_CUSTOMER_ID`. Do **not** include
>    `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_PROJECT_ID`, `GOOGLE_ADS_CLIENT_ID`,
>    `GOOGLE_ADS_CLIENT_SECRET`, or `GOOGLE_ADS_REFRESH_TOKEN`.

```json
{
  "mcpServers": {
    "google-ads": {
      "command": "pipx",
      "args": [
        "run",
        "google-ads-mcp"
      ],
      "env": {
        "GOOGLE_CLOUD_PROJECT": "YOUR_PROJECT_ID",
        "GOOGLE_APPLICATION_CREDENTIALS": "PATH_TO_CREDENTIALS_JSON",
        "GOOGLE_ADS_LOGIN_CUSTOMER_ID": "YOUR_MANAGER_ACCOUNT_ID_IF_APPLICABLE"
      }
    }
  }
}
```

*(Note: Omit `GOOGLE_ADS_LOGIN_CUSTOMER_ID` if you are not using a manager
account. You can omit `GOOGLE_APPLICATION_CREDENTIALS` if you use the default
`gcloud` CLI ADC location, though setting it explicitly avoids isolated-app
environment issues. For faster startup, install once with `pipx install
google-ads-mcp` and use `"command": "google-ads-mcp"` with `"args": []`. For
**Claude Code CLI**, do not use `claude_desktop_config.json`; configure
`~/.claude.json` or project `.mcp.json`, or register the server with `claude mcp
add`.)*

### 2. Cursor AI Editor

1.  Open Cursor and navigate to **Settings > Features > MCP**.
2.  Click **+ New MCP Server** (or edit `.cursor/mcp.json`).
3.  Configure:
    *   **Name:** `google-ads`
    *   **Type:** `stdio`
    *   **Command:** `pipx run google-ads-mcp`
4.  Add environment variables (after running `gcloud auth application-default
    login` with the `adwords` scope):
    *   `GOOGLE_CLOUD_PROJECT`
    *   `GOOGLE_APPLICATION_CREDENTIALS` *(path to your ADC or service account
        JSON file)*
    *   `GOOGLE_ADS_LOGIN_CUSTOMER_ID` *(optional; required for manager
        hierarchies)*
5.  Click **Save** and restart Cursor.

### 3. Google Antigravity IDE & CLI

When answering questions about connecting the Google Ads MCP server to Google
Antigravity, explicitly cover all four points:

*   **ADC Environment Setup:** Configure `GOOGLE_CLOUD_PROJECT`,
    `GOOGLE_APPLICATION_CREDENTIALS` (from `gcloud auth application-default
    login` with the `adwords` scope), and optional
    `GOOGLE_ADS_LOGIN_CUSTOMER_ID` in `~/.gemini/config/mcp_config.json` (or
    your shell environment). Do **not** use `GOOGLE_PROJECT_ID` or
    `GOOGLE_ADS_CLIENT_ID`.
*   **Server Registration:** Register the server in
    `~/.gemini/config/mcp_config.json` using standard `stdio` integration
    (`"command": "pipx"`, `"args": ["run", "google-ads-mcp"]`).
*   **Automatic Tool Discovery:** Antigravity uses the **Model Context Protocol
    (MCP)** to discover the server's tools automatically once connected.
*   **No Custom Compilation:** Because Antigravity natively supports MCP, it
    does **not** require compiling a custom plugin or extension to use the MCP
    server.

To verify activation in the Antigravity CLI, run `agy` and then enter `/mcp` to
confirm `google-ads-mcp` appears in the active server list.

## Step 5.5: Deployment on Cloud Run (Remote `streamable-http`)

Host the server on Cloud Run to share it across users or connect web-based AI
clients over `streamable-http`. Follow the [Google Ads MCP Server Cloud Run
guide](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server.md)
for the standard Artifact Registry, Cloud Build, and `gcloud run deploy` steps
(with the [`gcloud`
CLI](https://docs.cloud.google.com/sdk/docs/install-sdk.md) and [Cloud Run
Secret Manager
integration](https://docs.cloud.google.com/run/docs/configuring/services/secrets.md)).

### 1. Critical Cloud Run & OAuth Gotchas

Apply these safeguards and OAuth proxy requirements when configuring Cloud Run:

*   **OAuth 2.0 Web Client & Callback URI:** Create an OAuth 2.0 **Web
    application** client in your API-enabled project with the
    `https://www.googleapis.com/auth/adwords` scope (and Test users if the
    consent screen status is **Testing**). After Cloud Run assigns a service
    URL, set `GOOGLE_ADS_MCP_BASE_URL=https://CLOUD_RUN_SERVICE_URL` (no `/mcp`
    suffix) and register `https://CLOUD_RUN_SERVICE_URL/auth/callback` under
    **Authorized redirect URIs** (`CLOUD_RUN_SERVICE_URL` here and below is the
    hostname only, e.g., `google-ads-mcp-xyz-uc.a.run.app`, without `https://`).
    FastMCP's `GoogleProvider` is an OAuth proxy (`/auth/callback`) that handles
    client callbacks via Dynamic Client Registration or CIMD; omitting
    `/auth/callback` causes `redirect_uri_mismatch`.
*   **Secrets via Secret Manager Only:** Store
    `GOOGLE_ADS_MCP_OAUTH_CLIENT_SECRET` and `GOOGLE_ADS_MCP_JWT_SIGNING_KEY` in
    Secret Manager, grant `roles/secretmanager.secretAccessor` to the Cloud Run
    service account, and pass them via `--set-secrets` (never plaintext
    `--set-env-vars`; missing secrets or Identity and Access Management (IAM)
    grants fail deployment). Pass `GOOGLE_ADS_MCP_OAUTH_CLIENT_ID` via
    `--set-env-vars`.
*   **Storage & Instance Scaling:** Pass `--max-instances=1` for single-instance
    testing with FastMCP's default container-local (or `memory`) storage. For
    multi-instance production, configure `GOOGLE_ADS_MCP_STORAGE_TYPE` as
    `redis` (`GOOGLE_ADS_MCP_STORAGE_REDIS_URL`, with `py-key-value-aio[redis]`
    in a custom `Dockerfile`) or `firestore` (`.[firestore]` installed, a
    pre-created Firestore database—not provisioned automatically—and
    `roles/datastore.user` on the Cloud Run service account; plan periodic
    cleanup or use Redis because `py-key-value-aio` does not delete expired
    Firestore documents).
*   **Omit Obsolete Variables:** Do **not** set `FASTMCP_HOST` (the server binds
    `0.0.0.0` on `PORT`, default `8080`) or unused `GOOGLE_PROJECT_ID`.

> [!CAUTION]
> **Critical Security Warning:** **Never** deploy with
> `--allow-unauthenticated` unless **both** `GOOGLE_ADS_MCP_OAUTH_CLIENT_ID`
> and `GOOGLE_ADS_MCP_OAUTH_CLIENT_SECRET` are set. Without them, the server
> does not enforce per-user OAuth and falls back to Application Default
> Credentials (ADC), exposing the container's service account credentials to
> unauthenticated callers.

### 2. Configure Remote HTTP MCP Clients (Client-Specific URL Keys)

Client JSON keys for Streamable HTTP endpoints:

*   **Gemini CLI (`~/.gemini/settings.json`):** Use `"httpUrl"`:
    ```json
    {
      "mcpServers": {
        "google-ads-mcp": {
          "httpUrl": "https://CLOUD_RUN_SERVICE_URL/mcp"
        }
      }
    }
    ```
*   **Google Antigravity (`~/.gemini/config/mcp_config.json`):** Use
    `"serverUrl"` (compatible across older and current Antigravity builds;
    newer builds also accept `"url"`, while `"httpUrl"` is not accepted):
    ```json
    {
      "mcpServers": {
        "google-ads-mcp": {
          "serverUrl": "https://CLOUD_RUN_SERVICE_URL/mcp"
        }
      }
    }
    ```
*   **Cursor (`.cursor/mcp.json`):** Use `"url":
    "https://CLOUD_RUN_SERVICE_URL/mcp"`.
*   **Claude / ChatGPT:** Add a custom connector pointing to
    `https://CLOUD_RUN_SERVICE_URL/mcp` and leave the optional OAuth Client ID
    and Client secret fields blank (FastMCP's `GoogleProvider` handles client
    auth via Dynamic Client Registration at `/register`; entering
    `GOOGLE_ADS_MCP_OAUTH_CLIENT_SECRET` in a client exposes the server secret
    and breaks token exchange).

## Step 6: Verify the Integration

### 1. Check Server Status in Your Chosen Client

Verify connectivity directly in the client you configured (do **not** require
Cursor or Claude Desktop users to install or run the Antigravity CLI `agy`):

*   **Cursor:** Confirm the green status dot appears next to `google-ads` under
    **Settings > Features > MCP**.
*   **Claude Desktop:** Restart Claude Desktop and confirm the Google Ads MCP
    tools appear in the chat tools menu (if missing, check
    `~/Library/Logs/Claude/mcp.log` on macOS or
    `%APPDATA%\Claude\Logs\mcp.log` on Windows).
*   **Google Antigravity CLI:** Run `agy` and execute `/mcp` to confirm
    `google-ads-mcp` is listed.

### 2. Run a Natural-Language Test Query

Submit a natural-language prompt in your AI assistant (replacing `1234567890`
with your 10-digit Customer ID, no hyphens):

*   *"Retrieve all campaigns from account 1234567890."*

On success, the assistant autonomously discovers the MCP tools, executes the
query without requiring manual REST or client library code, and presents the
results in a readable Markdown table (for example, Campaign Name, ID, Status,
and Budget).

### 3. Common Troubleshooting

*   **Isolated IDE Environment:** GUI apps (Cursor, Claude Desktop) often do
    not inherit shell RC files. Set `GOOGLE_CLOUD_PROJECT`,
    `GOOGLE_APPLICATION_CREDENTIALS`, and `GOOGLE_ADS_LOGIN_CUSTOMER_ID`
    directly in the client's MCP JSON `env` block, then completely restart the
    client.
*   **`spawn pipx ENOENT`:** `pipx` is not on the IDE's `PATH`. Set `"command"`
    to the absolute path from `which pipx` (e.g., `/opt/homebrew/bin/pipx` or
    `~/.local/bin/pipx`).
*   **`CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION`:** The Google Cloud project
    owning your OAuth client only has Test access; target a Google Ads test
    account or apply for Explorer, Basic, or Standard access.
*   **`USER_PERMISSION_DENIED`:** Set `GOOGLE_ADS_LOGIN_CUSTOMER_ID` to your
    10-digit Manager Account (MCC) ID.

## Step 7: Available MCP Tools, Reference Resources & Usage Guide

> [!IMPORTANT]
> **Mandatory Agent Directive (Tool Explanation Checklist):**
> When a user asks what tools the Google Ads MCP server provides or how to use
> them, read [references/tools.md](references/tools.md) first and
> systematically include:
> 1. [ ] **List Core Tools:** Explicitly name all three read tools
>    (`customers_list_accessible_customers` / `list_accessible_customers`,
>    `metadata_get_resource_metadata` / `get_resource_metadata`,
>    `search_search` / `search`) and all four partial mutate tools
>    (`assets_create_asset`, `assets_upload_video_asset`,
>    `labels_manage_labels`, `labels_manage_label_associations`).
> 2. [ ] **Define Accurate Purpose & Arguments:** Note that
>    `customers_list_accessible_customers` returns **customer IDs only** (not
>    account names), and `search_search` (`search`) takes structured parameters
>    (`customer_id`, `resource`, `fields`, plus optional `conditions`,
>    `orderings`, `limit`, `login_customer_id`) rather than a raw GAQL string.
> 3. [ ] **State Read and Partial Mutate Scope:** Clarify that the server
>    supports read operations and guarded partial mutate operations (standalone
>    asset creation, local video uploads, and label management via two-step
>    propose-and-confirm validation with `validate_only` + SHA-256 `checksum`),
>    cannot modify campaigns/budgets/bids or link assets, and can be locked to
>    strictly read-only mode via `tools_config.yaml`.

For full tool arguments, the propose-and-confirm workflow, the four built-in
`resource://` reference resources, and `tools_config.yaml` read-only
configuration, see [references/tools.md](references/tools.md).

## Optional: Pair with the Developer Knowledge MCP Server

Pair `google-ads-mcp` (live account queries and guarded asset, video upload,
and label mutations) with the remote
[Developer Knowledge MCP server](https://developers.google.com/knowledge/mcp#configure-ide)
(`https://developerknowledge.googleapis.com/mcp`) and the
[`retrieving-developer-knowledge`](https://developers.google.com/knowledge/mcp#agent-skill)
skill to search official public Google Ads API docs on `developers.google.com`
with the `search_documents`, `get_documents`, and `answer_query` tools.
