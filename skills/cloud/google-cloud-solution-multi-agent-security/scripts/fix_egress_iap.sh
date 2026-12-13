#!/bin/bash
set -euo pipefail

# Apply legacy IAM v1 policy bindings for Agent Registry egress
# (requires metadata.iapPolicyVersion: "V1" on AuthzExtension;
# "V2" uses IAM v3 Unified Access Policy AccessPolicy/PolicyBinding instead)
gcloud iap web set-iam-policy iap-policy.json \
  --project="${PROJECT_ID}" \
  --resource-type=agent-registry \
  --region="${REGION}"
