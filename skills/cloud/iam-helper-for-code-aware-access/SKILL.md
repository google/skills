---
name: iam-helper-for-code-aware-access
metadata:
  version: "0.1.1"
  publisher: google
  category: Security
description: >-
  Scans a user's Python code, including ADK agents, for the Google Cloud API
  calls it makes and derives the IAM permissions needed to run it. Can return a
  list of permissions, a list of roles, a partial allow policy, or Terraform
  IAM bindings. Use when the user asks what permissions, roles, or allow policy
  their specific app, repo, file, commit, or service account needs, or whether
  existing grants match what the code uses. Don't use for general IAM questions
  that don't point at the user's own code. Don't use for code scanning unrelated
  to IAM roles, permissions, or allow policies.
---

# IAM Helper for Code Aware Access

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you MUST
read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Scanner Authority & Project Guidelines

> [!IMPORTANT]
>
> -   **Rely exclusively on the skill's scripts** (`analyzer.py`, `policy.py`)
>     for the required permissions and roles. **Do NOT manually browse or
>     analyze application source code files** (e.g., Python code files) to
>     verify, extract, or re-do the API client library usage analysis or
>     permissions/role identification.
> -   **DO read and respect project guidelines/instruction files** (such as a
>     local `GEMINI.md` or files in `.agents/` / `.gemini/` directories) to
>     align on target configuration rules, file placement conventions, and
>     preferences.

## Workflow

The skill is a three-step pipeline:

1.  **Scan code and save output to a scratch scan results file**: scan
    the target codebase for Google Cloud API calls using the Python analyzer
    script and write them to a scan results text proto (`.txtpb`).
2.  **Generate policies based on the scan results file**: map the scan results
    to IAM permissions, roles, or allow policies using the policy script.
3.  **Generate Responses**: formats the output according to the user's request.

> [!WARNING] **Output Volume & Stream Truncation**: Scan results can be hundreds
> of lines and get truncated in shell output. **Always save the scan
> output to a scratch file** (e.g., `-o <scratch_dir>/scan_results.txtpb`)
> before reading it or feeding it to the policy generator, and **delete it
> before giving your final answer to prevent wasting user disk space**.

--------------------------------------------------------------------------------

## Prerequisites

`policy.py` calls `policyassist.googleapis.com`, which requires the following
prerequisites:

-   **Google Cloud CLI**: `gcloud` must be installed and configured.
-   **Project and ADC quota project**: the user must have a project and an ADC
    quota project set.
-   **API enablement**: the user must enable the `policyassist.googleapis.com`
    API.
-   **Authentication**: ADC credentials must be provided.
-   **Billing**: an active billing account must be attached to the quota and
    target projects.
-   **IAM**: `roles/serviceusage.serviceUsageConsumer`
    (`serviceusage.services.use`) on the quota project.

To resolve missing prerequisites, follow the steps in the
"**PolicyAssist API Errors**" portion of the Troubleshooting section below.

## Pipeline Execution

Follow this 3-step pipeline to identify required permissions.

> [!NOTE] **Paths**: All script and virtual environment paths below are relative
> to this skill's root directory; run the commands from there. Pass
> `<path_to_target_codebase>` (and the `-p` interpreter path) as absolute paths.
> `<scratch_dir>` is a writable temporary directory outside the skill directory,
> e.g. your scratch or temp directory.
>
> **Choosing an invocation method**: Prefer `uv` if it is available on `PATH`
> (check with `uv --version`); it resolves each codebase's dependencies
> automatically. The skill directory might be read-only, so never write into it:
> 1. If `uv` is available, set `UV_PROJECT_ENVIRONMENT` to a directory in
> `<scratch_dir>`, pass `--frozen`, and write scan results to `<scratch_dir>`,
> as in the commands below.
> 2. Else if `uv` is not available, use any Python environment with the
> `scripts/proto` package and the `runtime` dependency groups of
> `scripts/python/pyproject.toml` and `scripts/policy/pyproject.toml` installed,
> and run the same scripts with its `python`.

### Step 1: Scan code and save output to a scratch scan results file

**Before running the scanner, identify scanner exclusions:**

