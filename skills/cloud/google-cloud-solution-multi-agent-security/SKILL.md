---
name: google-cloud-solution-multi-agent-security
metadata:
  version: "1.0.3"
  publisher: google
  category: MultiProductSolutions
description: >-
  Designs, deploys, and secures Google Cloud Agent Gateway solutions.
  Use when the user needs to configure multi-agent security, ingress (CLIENT_TO_AGENT), or egress (AGENT_TO_ANYWHERE) patterns involving Model Armor, IAP, and Agent Registry.
  Don't use for general Cloud Load Balancing or basic VPC setup not related to Agent Gateways.
---

# Agent Gateway multi-agent security

## Usage Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read and follow the instructions in
[Usage Attribution](references/attribution.md).

## Critical Enforcement Rules

*   **Gcloud Commands**: `gcloud service-extensions authz-extensions import` and
    `gcloud iap web set-iam-policy` are GA; use the exact commands in
    [scripts/deploy_infrastructure.sh](scripts/deploy_infrastructure.sh) and
    [scripts/fix_egress_iap.sh](scripts/fix_egress_iap.sh).
*   **API Enablement**: Include `iam.googleapis.com`,
    `modelarmor.googleapis.com`, and `dns.googleapis.com` (when using DNS
    peering) alongside the gateway, IAP, Agent Registry, and Agent Platform
    APIs.
*   **Egress Verification**: Use
    [scripts/verify_egress_policies.py](scripts/verify_egress_policies.py)
    against `reasoningEngines/{reasoning_engine_id}:query` with
    `{"class_method": "query", "input": ...}` and an OAuth access token—not a
    direct `curl` to `agentGateways`.
*   **Subnet Private Access**: Any subnet hosting a Private Service Connect
    network attachment for Egress Gateways must enable
    `private_ip_google_access = true` in Terraform.
*   **Direct Delivery & No Execution**: Deliver complete configurations, CLI
    commands, scripts, and diagrams directly without stopping at a planning
    phase or executing commands against live cloud resources during design.

> [!IMPORTANT] **Just-In-Time (JIT) Resource Loading:** Inspect templates in
> [assets/](assets/) and scripts in [scripts/](scripts/) with `view_file` for
> full schemas, YAML/JSON/Terraform files, and CLI commands.

--------------------------------------------------------------------------------

## 1. Dual Ingress & Egress Architecture (`dual_ingress_egress_architecture_design`)

*   **Ingress (`CLIENT_TO_AGENT`)**: Global Load Balancer -> Ingress Agent
    Gateway -> Model Armor (`CONTENT_AUTHZ`) -> Agent Runtime agents.
*   **Egress (`AGENT_TO_ANYWHERE`)**: Agent Runtime -> Egress Agent Gateway
    (`roles/iap.egressor` CEL policies, Cloud DNS) -> Private Service Connect
    network attachment -> Private MCP tool backends (Cloud Run / on-prem / GKE).

```mermaid
graph TD
    Client["External Clients"] -->|HTTPS / MCP| GLB["Global Load Balancer"]
    GLB --> Ingress["Ingress Agent Gateway (CLIENT_TO_AGENT)"]
    Ingress --> MA["Model Armor (CONTENT_AUTHZ)"]
    MA --> Agent["Agent Runtime Agents (BillingAgent, SupportAgent, FraudAgent)"]
    Agent --> Egress["Egress Agent Gateway (AGENT_TO_ANYWHERE)"]
    Egress --> PSC["Private Service Connect Network Attachment"]
    PSC --> Tools["Private MCP Tool Backends"]
```

--------------------------------------------------------------------------------

## 2. Guardrail Policy Configs (`ingress_and_egress_guardrail_policy_config`)

Inspect and generate configs from these canonical templates:

*   **Gateways**: [assets/agw-ingress-config.yaml](assets/agw-ingress-config.yaml)
    (`CLIENT_TO_AGENT`) and
    [assets/agw-egress-config.yaml](assets/agw-egress-config.yaml)
    (`AGENT_TO_ANYWHERE`). Do not declare unsupported `HTTP` in `protocols`.
*   **IAP Authz**:
    [assets/agw-authz-extension.yaml](assets/agw-authz-extension.yaml)
    (`service: iap.googleapis.com`, `failOpen: false`;
    `metadata.iapPolicyVersion` is required—set `"V1"` for legacy IAM v1
    `roles/iap.egressor`, or `"V2"` for IAM v3 UAP
    `AccessPolicy`/`PolicyBinding`),
    [assets/agw-authz-policy.yaml](assets/agw-authz-policy.yaml)
    (`policyProfile: REQUEST_AUTHZ`, `action: CUSTOM` on Egress), and
    [assets/iap-policy.json](assets/iap-policy.json) (top-level `bindings` with
    `api.getAttribute('iap.googleapis.com/mcp.tool*', ...)`).
*   **Model Armor & SGP**:
    [assets/model-armor-config.yaml](assets/model-armor-config.yaml)
    (`filterConfig.piAndJailbreakFilterSettings` + `sdpSettings.basicConfig`
    with `filterEnforcement: ENABLED`) and
    [assets/sgp-policy.yaml](assets/sgp-policy.yaml).

--------------------------------------------------------------------------------

## 3. Infrastructure Deployment (`ingress_and_egress_infrastructure_deployment`)

Use [scripts/deploy_infrastructure.sh](scripts/deploy_infrastructure.sh) to
enable APIs (`compute`, `iam`, `dns`, `networkservices`, `networksecurity`,
`modelarmor`, `iap`, `agentregistry`, `serviceextensions`, `aiplatform`) and run
`import` commands with both the positional resource ID and `--source=<yaml>`.

--------------------------------------------------------------------------------

## 4. Security Validation (`ingress_and_egress_security_validation`)

