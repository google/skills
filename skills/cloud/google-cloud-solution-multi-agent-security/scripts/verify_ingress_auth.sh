#!/bin/bash
set -euo pipefail

# Verify direct Agent Runtime :query endpoint with OAuth 2.0 access token
# (IAP-fronted Load Balancer endpoints use an OIDC ID token via gcloud auth print-identity-token)
REGION_NAME="${REGION:-us-central1}"
ENDPOINT="https://${REGION_NAME}-aiplatform.googleapis.com/v1beta1"
RESOURCE="projects/${PROJECT_ID}/locations/${REGION_NAME}"
URL="${ENDPOINT}/${RESOURCE}/reasoningEngines/${ENGINE_ID}:query"

curl -v -X POST "${URL}" \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"class_method": "query", "input": {"prompt": "Hello"}}'