The analyzer scans every Python file it finds, including tests. Before running
the command, determine the glob patterns that should be ignored by the scanner.
Test code often calls Google Cloud APIs against fakes or fixtures, which would
add permissions the application does not need. Unless it's clear the user
intends to scan test code, before scanning, determine where the target codebase
keeps its tests, e.g. from its directory layout or pytest `testpaths` /
`python_files` settings in `pyproject.toml`, `pytest.ini` or `setup.cfg`, and
pass one `-e` glob per location, e.g. `-e '*_test.py'`, `-e 'test_*.py'`,
`-e conftest.py` and `-e integration_tests`. Globs containing a `/` match the
path relative to `<path_to_target_codebase>`, others match any file or directory
name. `*` also matches `/`, and a leading `**/` matches at any depth. pytest
settings are relative to the directory of the file that holds them, so rewrite
paths taken from them relative to `<path_to_target_codebase>`. Quote globs so
the shell does not expand them.

**Run this command to scan the target codebase:**

```bash
# uv
UV_PROJECT_ENVIRONMENT=<scratch_dir>/venv-analyzer \
uv run --frozen --project scripts/python \
python scripts/python/analyzer.py <path_to_target_project> \
-o <scratch_dir>/scan_results.txtpb \
-p <python_env_path> \
[-t <timeout>] \
[-e <glob>]... \
[--verbose]
```

**Scan Options:**

-   `-p` / `--python-env`: The target codebase's Python interpreter. Always
    check if `<path_to_target_codebase>/.venv` exists before scanning. You MUST
    pass `-p <path_to_target_codebase>/.venv/bin/python` (or on Windows
    `...\.venv\Scripts\python.exe`) on the first scan attempt so Jedi can
    resolve imported codebase dependencies. Ensure that any Python env sent to
    the scanner is trusted by the user, for example, comes from the user's own
    codebase.
-   `-t` / `--timeout`: Timeout in seconds for scanning a single file, e.g.
    `-t 120`. The default is `60.0` seconds.
-   `-e` / `--exclude`: Exclude globs that are ignored during scanning. For
    example, to exclude all test files, use `-e '*_test.py'`.

### Step 2: Generate policies based on the scan results file

Run the policy generator tool passing the scratch `.txtpb` file that contains
the scan results:

**When generating an allow policy, IAM roles, or Terraform bindings:**

```bash
# uv
UV_PROJECT_ENVIRONMENT=<scratch_dir>/venv-policy \
uv run --frozen --project scripts/policy \
python scripts/policy/policy.py <scratch_dir>/scan_results.txtpb \
--principal my-sa@project.iam.gserviceaccount.com \
--project my-project-id \
--response_type allow_policy
```

**When generating only permissions:**

```bash
# Permissions only: no --principal needed
UV_PROJECT_ENVIRONMENT=<scratch_dir>/venv-policy \
uv run --frozen --project scripts/policy \
python scripts/policy/policy.py <scratch_dir>/scan_results.txtpb \
--project my-project-id \
--response_type permissions
```

**Policy Generation Options:**

-   `--principal`: The principal the code runs as, i.e. the principal
    associated with its Application Default Credentials. Accepted values are a
    service account email (e.g. `my-sa@project.iam.gserviceaccount.com`) or a
    fully-qualified principal (e.g. `user:alice@example.com`). Required for
    `allow_policy`, not used for `permissions`. If the user has not said which
    principal the code runs as, ask them.
-   `--project` (Optional): Google Cloud Project ID to grant access to, without
    the `projects/` prefix. Optional: policies default to a `{{PROJECT}}`
    placeholder.
-   `--quota_project` (Optional): Google Cloud Project ID to bill PolicyAssist
    API calls to. Defaults to the ADC quota project.
-   `--runtime` (Optional): The runtime the code is deployed to: `cloud_run`,
    `gke` or `agent_runtime` (formerly Agent Engine). Only has an effect if the
    response_type is set to `allow_policy`. If set, the policy also grants
    `--principal` other roles it needs to run on the runtime in some cases.
    Set only if you are certain of the deployment environment of the app, such
    as from the user prompt or IaC files in the user's codebase.
-   `--response_type`: Response type, either `allow_policy` (default) or
    `permissions`. Use `permissions` when the user specifically asks for
    permissions.
-   `--debug` (Optional): When set, gathers additional debugging output. Useful
    for troubleshooting any calls that may have been ignored. Optional - use
    only when specifically debugging an issue. When set, a path will be printed
    to a temporary JSON file containing details of scan results that were not
    resolved.

#### Unresolved Permissions

If the policy generator prints `Unresolved permissions`, no predefined role
grantable on a project grants them (e.g. organization-level or specially
delegated permissions), so the generated roles do not include them. Always list
them for the user and say they must be granted separately if the code needs
them.

#### Interpreting Debug File Results

