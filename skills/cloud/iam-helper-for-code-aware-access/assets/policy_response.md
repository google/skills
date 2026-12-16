## IAM Terraform Response Template

Use this template when summarizing GCP IAM scan results and returning an IAM
policy to the user:

--------------------------------------------------------------------------------

IAM Helper for Code Aware Access Scan Results for **{{ AGENT_OR_APP_NAME }}**

The IAM Helper for Code Aware Access analyzed **{{ FILE_COUNT }}** **{{ LANGUAGE
}}** files and detected calls to **{{ SERVICE_COUNT }}** GCP service areas.

Here is the policy fragment you need:

{{IAM_POLICY}}

Add these bindings to {{ATTACHMENT_POINT}}. Do not replace the existing policy.

Ask the user what they would like to do next.

## Hints

-   policy.py returns the policies keyed by the ATTACHMENT_POINT of the policy.
    Extract the ATTACHMENT_POINT and IAM_POLICY from there and do not include
    the ATTACHMENT_POINT in the IAM_POLICY.

-   If referring to files use a clickable link

-   Do not include any Terraform fragments in the output.

-   DO NOT RECOMMEND ANY FINER-GRAINED ROLES IN THE OUTPUT