1.  **Ingress 403 Unauthenticated**:
    [scripts/validate_ingress_unauth.sh](scripts/validate_ingress_unauth.sh)
2.  **Egress Python Verification**:
    [scripts/verify_egress_policies.py](scripts/verify_egress_policies.py)
3.  **Model Armor Jailbreak Payload**:
    [assets/model-armor-payload.json](assets/model-armor-payload.json)

--------------------------------------------------------------------------------

## 5. Troubleshooting 403 Failures (`troubleshooting_ingress_and_egress_failures`)

*   **Ingress 403 (`CLIENT_TO_AGENT`)**: Missing/invalid OAuth 2.0 or IAP
    identity token. For IAP-fronted Load Balancer endpoints, configure an OAuth
    Client ID, grant `roles/iap.httpsResourceAccessor`, acquire an OIDC ID
    token (`gcloud auth print-identity-token`), and pass
    `Authorization: Bearer <TOKEN>`. For direct `aiplatform.googleapis.com`
    `:query` calls, use an OAuth 2.0 access token (`gcloud auth
    print-access-token`) as shown in
    [scripts/verify_ingress_auth.sh](scripts/verify_ingress_auth.sh).
*   **Egress 403 (`AGENT_TO_ANYWHERE`)**: Missing `roles/iap.egressor` binding,
    malformed principal ID, mismatched CEL condition, or `V1`/`V2`
    `iapPolicyVersion` mismatch. Apply IAM v1 bindings with
    [scripts/fix_egress_iap.sh](scripts/fix_egress_iap.sh) (when
    `metadata.iapPolicyVersion: "V1"` is set; when `"V2"` is set, manage UAP
    `AccessPolicy`/`PolicyBinding` resources with
    `iap.googleapis.com/resources.egressViaIAP`).

--------------------------------------------------------------------------------

## 6. Hybrid VPN Egress Routing (`hybrid_vpn_connectivity_egress_routing`)

*   **Terraform**: [assets/main.tf](assets/main.tf) (VPC, subnet with
    `private_ip_google_access = true`, `agw-egress-network-attachment`, Cloud
    DNS forwarding for `aws.internal.`, HA VPN).
*   **Egress Gateway**:
    [assets/agw-egress-config.yaml](assets/agw-egress-config.yaml).
*   **Agent Runtime SDK**:
    [scripts/hybrid_vpn_agent.py](scripts/hybrid_vpn_agent.py)
    (`agentplatform.Client`, `client.runtimes.create`, `gemini-3.8-flash`).

--------------------------------------------------------------------------------

## 7. Private Egress GKE Internal Load Balancer (`private_egress_gke_internal_load_balancer`)

*   Expose GKE internal MCP tool server via an Internal Load Balancer
    (`10.0.1.50`) using
    [scripts/create_gke_dns_record.sh](scripts/create_gke_dns_record.sh).
*   **TLS Warning**: By default, Agent Gateway egress trusts publicly trusted
    CAs. To connect to backends using private enterprise CAs or self-signed
    certificates, configure `tlsConfig.trustConfig` referencing a Certificate
    Manager `TrustConfig` on an `AgentConnectivityTemplate`
    (`agent_connectivity_template`) rather than inline `networkConfig`.

--------------------------------------------------------------------------------

## 8. Governance Controls: Model Armor & SGP (`governance_controls_model_armor_sgp`)

*   Use [assets/model-armor-config.yaml](assets/model-armor-config.yaml),
    [assets/sgp-policy.yaml](assets/sgp-policy.yaml), and
    [scripts/enforce_sgp_patch.sh](scripts/enforce_sgp_patch.sh)
    (`?updateMask=metadata`). Because `?updateMask=metadata` replaces the entire
    `metadata` map, fetch and preserve any other `metadata` keys (such as
    `sgpUserIntentMatching`) instead of blindly overwriting with `{}`.

--------------------------------------------------------------------------------

## 9. Multi-Agent Cloud Run Egress (`multi_agent_cloud_run_egress_routing`)

Deliver all components directly:
1.  **Egress Gateway**:
    [assets/agw-egress-config-run.yaml](assets/agw-egress-config-run.yaml)
    (`AGENT_TO_ANYWHERE`, trailing-dot `run.app.` DNS peering).
2.  **Agent Registry**:
    [scripts/register_cloud_run_services.sh](scripts/register_cloud_run_services.sh)
    (`gcloud agent-registry services create`).
3.  **IAP Policy**:
    [assets/iap-policy-multi-agent.json](assets/iap-policy-multi-agent.json).
4.  **Agent Runtime SDK**:
    [scripts/multi_agent_cloud_run.py](scripts/multi_agent_cloud_run.py)
    (`agentplatform.Client`, `client.runtimes.create`, `frameworks.AdkApp`,
    `google-cloud-agentplatform[adk]`, `google-adk[a2a,mcp]`).

--------------------------------------------------------------------------------

## 10. Advanced Model Armor Filtering (`advanced_model_armor_filtering`)

Use `filterRuleSettings` or `sdpSettings.advancedConfig` custom inspect
templates in [assets/model-armor-advanced.yaml](assets/model-armor-advanced.yaml).

--------------------------------------------------------------------------------

## 11. Known Traps & Gotchas (`known_traps_and_gotchas`)

*   **`network_attachment` is `ForceNew`**: Modifying network attachments after
    initial Terraform apply forces gateway recreation.
*   **Authz Policy Limits**: **Egress (`AGENT_TO_ANYWHERE`)** gateways allow at
    most **4 custom authorization policies** concurrently; **Ingress
    (`CLIENT_TO_AGENT`)** gateways support at most **1 `CONTENT_AUTHZ`** policy
    and do not support IAP `REQUEST_AUTHZ` extensions.
