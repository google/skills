# IAM Scan Results Response Template

Use this template to list the permissions from the policy generator run with
`--response_type permissions`, when the user has specifically asked for
permissions (as opposed to policies or roles). Always follow-up with an offer
to determine the best roles for the permissions, and re-run the policy generator
without the permissions response type if desired.

--------------------------------------------------------------------------------

## 🔍 GCP IAM Scan Results

Here are the granular IAM permissions required based on the code found:

-   `{{ PERMISSION_NAME }}`

Would you like me to convert these permissions to roles or generate IAM
policies?

--------------------------------------------------------------------------------

### Hints for the Agent

-   List exactly the permissions in the policy generator's JSON output, one per
    line.
-   If the list is empty, say that no permissions were found.
-   Refer to the name of the skill/agent as IAM Helper for Code Aware Access.
