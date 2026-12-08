# Google Cloud plugin

Skills, safety guardrails and live documentation that help AI coding agents
build on Google Cloud. Built on the open
[Agent Plugins specification](https://agent-plugins.org/), it bundles:

-   **Skills** for `gcloud`, authentication, onboarding and Google Cloud
    operator.
-   **Developer Knowledge** (MCP server): answers from Google's developer
    documentation.
-   **Google Cloud operator** (MCP server): designs, reviews, operates and
    troubleshoots infrastructure in your projects.

--------------------------------------------------------------------------------

## Installation

### Antigravity

-   **Marketplace:** in Antigravity 2.0, open **Customizations > Marketplace**,
    search for "Google Cloud" and click **Add**.
-   **CLI:**

    ```bash
    agy plugin install google-cloud
    ```

**Next:** [Setup](#setup): sign in to Google Cloud and connect
Google Cloud operator.

### Claude Code

1.  Install the plugin:

    ```bash
    claude plugin marketplace add google/skills
    claude plugin install google-cloud@google-plugins
    ```

Works on native Windows too; no WSL needed.

**Next:** [Setup](#setup): sign in to Google Cloud and connect
Google Cloud operator.

### Codex CLI and Desktop

1.  Install the plugin:

    ```bash
    codex plugin marketplace add google/skills
    codex plugin add google-cloud@google-plugins
    ```

    No `codex` command on macOS? The ChatGPT app includes one:
    `/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex`.

1.  Connect the plugin's two servers. Codex doesn't run the plugin's sign-in
    helper on its own, so this adds the servers to `~/.codex/config.toml`.

    -   macOS, Linux, WSL or Git Bash:

        ```bash
        bash "${CODEX_HOME:-$HOME/.codex}"/plugins/cache/*/google-cloud/*/com.google.codex-config/setup
        ```

    -   Windows PowerShell:

        ```powershell
        & (Get-ChildItem "$(if ($env:CODEX_HOME) { $env:CODEX_HOME } else { "$env:USERPROFILE\.codex" })\plugins\cache\*\google-cloud\*\com.google.codex-config\setup.cmd" | Select-Object -Last 1).FullName
        ```

    It prints `Codex config updated`. If it fails, it says why and prints the
    settings to add to `config.toml` yourself.

    -   Run it again after each plugin update.
    -   What it changes: [How the servers sign in](#how-the-servers-sign-in).
    -   It uses Codex's folder: `CODEX_HOME` if you set it, otherwise
        `~/.codex` (`%USERPROFILE%\.codex` on Windows).
    -   Git Bash with a `$HOME` other than `%USERPROFILE%`: run this first,
        then the command above:

        ```bash
        export CODEX_HOME="$(cygpath -u "$USERPROFILE")/.codex"
        ```

**Next:** [Setup](#setup): sign in to Google Cloud and connect
Google Cloud operator.

### OpenCode

1.  On Windows, enable long paths in Git first. OpenCode clones the whole
    repository, and some of its files have paths longer than Windows allows
    by default:

    ```powershell
    git config --global core.longpaths true
    ```

2.  Install the plugin:

    ```bash
    opencode plugin add 'github:google/skills#main::path:plugins/cloud/google-cloud'
    ```

    This adds it to your global `~/.config/opencode/opencode.json(c)`, so it
    works in the terminal, the desktop app and the web UI. Restart OpenCode.

To update the plugin, remove it and add it again; `opencode plugin update`
doesn't fetch a newer version:

```bash
opencode plugin remove 'github:google/skills#main::path:plugins/cloud/google-cloud'
opencode plugin add 'github:google/skills#main::path:plugins/cloud/google-cloud'
```

**Next:** [Setup](#setup): sign in to Google Cloud and connect
Google Cloud operator.

### Pi

1.  Clone just the plugin folder of the Google Agent Skills repository, then
    install it as a Pi package:

    ```bash
    git clone --depth 1 --filter=blob:none --sparse https://github.com/google/skills
    git -C skills sparse-checkout set plugins/cloud/google-cloud
    pi install ./skills/plugins/cloud/google-cloud
    ```

    Add `--local` to install it for the current project only, and `--approve`
    if Pi says the project isn't trusted. Restart Pi, or run `/reload` in a
    running session.

To update the plugin, pull the clone, then restart Pi or run `/reload`:

```bash
git -C skills pull
```

**Next:** [Setup](#setup): sign in to Google Cloud and connect
Google Cloud operator.

--------------------------------------------------------------------------------

## Setup

New to Google Cloud? Ask your agent to get you started: the
`google-cloud-recipe-onboarding` skill sets up `gcloud`, an account and a
project with you.

1.  Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install)
    (`gcloud`).

1.  Sign in, and turn on Developer Knowledge in a project you use:

    ```bash
    gcloud auth login
    gcloud auth application-default login
    gcloud auth application-default set-quota-project <YOUR_PROJECT_ID>
    gcloud services enable developerknowledge.googleapis.com --project=<YOUR_PROJECT_ID>
    ```

    -   `gcloud auth login`: for the `gcloud` commands the skills run.
    -   `gcloud auth application-default login`: for the two MCP servers.
    -   The last two: Developer Knowledge uses that project for API quota
        attribution (the API is free to use). You need
        `serviceusage.services.use` there (Owners and Editors have it).
    -   Google Cloud operator needs neither. You get a personal operator agent
        in each organization you work in, if its admins turned Google Cloud
        operator on.

1.  Restart your agent and ask it to **set up Google Cloud operator**. It finds
    your project's organization, finds or helps you create your operator agent,
    and tests the connection.

    To create the agent yourself, open this page with the same account, then
    click **Get started** and **Create agent**:
    `https://console.cloud.google.com/autocloud/agent/create?organizationId=<YOUR_ORGANIZATION_ID>`

    Your agent keeps things between sessions only while its memory is on, and
    a new agent can start with it off. To turn it on, open **Gemini** >
    **Customize** in the Google Cloud console, tick **Turn on memory** and
    click **Save**:
    `https://console.cloud.google.com/autocloud/agent/edit?organizationId=<YOUR_ORGANIZATION_ID>`
    Sharing your Google Cloud context with the agent needs it.

1.  Ask as you normally would. For example:

    -   "Which Compute Engine VMs are running in project <YOUR_PROJECT_ID>?"
    -   "Why did my Cloud Run deploy fail?"
    -   "Review this Terraform before I apply it."

    Questions about your live resources go to your operator agent;
    documentation questions go to Developer Knowledge.

--------------------------------------------------------------------------------

## Plugin in Action

Say you're new to Google Cloud and ask your agent:

> *I'm brand new to this platform, and I need to get an account and a first
> project with billing set up. Then, I need my local machine authenticated so a
> script that I'm writing can call the APIs as a service identity instead of as
> me.*

1.  **Checks your environment:** whether `gcloud` is installed, and which
    projects and organizations you already have.
2.  **Reviews the risks:** IAM best practices, such as avoiding leaked keys or
    keys committed to git.
3.  **Plans with you:** outlines the steps and asks before changing any
    resources.

--------------------------------------------------------------------------------

## What's Included

### Bundled Skills

-   **[gcloud](./skills/gcloud)**: validation, best practices and guardrails
    for `gcloud` commands.
-   **[google-cloud-recipe-auth](./skills/google-cloud-recipe-auth)**:
    authentication, credential choice and service identities.
-   **[google-cloud-recipe-onboarding](./skills/google-cloud-recipe-onboarding)**:
    your first project: account, billing and `gcloud`.
-   **[finding-google-skills](./skills/finding-google-skills)**: finds and
    installs more specialized skills from the Google Agent Skills repo.
-   **[retrieving-developer-knowledge](./skills/retrieving-developer-knowledge)**:
    answers grounded in official Google documentation.
-   **[cloud-operator](./skills/cloud-operator)**: sends requests about your
    projects (questions, architecture, Terraform and Kubernetes review,
    rollouts, incidents, cost) to Google Cloud operator.
-   **[cloud-operator-setup](./skills/cloud-operator-setup)**: finds your
    project's organization, checks or creates your operator agent there, then
    offers to share your Google Cloud context with it.
-   **[cloud-operator-admin-setup](./skills/cloud-operator-admin-setup)**:
    helps an organization administrator turn Google Cloud operator on or off and
    set its organization-wide controls, with gcloud or in the Google Cloud
    console.
-   **[cloud-operator-share-context](./skills/cloud-operator-share-context)**:
    copies Google Cloud context you already have (environments, preferences,
    runbooks) into your operator agent's memory, with your approval. It needs
    memory turned on for your agent ([Setup](#setup), step 3). In a client
    without built-in memory, it asks before adding one line to your personal
    instruction file, so that the offer isn't repeated.

### MCP Servers

| Server | Name | What it does | Endpoint |
| :--- | :--- | :--- | :--- |
| [Developer Knowledge](https://developers.google.com/knowledge/mcp) | `developer-knowledge` | Up-to-date grounding in official Google developer documentation | `https://developerknowledge.googleapis.com/mcp` |
| Google Cloud operator | `google-cloud-operator` | The `ask_cloud_operator`, `search_operator_sessions` and `fetch_operator_session` tools: hand Google Cloud work to your operator agent in the project's organization, which sees your live resources, logs, metrics, billing and policies. Calls can run for up to 20 minutes | `https://geminicloudassist.googleapis.com/mcp/gemini` |

Each agent reads the servers from its own file: `mcp.json` (Agent Plugins
clients), `.mcp.json` (Claude Code), `mcp_config.json` (Antigravity),
`gemini-extension.json` (Gemini CLI),
`com.google.opencode-config/mcp.json` (OpenCode) and
`com.google.pi-config/mcp.json` (Pi).

#### How the servers sign in

Both servers use your Google credentials (Application Default Credentials).
The plugin's `scripts/adc-headers` (`scripts/adc-headers.cmd` on Windows) gets
the token when a server connects. When both servers start at the same time,
the second reuses the token the first one just got, instead of asking gcloud
again.

-   **Claude Code** runs it for you.
-   **Codex** needs [Codex step 2](#codex-cli-and-desktop), which adds to
    `~/.codex/config.toml` the settings in
    [com.google.codex-config/config.json](./com.google.codex-config/config.json):
    -   each server's URL and sign-in helper;
    -   Google Cloud operator's `X-Goog-Api-Client` header and a 20-minute
        timeout;
    -   `mcp_optional_startup_grace_ms = 0`, so Codex waits for the servers to
        start.

    Your other settings stay as they are. Codex runs the helper without
    `CLOUDSDK_CONFIG` or `GOOGLE_APPLICATION_CREDENTIALS`, so it uses gcloud's
    default credentials. If you set Codex up by hand before, you can delete
    `~/.codex/bin/adc-headers` (`%USERPROFILE%\.codex\bin\adc-headers.cmd` on
    Windows).

In OpenCode and Pi, the plugin's code in `src/` (named by `package.json`) adds
the servers from that client's file, the skills and the routing rule. It runs
the same helper and renews the token every 30 minutes, but never during a
running Google Cloud operator call.

### Routing Rules

-   **[google-cloud-discovery.md](./rules/google-cloud-discovery.md)**:
    always-on map that points the agent to deeper product skills (such as
    `gke-*`, `agent-platform-*`, `google-cloud-waf-*` and `<product>-basics`)
    when a task needs them.

--------------------------------------------------------------------------------

## Network, Sandbox, and Permission Requirements

In a sandbox or behind a firewall or proxy, allow these URLs and commands.

> [!NOTE]
>
> -   The core skills (`gcloud`, `google-cloud-recipe-auth`,
>     `google-cloud-recipe-onboarding`) and Developer Knowledge need only
>     `gcloud` and HTTPS to `*.googleapis.com`, `docs.cloud.google.com` and
>     `developers.google.com`.
> -   GitHub (`raw.githubusercontent.com`, `api.github.com`) is needed only for
>     skill discovery (`finding-google-skills`). `curl` is needed for that, the
>     REST fallback in `retrieving-developer-knowledge`, and the REST calls in
>     `cloud-operator-setup` and `cloud-operator-admin-setup`.
> -   Skills found that way may need more CLI tools or endpoints.

### 1. Required Outbound URL Allowlist

| Domain / Endpoint | Used By | Purpose |
| :--- | :--- | :--- |
| `https://developerknowledge.googleapis.com` | `developer-knowledge` MCP, `retrieving-developer-knowledge` | The MCP server (`/mcp`) and its REST fallback (`/v1/documents:*`, `/v1:answerQuery`). |
| `https://geminicloudassist.googleapis.com` | `google-cloud-operator` MCP, `cloud-operator`, `cloud-operator-setup`, `cloud-operator-admin-setup`, `cloud-operator-share-context` | The Google Cloud operator MCP server (`/mcp/gemini`), and the REST calls `:getOrgEnablement` (setup) and `agentAdminSettings` (admin setup). |
| `https://oauth2.googleapis.com` | Both MCP servers, `gcloud` | Refreshes your Google credentials. |
| `https://*.googleapis.com` | `gcloud`, `google-cloud-recipe-auth`, `google-cloud-recipe-onboarding`, `cloud-operator`, `cloud-operator-admin-setup` | `gcloud` commands against Google Cloud APIs. |
| `https://docs.cloud.google.com`, `https://developers.google.com` | `gcloud`, `google-cloud-recipe-auth`, `google-cloud-recipe-onboarding`, `cloud-operator` | Official documentation (`*.md.txt`). |
| `https://raw.githubusercontent.com` | `finding-google-skills` | The `index.json` skill catalog and on-demand `SKILL.md` and reference files from `google/skills`. |
| `https://github.com`, `https://api.github.com` | Installation, `finding-google-skills`, `google-cloud-discovery` | Installs the plugin, and lists `google/skills` when the catalog isn't available (`/repos/google/skills/git/trees/main`). |

### 2. Required Terminal Command Permissions

-   **Skill discovery and REST fallback** (`finding-google-skills`,
    `retrieving-developer-knowledge`): `curl` (`curl -sSL`, `curl -s -X POST`,
    `curl -s -G`; `curl.exe` or `Invoke-WebRequest` on Windows), and
    optionally `jq` or `grep` to filter the skill catalog.
-   **Read-only `gcloud` checks** (`gcloud`, `google-cloud-recipe-onboarding`):
    `which gcloud`, `gcloud help`, `gcloud topic`, `gcloud cheat-sheet`,
    `gcloud auth list`, `gcloud config get-value`, `gcloud config list`,
    `gcloud organizations list`, `gcloud projects list`,
    `gcloud projects describe`, `gcloud billing projects describe`,
    `gcloud billing accounts list`, `gcloud compute regions list`,
    `gcloud compute zones list`.
-   **MCP server sign-in** (Claude Code, Codex, OpenCode and Pi):
    `scripts/adc-headers` (`scripts/adc-headers.cmd` on Windows) runs
    `gcloud auth application-default print-access-token` and
    `gcloud config list` when a server connects.
-   **Codex setup** ([Codex step 2](#codex-cli-and-desktop)):
    `com.google.codex-config/setup` (`setup.cmd` on Windows) runs
    `codex app-server`.
-   **Google Cloud operator** (`cloud-operator`, `cloud-operator-setup`,
    `cloud-operator-admin-setup`, `cloud-operator-share-context`):
    -   `gcloud projects get-ancestors`: finds the organization of the project
        a request is about.
    -   `gcloud organizations list`: when that fails.
    -   `gcloud config get-value project`: only to suggest a project.
    -   `gcloud auth application-default print-access-token`: checks your
        credentials when a call fails to sign in, and signs the REST calls.
    -   `gcloud organizations describe`, `gcloud config get-value account`:
        tell whether the organization is your own (admin setup).
    -   `curl`: read-only REST calls (`:getOrgEnablement`, `agentAdminSettings`
        reads, `:testIamPermissions`).
-   **Developer Knowledge REST fallback** (`retrieving-developer-knowledge`):
    `gcloud auth print-access-token`, or
    `gcloud auth application-default print-access-token`, and
    `gcloud config get-value project`.
-   **Interactive or state-changing `gcloud` commands**
    (`google-cloud-recipe-onboarding`, `google-cloud-recipe-auth`,
    `cloud-operator`, `cloud-operator-setup`): `gcloud auth login`,
    `gcloud auth application-default login`,
    `gcloud auth application-default set-quota-project`, `gcloud config set`,
    `gcloud projects create`, `gcloud billing projects link`,
    `gcloud services enable`, and for `cloud-operator-admin-setup`,
    `gcloud organizations add-iam-policy-binding` and the `curl -X PATCH` that
    changes `agentAdminSettings`. Don't auto-allow these: keep them behind
    confirmation (**Ask**), or run them yourself first.

--------------------------------------------------------------------------------

## Troubleshooting

Problems while setting up the plugin or making your first calls. For anything
else, your agent explains the error and the fix.

### Signing in

-   **`gcloud auth application-default login` says "This app is blocked":**
    your Google Workspace organization restricts which apps can access Google
    Cloud, so the servers can't sign in. Ask your Workspace admin to trust the
    Google Auth Library client that Application Default Credentials use, for
    your organization or for the organizational units that need it:
    1.  In the Admin console, go to **Security** -> **Access and data
        control** -> **API controls** -> **Manage App Access**.
    2.  Click **Configure new app**, search for
        `764086051850-6qr4p6gpi6hn506pt8ejuq83di341hur.apps.googleusercontent.com`,
        and set it to **Trusted**.

    Then run `gcloud auth application-default login` again. See
    [Control which apps access Google Workspace data](https://support.google.com/a/answer/7281227).
-   **Your sign-in expired: the servers don't connect, or Claude Code shows
    "Incompatible auth server: does not support dynamic client registration":**
    This happens only when your Google sign-in itself expires (how often
    depends on your organization's policy). The hourly tokens renew on their
    own, so while you're signed in you never need to reconnect.
    1.  Run `gcloud auth application-default login`.
    2.  Reconnect the servers:
        -   Claude Code: `/mcp`, select each server, then **Reconnect**.
            **Authenticate** doesn't work for these servers.
        -   Codex and Antigravity: restart it.
        -   OpenCode and Pi: restart it. They keep a token for up to 30
            minutes, so they don't pick up the new sign-in right away.
-   **You signed in as another account, and calls fail or still use the old
    one:** each server keeps the account it connected with. In Claude Code,
    use `/mcp` -> **Reconnect** on each server; in Codex, Antigravity,
    OpenCode, and Pi, restart your agent.
-   **A server says it couldn't get a token, or "gcloud isn't installed":**
    install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install),
    run `gcloud auth application-default login`, then restart your agent.
-   **"agent_id must be explicitly specified when authenticating as a service
    account", or "can only be created with an end-user credential":** your
    Application Default Credentials are a service account's. Run
    `gcloud auth application-default login` with your own account. If
    `GOOGLE_APPLICATION_CREDENTIALS` points to a key file, unset it: it
    overrides that sign-in.
-   **Setup can't find your project's organization:** `gcloud` isn't signed in
    as you (for example, it uses a VM's service account). Run
    `gcloud auth login`, check `gcloud config get-value account`, then ask
    again.

### Connecting the servers

-   **A server, or `ask_cloud_operator`, is missing:** restart your agent.
    -   Antigravity: turn the plugin on in `/plugin`; a new install can start
        off.
-   **Codex shows "Not logged in", or no tools:** run
    [Codex step 2](#codex-cli-and-desktop) again, then restart Codex.
-   **Codex setup prints "Codex config update failed":** run it again. If it
    fails again, add the lines it prints to `config.toml` yourself, as it
    says.
-   **Windows: the servers don't connect:** in Command Prompt, go to the
    installed plugin's folder and run `scripts\adc-headers.cmd`. It prints the
    sign-in error and its fix.
    -   Claude Code's folder:
        `%USERPROFILE%\.claude\plugins\cache\google-plugins\google-cloud\<version>`
    -   Codex's: the same, with `.codex` in place of `.claude`.
    -   Still failing? Run your agent in
        [WSL](https://learn.microsoft.com/windows/wsl/install).
-   **OpenCode or Pi doesn't list the servers:** `opencode mcp list`, or `/mcp`
    in a Pi session, shows them (`pi mcp list` doesn't load plugins, so it
    never lists them). The plugin adds both servers at startup even without
    Application Default Credentials; their calls then fail with an
    authentication error until you sign in (in Pi, ignore "Run /mcp to sign
    in" and run `gcloud auth application-default login`). Pi shows the
    credential problem at startup; in OpenCode, run
    `opencode run --standalone --print-logs "hi"` to see it. The plugin tries
    again every few minutes and applies the token once your credentials work,
    without a restart. A server of the same name in your own OpenCode or Pi
    configuration replaces the plugin's.
-   **OpenCode doesn't use the plugin's tools right after its server
    starts:** the plugin's tools can take a few seconds to appear after
    OpenCode's background server starts (for example after
    `opencode service restart`, or for the first prompt in a new folder), and
    `opencode mcp list` can show "No MCP servers configured" meanwhile. Wait a
    few seconds and ask again.

### Developer Knowledge

-   **You use `DEVELOPERKNOWLEDGE_API_KEY` instead of Google credentials:**
    the plugin's servers sign in only with Application Default Credentials,
    so without them the `developer-knowledge` server can't sign in. The
    `retrieving-developer-knowledge` skill then looks up documentation through
    the Developer Knowledge REST API with your key. Google Cloud operator and
    commands in your project need `gcloud`, so to use the whole plugin and get
    the Developer Knowledge tools back, complete [Setup](#setup), then restart
    your agent.
-   **"... requires a quota project, which is not set by default":** run
    `gcloud auth application-default set-quota-project <YOUR_PROJECT_ID>`, then
    restart your agent.
-   **"Developer Knowledge API has not been used in project ... or it is
    disabled":** turn the API on in your quota project:

    ```bash
    gcloud services enable developerknowledge.googleapis.com --project=<YOUR_PROJECT_ID>
    ```

### Google Cloud operator

-   **Your agent answers Google Cloud questions itself:** uninstall the
    standalone Google Cloud operator plugin; its skill competes with this one.
-   **"personal operator agent ... has not been initialized yet":** you don't
    have an operator agent in that organization yet. Ask your agent to **set
    up Google Cloud operator**; it helps you create one.
-   **"agent ... is not ready to serve yet", "... is still being
    provisioned", or, just after you create your agent, a permission error or
    "This method is not available in this project." (`RUN_NOT_ALLOWED`):**
    the agent isn't ready yet. This usually takes a few minutes, and up to
    about 15 minutes for the first agent in an organization. Your agent keeps
    retrying, and you can tell it to check again at any time. In a new
    conversation, tell it that you just created your operator agent, so that
    it keeps retrying.
-   **"This method is not available in this project." (`RUN_NOT_ALLOWED`) at any
    other time:** your agent tries 3 times, about 30 seconds apart. If all
    fail, Google Cloud operator isn't on for your organization yet; your agent
    stops calling it there until you ask it to try again.
-   **Your operator agent answers "Memory is turned off":** it keeps nothing
    you ask it to remember or share with it. Turn its memory on
    ([Setup](#setup), step 3), then ask again. If the **Customize** page has no
    **Memory** section, your organization most likely doesn't allow agent
    memory: ask an administrator.
-   **"Google Cloud operator is disabled for organization ..."
    (`ORG_DISABLED`), or "The caller does not have permission":** an
    administrator of your organization controls access to Google Cloud operator.
    Ask them.
-   **Permission `geminicloudassist.agents.invoke` or
    `geminicloudassist.agents.create` denied:** using or creating an operator
    agent needs access in that organization. You get it automatically in your
    own organization a few minutes after anyone there first uses Google Cloud
    operator, so your agent waits and tries again. In any other organization,
    an administrator grants you the Gemini Cloud Assist User role
    (`roles/geminicloudassist.user`); your agent helps you ask for it.
-   **The console's agent creation page shows "URL not found":** first check
    that the `organizationId` in the URL is your organization and that the
    browser is signed in with the same account as `gcloud`. If both are right,
    check whether the organization appears in `gcloud organizations list` (or,
    without gcloud, whether you can open it in the console's project picker).
    If it doesn't, your account can't read the organization: an administrator of
    the organization can grant you the Organization Viewer role
    (`roles/resourcemanager.organizationViewer`) on it; then reload the page.
    If the organization does appear, that role won't help: Google Cloud operator
    likely isn't available for your organization yet.
-   **You sign in with a personal Google Account (for example, @gmail.com):**
    Google Cloud operator doesn't support personal accounts yet. Developer
    Knowledge and the other skills still work.
-   **Your project isn't in an organization:** Google Cloud operator works only
    with projects in an organization.

--------------------------------------------------------------------------------

## Uninstall

-   **Claude Code:**

    ```bash
    claude plugin uninstall google-cloud@google-plugins
    ```

-   **Codex:** remove the plugin and the two servers setup added:

    ```bash
    codex plugin remove google-cloud@google-plugins
    codex mcp remove google-cloud-operator
    codex mcp remove developer-knowledge
    ```

    You can also delete the `mcp_optional_startup_grace_ms` line at the top of
    `~/.codex/config.toml`.

-   **Antigravity:**

    ```bash
    agy plugin uninstall google-cloud
    ```

-   **OpenCode:**

    ```bash
    opencode plugin remove 'github:google/skills#main::path:plugins/cloud/google-cloud'
    ```

    Then restart OpenCode.

-   **Pi:**

    ```bash
    pi remove ./skills/plugins/cloud/google-cloud
    ```

    Add `--local` for a project install, and `--approve` if Pi says the
    project isn't trusted. You can then delete the clone.

-   **The marketplace too:** after removing the plugin, run
    `claude plugin marketplace remove google-plugins` or
    `codex plugin marketplace remove google-plugins`. This also uninstalls the
    other plugins you installed from it. In Codex, remove each with
    `codex plugin remove` first, or their entries stay in `config.toml`.
