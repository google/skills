# IAM Role Response Template

Use this template when summarizing code scanning results to list roles.

--------------------------------------------------------------------------------

<paraphrase> Here is the list of standard GCP IAM roles required by **{{
AGENT_OR_APP_NAME }}**: </paraphrase>

Role | Why Its Needed
:--- | :------------------

{{ ROLE_TABLE_ROWS }}

Would you like me to generate IAM policies or update your Terraform
configuration?

--------------------------------------------------------------------------------

### Hints for the Agent

-   Do not inspect the source files again, use the information available in the
    scan results file.
-   Do **NOT** ignore or filter out any roles returned by policy generator
    script; include all of them in the response.
-   Do not return policies or generate Terraform as part of this response.
-   Refer to the name of the skill/agent as IAM Helper for Code Aware Access.
