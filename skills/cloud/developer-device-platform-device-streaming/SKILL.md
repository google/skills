---
name: developer-device-platform-device-streaming
description: >-
  Provides guidance and instructions on managing remote devices on Developer Device Platform (DDP).
  Use when reserving remote Android devices, establishing connection tunnels, checking session status, or extending/cancelling leases.
  Don't use for running executables or instrumentation tests on devices (use developer-device-platform-device-run), or for iOS or local device/hardware inquiries.
metadata:
  version: "0.6.0"
  publisher: google
  category: CloudInfrastructureAndServices
---

# Developer Device Platform Device Streaming

Developer Device Platform (DDP) is a Google fully managed, global infrastructure
providing access to a wide variety of physical and virtual devices.

> [!WARNING] Developer Device Platform (DDP) is currently at Preview.

> [!IMPORTANT] For all devicerun and devicestreaming API operations (reserving,
> status checking, stopping/canceling, updating, or listing a session), always
> verify and use the exact instructions and curl commands provided in the linked
> reference `.md` files.

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Authentication & Setup

**CRITICAL**: Before running any requests, you MUST ensure the environment is
correctly initialized by following these steps. Do not install or update host
software without explicit user approval.

Before running any requests, verify that `gcloud`, `adb`, and `python3` are
installed:

```bash
gcloud --version
adb --version
python3 --version
```

If any prerequisite is missing, provide installation instructions rather than
installing silently:

