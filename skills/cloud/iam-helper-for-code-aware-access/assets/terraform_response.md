## IAM Terraform Response Template

Use this template when summarizing GCP IAM scan results and Terraform updates
for the user:

--------------------------------------------------------------------------------

IAM Helper for Code Aware Access Scan Results for **{{ AGENT_OR_APP_NAME }}**

The IAM Helper for Code Aware Access analyzed **{{ FILE_COUNT }}**
**{{ LANGUAGE }}** files and detected calls to **{{ SERVICE_COUNT }}** GCP
service areas. The following roles were detected:

Role | Detected API Usages
:--- | :------------------

{{ ROLE_TABLE_ROWS }}

If output was written to a Terraform file follow this template:

-   Describe what was written to {{ TERRAFORM_FILE_PATH }}

If no output was written to a Terraform file, include the TF snippet in the
output.

Ask the user what they would like to do next.

## Hints

-   Use iteration in Terraform config whenever possible
-   Generate lean Terraform scripts, do not add excessive comments.
-   If displaying a policy, mention that it is a V1 policy.
-   If referring to files use a clickable link
-   DO NOT RECOMMEND ANY FINER-GRAINED ROLES IN THE OUTPUT
