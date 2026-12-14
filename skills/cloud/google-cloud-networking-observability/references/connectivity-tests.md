# Connectivity Tests Reference

Use Network Intelligence Center Connectivity Tests to verify reachability and
identify firewall or routing blocks along a network path.

## Critical Verification, Confirmation & Cleanup Rules

1.  **Explicit User Confirmation & Billing Disclosure**: Creating a Connectivity
    Test mutates project state and runs immediately; non-`UNDETERMINED` test
    runs are billable after the project's monthly free tier. Wait for explicit
    user confirmation naming the project, endpoints, and temporary test name
    before creating or deleting a Connectivity Test.
2.  **Instance State Verification**: Always check whether the source and
    destination VM instances are `RUNNING` (a static `REACHABLE` configuration
    trace does not mean live traffic will succeed if a VM is `TERMINATED` or
    `STOPPED`). Also resolve the source VM's `{zone}` if not provided:
    ```bash
    gcloud compute instances list --project={project_id} --quiet \
      --filter="name=({src_vm})" --format="table(name,zone.basename(),status,networkInterfaces[0].networkIP)"
    ```
3.  **Unique Ephemeral Name & Collision-Safe Cleanup**: Generate and validate a
    unique randomized ephemeral name (`diag-<8-hex>`, <= 40 characters) before
    requesting confirmation so it cannot collide with an existing customer or
    Terraform-managed test. Register cleanup **only after `create` succeeds**
    (`CREATED=1`) — **never** run `delete` (CLI or MCP
    `delete_connectivity_test`) if `create` fails (especially on
    `ALREADY_EXISTS`), or you risk destroying a pre-existing customer test.

## Execution Workflow

-   **MCP Tools** (when declared, after explicit user confirmation):
    `create_connectivity_test` (with a unique `diag-<8-hex>` `testId`) →
    `get_connectivity_test` → `delete_connectivity_test` **only if
    `create_connectivity_test` succeeded**.
-   **CLI (`gcloud`)** (run only after explicit user confirmation):

```bash
(
  set -e
  TEST_NAME="{test_name}"  # Confirmed diag-<8-hex> name from Rule 1
  CREATED=0
  cleanup() {
    if [ "$CREATED" -eq 1 ]; then
      gcloud network-management connectivity-tests delete "$TEST_NAME" \
        --project={project_id} --quiet
    fi
  }
  trap cleanup EXIT

  # 1. Create and run reachability analysis (blocks until initial analysis completes unless --async is set)
  gcloud network-management connectivity-tests create "$TEST_NAME" \
    --source-instance=projects/{project_id}/zones/{zone}/instances/{src_vm} \
    --destination-ip-address={dest_ip} \
    --destination-port={port} \
    --protocol=TCP \
    --project={project_id} --quiet
  CREATED=1

  # 2. Inspect reachabilityDetails.result (REACHABLE, UNREACHABLE, AMBIGUOUS, UNDETERMINED) and trace steps
  gcloud network-management connectivity-tests describe "$TEST_NAME" \
    --project={project_id} --format=json --quiet
)
```

*(For VM-to-VM destination by name rather than IP, replace
`--destination-ip-address={dest_ip}` with
`--destination-instance=projects/{project_id}/zones/{dest_zone}/instances/{dest_vm}`.)*

## Reference Documentation

-   [Running Connectivity Tests](https://docs.cloud.google.com/network-intelligence-center/docs/connectivity-tests/how-to/running-connectivity-tests.md)
