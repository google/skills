#!/bin/bash
set -euo pipefail

# Register Cloud Run services in Agent Registry
MARKETING_URL="https://marketing-tool-private-${UNIQUE_SUFFIX}.a.run.app"
gcloud agent-registry services create marketing-tool-service \
  --project="${PROJECT_ID}" \
  --location=us-east4 \
  --display-name="Marketing Tool Service" \
  --mcp-server-spec-type=no-spec \
  --interfaces=url="${MARKETING_URL}",protocolBinding=http-json

SALES_URL="https://sales-tool-private-${UNIQUE_SUFFIX}.a.run.app"
gcloud agent-registry services create sales-tool-service \
  --project="${PROJECT_ID}" \
  --location=us-east4 \
  --display-name="Sales Tool Service" \
  --mcp-server-spec-type=no-spec \
  --interfaces=url="${SALES_URL}",protocolBinding=http-json

SUPPORT_URL="https://support-tool-private-${UNIQUE_SUFFIX}.a.run.app"
gcloud agent-registry services create support-tool-service \
  --project="${PROJECT_ID}" \
  --location=us-east4 \
  --display-name="Support Tool Service" \
  --mcp-server-spec-type=no-spec \
  --interfaces=url="${SUPPORT_URL}",protocolBinding=http-json