-   `status` `NOT_FOUND` / `PARTIAL`: no or only some permissions are known for
    the scan result. Tell the user the permissions may be incomplete for those
    locations.
-   `principal_status` `UNKNOWN`: the principal could not be determined, e.g.
    OAuth user credentials, an explicit service account key or impersonation of
    a service account that is not a literal. These scan results are bound to a
    placeholder `principal` such as `{{UNKNOWN OAUTH USER}}` or
    `{{UNKNOWN SERVICE ACCOUNT}}`. Keep the placeholders in the policy, point
    them out to the user with their `reference`, and ask the user to replace
    them with the real principals. You may read the referenced source lines to
    help identify the principal, but do not re-derive permissions or roles. In
    some cases, if the unknown principals are actually multiple different
    principals, it might be valuable to split the scanner output with respect to
    the entry's reference in the status, and re-run the policy generator. This
    is to prevent assigning overly broad roles to a single placeholder once
    substituted for a real principal.
-   `principal_status` `UNSUPPORTED`: the credentials are not supported (e.g.
    domain-wide delegation). Their permissions are listed, but no policy
    bindings are generated for them. Tell the user.

### Step 3: Generate Responses

> [!IMPORTANT]
>
> Generated policies are **additive** policy fragments: they list only the
> bindings the code needs, not a complete policy for the resource. Present them
> as bindings to add (e.g. `gcloud projects add-iam-policy-binding` or Terraform
> `google_*_iam_member`). Never suggest applying them with `setIamPolicy`,
> `gcloud ... set-iam-policy`, or authoritative Terraform resources
> (`google_*_iam_policy` / `google_*_iam_binding`), since these replace existing
> bindings.
> **NEVER** make mutating gcloud, Terraform, or IAM API calls without explicit
> user confirmation after presenting the generated policy fragment.

Handle the user's prompt by mapping it to one of the following categories. In
each case, run the code scanner and then the policy generator first.

What the user asks for        | Format the output with
:---------------------------- | :---------------------
Permissions                   | [assets/permission_response.md](assets/permission_response.md)
Roles                         | [assets/role_response.md](assets/role_response.md)
A policy                      | [assets/policy_response.md](assets/policy_response.md)
Terraform (e.g. IAM bindings) | [assets/terraform_response.md](assets/terraform_response.md)

**Hint**: Do not repeat permissions or roles tables if that information was
already recently provided to the user as part of the same conversation. Use the
response templates judiciously to maintain a natural conversation flow.

## Troubleshooting

-   **Dependencies** are declared only in `scripts/python/pyproject.toml` and
    `scripts/policy/pyproject.toml` (`runtime` dependency group).
-   **Unresolved Scan Results**, `Any` / `[fallback]` entries or empty scan
    results usually mean `-p` flag is missing or wrong.
-   **File Scan Timeouts (`timeout: <path>` / `ScanTimeoutError`)**: If the scan
    output (on `stderr` or logs) indicates that some files timed out:

    1.  **Inform the User**: Let the user know which specific files timed out.
        Explain that partial results for those files might still be included,
        but some client calls might have been missed.
    2.  **Suggest Increasing Timeout**: Suggest that they can rerun the scan
        with a larger timeout limit using the `-t` or `--timeout` flag (e.g.,
        `-t 300` for 5 minutes).
-   **PolicyAssist API Errors**: If the user gets an error from PolicyAssist,
    ensure they have followed the prerequisites above by checking the status of
    their project.

    1.  **Check Gcloud is available**:
        `gcloud --version`

        To resolve, see the
        [installation docs](https://docs.cloud.google.com/sdk/docs/install-sdk.md.txt)
        and ask the user if they would like help with installation.

    2.  **Check PolicyAssist API enablement**:
        `gcloud services list --project={project_id}`

        To resolve, enable the PolicyAssist API with
        `gcloud services enable policyassist.googleapis.com --project={id}`.

    3.  **Check Billing**:
        `gcloud billing projects describe {project_id}`

        To resolve, ask the user to link a billing account to their project.

    4.  **Check quota project**:
        `gcloud config get-value project` and
        `gcloud auth application-default get-quota-project`

        To resolve, ask the user to set their quota project with
        `gcloud auth application-default set-quota-project {project_id}`.

    5. **Check Skill Version**:
       The PolicyAssist API is in public preview, and changes to the API may
       degrade old skill versions. Check for updates with `npx skills check`,
       and ask the user if they'd like to update using
       `npx skills update iam-helper-for-code-aware-access`.