*   `gcloud`:
    [Google Cloud CLI Installation Guide](https://docs.cloud.google.com/sdk/docs/install-sdk.md.txt)
*   `adb`:
    [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)
*   `python3`: [Python 3 downloads](https://www.python.org/downloads/)

1.  **Google Cloud Authentication**: Authenticate with your Google Cloud
    credentials and configure active Application Default Credentials (ADC) for
    the Developer Device Platform:

    ```bash
    gcloud auth login --no-browser
    gcloud auth application-default login --no-browser
    ```

2.  **Project Selection**: Use the active Google Cloud project, or set the one
    the user names (never hardcode a project or change it without asking):

    ```bash
    # Only if the user asks to select or switch projects:
    gcloud config set project {project_id}
    export PROJECT_ID=$(gcloud config get project)
    ```

3.  **Billing & IAM Roles**: Device Streaming sessions are billed to
    `${PROJECT_ID}`. Check that billing is enabled (if not, stop and inform the
    user):

    ```bash
    gcloud billing projects describe "${PROJECT_ID}" \
      --format="value(billingEnabled)"
    ```

    Required IAM roles on `${PROJECT_ID}`: `roles/devicestreaming.admin`,
    `roles/devicerun.viewer`, and `roles/serviceusage.serviceUsageConsumer`
    (plus `roles/serviceusage.serviceUsageAdmin` only when enabling APIs for
    the first time).

4.  **Enable APIs** (ask the user before enabling if not already enabled):

    ```bash
    gcloud services enable devicerun.googleapis.com devicestreaming.googleapis.com testing.googleapis.com --quiet
    ```

> [!NOTE] Cloud Testing API is needed for Device Streaming API during Preview.

5.  **Enable gcloud beta component**: First check whether `gcloud beta
    device-run` is available (`gcloud beta device-run devices list --help
    >/dev/null 2>&1`). If missing, **ask the user for explicit approval** before
    running:

    ```bash
    gcloud components install beta
    ```

6.  **Python Environment**: For instructions on setting up the Python virtual
    environment and installing dependencies from
    [scripts/requirements.txt](scripts/requirements.txt) (ask for user approval
    before creating `.venv` or installing packages), see
    [start_adb_forwarder.md].

> [!NOTE] Do not export an OAuth access token into the shell environment. The
> reference `.md` files pass the `Authorization` header to `curl` via stdin
> (`curl -K -`) so the token is not exposed to child processes or process
> listings.

## Listing Available Devices

To find the correct `modelCode` and `osVersion` to use when starting a session,
you can list the available devices:

1.  **List Models**: Run the following command to list available Android device
    models:

    ```bash
    gcloud beta device-run devices list
    ```

    Use the `ID` column to find the value for the `CATALOG_ID` parameter to
    describe a specific device (e.g., `shiba-36`).

2.  **Describe a Model**: Run the API request to get more details about a
    specific model (e.g., supportedProducts, resolution). Always rely on the
    exact curl command and instructions provided in [describe_device.md].

## Starting a Device Session

When the user asks to reserve or connect to a device:

1.  **Check Device Availability**:

    Look up `CATALOG_ID` of the device using `Listing Available Devices`
    instructions. Check the device availability of the `CATALOG_ID` by using the
    exact curl command and instructions provided in [describe_device.md]. The
    device MUST contain "deviceStreaming" in "supportedProducts" to be reserved.

    If no specific device is specified, use `CATALOG_ID=shiba-34` (Pixel 8 on
    SDK 34).

    If `OS_VERSION` was not specified by the user, ask the user to select a
    version from the device list (preferring the version with the highest
    availability {"available": "AVAILABILITY_HIGH" }).

    If `OS_VERSION` is unavailable for `deviceStreaming`, do not reserve one.
    Prompt the user for an alternative `OS_VERSION`.

2.  **Extract Parameters**:

    *   `model_id`: `modelCode` from device details. Required.
    *   `version_id`: `osVersion` from device details. Required.

3.  **Reserve Device**:

    **Rule**: **Explicit User Confirmation Required**. Reserving a device incurs
    billing charges and creates cloud resources (see
    [Developer Device Platform pricing](https://docs.cloud.google.com/developer-device-platform/pricing.md.txt)).
    The agent MUST ALWAYS warn the user explicitly about the billing costs that
    will be incurred on the active Google Cloud project (e.g., `${PROJECT_ID}`).
    You MUST STOP and ask for explicit approval before proceeding with any
    session creation commands.

    Then, run the API request with `model_id` and `version_id` to reserve the
    device. Always rely on the exact curl command and instructions provided in
    [reserve_device.md].

    Parse the response to get `session_name` (the session name, e.g.,
    `projects/${PROJECT_ID}/deviceSessions/session-xxxxxx`). If reservation
    fails, report the error.

4.  **Wait for Session to be Active**:

    While waiting for the device session to be provisioned, poll the session
    status until `"state"` is `"ACTIVE"`. See [session_status.md] for the exact
    curl command.

    Repeat this check every 5 seconds to prevent hitting API rate limit. If it
    does not become active within 2 minutes (typically under 1 minute), report
    failure and cancel the session. Once active, extract `expireTime` from the
    session JSON response and convert it to the user's local time in a
    human-readable format (e.g., "June 9, 2026 at 2:44 PM PDT").

5.  **Start Connection Forwarder**: Start the ADB forwarder script
    ([scripts/demo_adb_forwarder.py](scripts/demo_adb_forwarder.py)) to forward
    connection to the remote device. Always rely on the exact command and
    instructions provided in [start_adb_forwarder.md]. Ensure you record the
    **Command ID**.

6.  **Wait for Online and Parse Port**: Wait for the forwarder to be online and
    extract the listening port. Always rely on the exact logic and instructions
    provided in [start_adb_forwarder.md].

7.  **Provide Instructions to User**:

    Once online, run `adb -s localhost:{port} shell getprop ro.product.model` to
    retrieve the device model name. Then, print a message directly to the user
    in the chat (do NOT create any artifact file) with the following
    instructions:

    ### Device is ready!

    ```
    Device Model: {device_model}
    OS Version: {version_id}
    ADB Address: localhost:{port}
    Session Expiration: {expire_time_human_readable_local}
    ```

8.  **Save Session State**: Save the `{session_name}` and `{command_id}` in your
    conversation memory/context so you can clean it up later.

## Viewing the Device Screen of a Reserved Device

The coding agent can directly interact with the remote device using `adb`. Users
may use a utility to display the screen and manually control the reserved device
in DDP. See [view_device.md] for an example utility.

## Stopping a Device Session

When the user asks to stop, cleanup, or release the device:

1.  **Identify Session**: Retrieve the active `{session_name}` and
    `{command_id}` from your context. If you don't have them, list active
    sessions first (see helper command below) to find the session name.

2.  **Cancel Session via API**: Cancel the session via the API. Always rely on
    the exact curl command and instructions provided in [cancel_session.md].

3.  **Terminate Connection Forwarder**: Terminate the background process
    matching `{command_id}` using your environment's process management
    capability.

4.  **Confirm**: Confirm to the user that the session has been cancelled and
    resources released.

## Change Device Session Expiration Time

When the user asks to change the expiration time of an active device session:

**Rule**: **Explicit User Confirmation Required**. Extending a device session
incurs additional billing charges and creates cloud resources (see
[Developer Device Platform pricing](https://docs.cloud.google.com/developer-device-platform/pricing.md.txt)).
The agent MUST ALWAYS warn the user explicitly about the extra billing costs
that will be incurred on the active Google Cloud project (e.g.,
`${PROJECT_ID}`). You MUST STOP and ask for explicit approval before proceeding
with any session extension commands.

1.  **Extract Parameters**:

    *   `session_name`: The active session name.
    *   `ttl`: The new remaining duration (e.g., `3600s`). Derive the `ttl` if
        it's provided in another format.

2.  **Change Session via API**: Change the session via the API using
    `updateMask=ttl`. Always rely on the exact curl commands and instructions
    provided in [update_session_expiration.md].

3.  **Restart Connection Forwarder**:

    *   Run `adb disconnect localhost:{port}` to ensure the old forwarder
        connection is closed.
    *   Stop the old connection forwarder corresponding to `{command_id}`.
    *   Start a new connection forwarder by following Steps 5 and 6 in
        "Starting a Device Session" (calculating the new `--ttl` duration in
        seconds, storing the newly returned Command ID, and parsing the new
        `localhost:{port}`; the forwarder listens on a new port each time it
        starts).

4.  **Confirm**: Confirm to the user that the session duration has been updated
    and the connection forwarder has been restarted with the new TTL, and give
    them the new ADB address `localhost:{port}`.

## Helper: List Active Sessions

To find active sessions if you lost context, always rely on the curl command and
instructions provided in [list_sessions.md].

## References

*   [gcloud device-run CLI]
*   [Device Streaming API]
*   [Developer Device Platform pricing]
*   [describe_device.md]
*   [reserve_device.md]
*   [session_status.md]
*   [start_adb_forwarder.md]
*   [view_device.md]
*   [cancel_session.md]
*   [update_session_expiration.md]
*   [list_sessions.md]
*   [scripts/demo_adb_forwarder.py]
*   [scripts/requirements.txt]

[gcloud device-run CLI]: https://docs.cloud.google.com/sdk/gcloud/reference/beta/device-run
[Device Streaming API]: https://docs.cloud.google.com/device-streaming/docs/reference/rest.md.txt
[Developer Device Platform pricing]: https://docs.cloud.google.com/developer-device-platform/pricing.md.txt
[describe_device.md]: references/describe_device.md
[reserve_device.md]: references/reserve_device.md
[session_status.md]: references/session_status.md
[start_adb_forwarder.md]: references/start_adb_forwarder.md
[view_device.md]: references/view_device.md
[cancel_session.md]: references/cancel_session.md
[update_session_expiration.md]: references/update_session_expiration.md
[list_sessions.md]: references/list_sessions.md
[scripts/demo_adb_forwarder.py]: scripts/demo_adb_forwarder.py
[scripts/requirements.txt]: scripts/requirements.txt
