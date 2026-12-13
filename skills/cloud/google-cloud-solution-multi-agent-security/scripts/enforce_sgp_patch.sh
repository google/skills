#!/bin/bash
set -euo pipefail

# Curl PATCH command to enforce SGP on Authz Extension
# WARNING: ?updateMask=metadata replaces the ENTIRE metadata map on the
# AuthzExtension (clearing keys such as sgpUserIntentMatching). Fetch the
# existing resource first and preserve any other metadata keys you want to keep
# instead of blindly overwriting with {}.
API_ROOT="https://networkservices.googleapis.com/v1beta1"
RESOURCE="projects/${PROJECT_ID}/locations/${REGION}/authzExtensions"
QUERY="updateMask=metadata"

curl -X PATCH \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{
    "metadata": {}
  }' \
  "${API_ROOT}/${RESOURCE}/${EXTENSION_ID}?${QUERY}"
