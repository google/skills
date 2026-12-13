#!/bin/bash
set -euo pipefail

# Enable required APIs
gcloud services enable \
  compute.googleapis.com \
  iam.googleapis.com \
  dns.googleapis.com \
  networkservices.googleapis.com \
  networksecurity.googleapis.com \
  modelarmor.googleapis.com \
  iap.googleapis.com \
  agentregistry.googleapis.com \
  serviceextensions.googleapis.com \
  aiplatform.googleapis.com \
  --project="${PROJECT_ID}"

# Import Ingress & Egress Agent Gateways
gcloud network-services agent-gateways import agw-client-c2a \
  --source=agw-ingress-config.yaml \
  --project="${PROJECT_ID}" \
  --location="${REGION}"
gcloud network-services agent-gateways import agw-tools-a2a \
  --source=agw-egress-config.yaml \
  --project="${PROJECT_ID}" \
  --location="${REGION}"

# Import Authz Extension
gcloud service-extensions authz-extensions import iap-authz-extension \
  --source=agw-authz-extension.yaml \
  --project="${PROJECT_ID}" \
  --location="${REGION}"

# Import Authz Policy
gcloud network-security authz-policies import agw-authz-policy \
  --source=agw-authz-policy.yaml \
  --project="${PROJECT_ID}" \
  --location="${REGION}"
