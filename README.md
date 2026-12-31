# Agent Skills

[![Install via skills.sh](https://img.shields.io/badge/skills.sh-install-green)](https://skills.sh/google/skills)

This repository contains [Agent Skills](https://agentskills.io/home) for Google
products and technologies, including [Google Cloud](https://cloud.google.com).

## Installation

```bash
npx skills add google/skills
```

When prompted, select specific skills or all skills, the target agents to
configure, and the installation scope (project or global).

If `npx` is not available in your environment, install
[Node.js](https://nodejs.org/en/download), which includes `npm` and `npx`.

## Updating Skills

To update previously installed skills to the latest versions, run the following
command.

```bash
npx skills update
```

This command gives you an option to also remove obsolete skills.

## Available Skills

<!-- BEGIN SKILLS -->
- **Getting started with Google Cloud**
  - [**Authenticating and Authorizing to Google Cloud (IAM)**](./skills/cloud/google-cloud-recipe-auth)
  - [**Google Cloud Recipe: Foundation Builder**](./skills/cloud/google-cloud-recipe-foundation-builder)
  - [**Onboarding to Google Cloud**](./skills/cloud/google-cloud-recipe-onboarding)
- **Multi-product solution skills**
  - [**Google Cloud solution-architecture workflow**](./skills/cloud/google-cloud-solution-architecture)
  - [**Agent Gateway multi-agent security**](./skills/cloud/google-cloud-solution-multi-agent-security)
  - [**Agentic analytics across cloud providers and data types**](./skills/cloud/google-cloud-solution-agentic-analytics-spark-knowledge-catalog)
  - [**Borderless open data lakehouse agentic AI system**](./skills/cloud/google-cloud-solution-agentic-ai-borderless-data-lakehouse)
  - [**Build and deploy AI agents on Google Cloud**](./skills/cloud/google-cloud-solution-build-deploy-agents)
  - [**Dynamic Hybrid Search using AlloyDB**](./skills/cloud/google-cloud-solution-hybrid-search-alloydb)
  - [**Event-driven decoupling with Pub/Sub**](./skills/cloud/google-cloud-solution-event-driven-decoupling)
  - [**Google Skill Finder**](./skills/developers/finding-google-skills)
  - [**Graph machine learning (GNN) on Google Cloud**](./skills/cloud/google-cloud-solution-graph-ml)
  - [**Live bidirectional multimodal streaming agentic AI solution**](./skills/cloud/google-cloud-solution-agentic-ai-bidirectional-streaming)
  - [**Migrate AI Workloads to GKE Inference**](./skills/cloud/google-cloud-solution-guided-gke-ai-migration)
  - [**RAG for enterprise search using GKE and AlloyDB**](./skills/cloud/google-cloud-solution-rag-enterprise-search-gke-sqldb)
  - [**Secure n-tier serverless web application with strict private application tiers**](./skills/cloud/google-cloud-solution-n-tier-serverless-web-app)
  - [**Telco Network Digital Twin Data Readiness**](./skills/cloud/google-cloud-solution-telco-dtwin-readiness)
- **AI/ML**
  - [**Agent Access Audit**](./skills/cloud/agent-platform-access-audit)
  - [**Agent Platform Alert Configuration**](./skills/cloud/agent-platform-alert-configuration)
  - [**Agent Platform Autorater Customization**](./skills/cloud/agent-platform-autorater-customization)
  - [**Agent Platform Endpoint Management**](./skills/cloud/agent-platform-endpoint-management)
  - [**Agent Platform Eval Flywheel Skill**](./skills/cloud/agent-platform-eval-flywheel)
  - [**Agent Platform GenAI Inference Skill**](./skills/cloud/agent-platform-inference)
  - [**Agent Platform Model Garden Deploy Skill**](./skills/cloud/agent-platform-deploy)
  - [**Agent Platform Model Registry Management**](./skills/cloud/agent-platform-model-registry)
  - [**Agent Platform Model Tuning**](./skills/cloud/agent-platform-tuning)
  - [**Agent Platform Prompt Management**](./skills/cloud/agent-platform-prompt-management)
  - [**Agent Platform RAG Engine Management**](./skills/cloud/agent-platform-rag-engine-management)
  - [**Agent Platform Troubleshooting**](./skills/cloud/agent-platform-troubleshooting)
  - [**Agent Platform Tuning Management**](./skills/cloud/agent-platform-tuning-management)
  - [**Analyze Google Cloud ML Diagnostics Runs**](./skills/cloud/mldiagnostics-run-analysis)
  - [**API Gateway Remote MCP Server (Public Preview)**](./skills/cloud/api-gateway-mcp-server)
  - [**Apigee as an Agent Gateway Service Extension**](./skills/cloud/apigee-agent-gateway-governance)
  - [**BigQuery AI & ML**](./skills/cloud/bigquery-ai-ml)
  - [**Capture Live Google Cloud ML Diagnostics Profiles**](./skills/cloud/mldiagnostics-profile-capture)
  - [**Discover Google Cloud ML Diagnostics Runs**](./skills/cloud/mldiagnostics-mlrun-discovery)
  - [**Gemini API in Gemini platform**](./skills/cloud/gemini-api)
  - [**Gemini Enterprise Agent Platform - Managed Agents API Skill**](./skills/cloud/gemini-agents-api)
  - [**Gemini Interactions API Skill**](./skills/cloud/gemini-interactions-api)
  - [**Gemini platform Architecture and Engineering Guide**](./skills/cloud/agent-platform-architecture)
  - [**Genkit Dart**](./skills/cloud/developing-genkit-dart)
  - [**Genkit Go**](./skills/cloud/developing-genkit-go)
  - [**Genkit JS**](./skills/cloud/developing-genkit-js)
  - [**Genkit Python**](./skills/cloud/developing-genkit-python)
  - [**Google Cloud Agent Registry**](./skills/cloud/agent-platform-agent-registry)
  - [**Graph Neural Networks with Graph Flow (dgf)**](./skills/cloud/graph-flow-gnn)
  - [**Import Bring-Your-Own (BYO) Profiles into Google Cloud ML Diagnostics**](./skills/cloud/mldiagnostics-byo-profile)
  - [**LiteRT on Google Tensor: compile, benchmark, package for apps**](./skills/platform-devices/litert-google-tensor)
  - [**LiveAPI Service Skill**](./skills/cloud/gemini-live-api)
  - [**Migrating from Gemini API in AI Studio to Agent Platform**](./skills/cloud/agent-platform-migrate-from-ai-studio)
  - [**Pathways on Cloud Workload Debugging Skill**](./skills/cloud/pathways-workload)
  - [**Semantic Governance with agents-cli**](./skills/cloud/agent-platform-semantic-governance)
  - [**Set Up Google Cloud ML Diagnostics Infrastructure**](./skills/cloud/mldiagnostics-infra-setup)
  - [**Skill Registry**](./skills/cloud/agent-platform-skill-registry)
- **Infrastructure**
  - [**Cloud Network Insights**](./skills/cloud/cloud-network-insights)
  - [**Cloud Storage Basics**](./skills/cloud/google-cloud-storage-basics)
  - [**Cloud Storage Bucket Architect**](./skills/cloud/google-cloud-storage-bucket-architect)
  - [**Cloud Storage Diagnostic**](./skills/cloud/google-cloud-storage-diagnostic)
  - [**Cloud Storage FUSE**](./skills/cloud/google-cloud-storage-fuse)
  - [**Compute Engine Future Reservations & Calendar-Mode Feasibility**](./skills/cloud/compute-future-reservations)
  - [**Compute Engine Managed Instance Group (MIG) Autoscaling Troubleshooting**](./skills/cloud/compute-mig-autoscaling-troubleshooting)
  - [**Compute Engine Managed Instance Group (MIG) Health Check Troubleshooting**](./skills/cloud/compute-mig-healthcheck-troubleshooting)
  - [**Compute Engine On-Demand Reservations**](./skills/cloud/compute-on-demand-reservations)
  - [**Compute Engine Resource Availability and Stockout Troubleshooting**](./skills/cloud/compute-resource-availability-troubleshooting)
  - [**Compute Engine Spot Capacity Advice**](./skills/cloud/compute-spot-capacity-advice)
  - [**Compute Engine VM Creation**](./skills/cloud/compute-vm-creation)
  - [**Compute Engine VM Host Events & Infrastructure Crash Troubleshooting**](./skills/cloud/compute-host-events-troubleshooting)
  - [**Compute Engine VM log troubleshooting and observability**](./skills/cloud/compute-log-troubleshooting)
  - [**Designing and Deploying GCP Infrastructure with Application Design Center**](./skills/cloud/application-design-center-design-deploy)
  - [**Filestore Auditing Skill**](./skills/cloud/google-cloud-filestore-auditing)
  - [**Filestore Autoscale**](./skills/cloud/google-cloud-filestore-autoscale)
  - [**Filestore Log-Based Troubleshooting**](./skills/cloud/google-cloud-filestore-log-troubleshooting)
  - [**Filestore NFS File Browser**](./skills/cloud/google-cloud-filestore-nfs-browser)
  - [**GKE AI/ML Inference**](./skills/cloud/gke-inference)
  - [**GKE Alert Configuration**](./skills/cloud/gke-alert-configuration)
  - [**GKE App Onboarding**](./skills/cloud/gke-app-onboarding)
  - [**GKE Backup & Disaster Recovery**](./skills/cloud/gke-backup-dr)
  - [**GKE Basics & Critical Gotchas**](./skills/cloud/gke-basics)
  - [**GKE Batch & HPC Workloads**](./skills/cloud/gke-batch-hpc)
  - [**GKE Cluster Autoscaler**](./skills/cloud/gke-cluster-autoscaler)
  - [**GKE Cluster Creation**](./skills/cloud/gke-cluster-creation)
  - [**GKE ComputeClasses**](./skills/cloud/gke-compute-classes)
  - [**GKE Golden Base Image Discovery Expert**](./skills/cloud/gke-custom-golden-image-discovery)
  - [**GKE Golden Path Configuration**](./skills/cloud/gke-golden-path)
  - [**GKE JobSet Interruption Troubleshooting**](./skills/cloud/gke-ai-troubleshooting-jobset-interruption)
  - [**GKE Kueue troubleshooting**](./skills/cloud/gke-kueue-troubleshooting)
  - [**GKE Manifest Generation Skill**](./skills/cloud/gke-manifest-generation)
  - [**GKE Multi-Tenancy**](./skills/cloud/gke-multitenancy)
  - [**GKE Networking**](./skills/cloud/gke-networking)
  - [**GKE Node NotReady Troubleshooting Skill**](./skills/cloud/gke-node-notready)
  - [**GKE Productionize Skill**](./skills/cloud/gke-productionize)
  - [**GKE Reliability**](./skills/cloud/gke-reliability)
  - [**GKE Service Networking Skill**](./skills/cloud/gke-service-networking)
  - [**GKE StatefulSet without readiness probes**](./skills/cloud/gke-statefulset-without-probes)
  - [**GKE Storage**](./skills/cloud/gke-storage)
  - [**GKE Storage Troubleshooting Skill**](./skills/cloud/gke-storage-troubleshooting)
  - [**GKE TPU Dynamic Slices Monitoring & Management**](./skills/cloud/gke-ai-troubleshooting-tpu-dynamic-slices-monitoring)
  - [**GKE TPU Metrics Monitoring Guide**](./skills/cloud/gke-ai-troubleshooting-tpu-metrics-monitoring)
  - [**GKE unprotected StatefulSet skill**](./skills/cloud/gke-unprotected-statefulset)
  - [**GKE Upgrades & Maintenance**](./skills/cloud/gke-upgrades)
  - [**GKE Workload Scaling**](./skills/cloud/gke-workload-scaling)
  - [**GKE Workload Scaling Troubleshooting Skill**](./skills/cloud/gke-workload-scaling-troubleshooting)
  - [**GKE Workload Troubleshooting Skill**](./skills/cloud/gke-workload-troubleshooting)
  - [**Google Cloud global external Application Load Balancer Configuration Skill**](./skills/cloud/google-cloud-global-frontend-configuration)
  - [**Google Cloud Networking Observability Expert**](./skills/cloud/google-cloud-networking-observability)
  - [**Handle Disruption on GPUs and TPUs Troubleshooting**](./skills/cloud/gke-ai-troubleshooting-handle-disruption-gpu-tpu)
  - [**TPU Connection Failure and VBAR OOM Troubleshooting**](./skills/cloud/gke-ai-troubleshooting-tpu-vbar-oom)
  - [**Triage GKE capacity constraints for a Pending workload**](./skills/cloud/gke-capacity-triage)
  - [**Troubleshoot GKE TPU multi-slice hangs with the MXLA Hang Analyzer**](./skills/cloud/gke-ai-troubleshooting-tpu-mxla-hang)
  - [**Troubleshoot GKE TPU performance degradation with ML Diagnostics Workload Monitoring**](./skills/cloud/gke-ai-troubleshooting-tpu-performance-degradation)
  - [**Troubleshoot GKE TPU reservation stockouts caused by leaked node pool capacity**](./skills/cloud/gke-ai-troubleshooting-tpu-reservation-stockout)
  - [**Troubleshoot GKE TPU slice creation blocked by an unstable MIG**](./skills/cloud/gke-ai-troubleshooting-tpu-slice-mig-stuck-updating)
  - [**Troubleshoot GKE TPU VMs stuck in Compute Engine repair (`REPAIRING`)**](./skills/cloud/gke-ai-troubleshooting-tpu-vm-repair-stuck)
  - [**Troubleshoot TPU slice creation failures caused by partition overlap**](./skills/cloud/gke-ai-troubleshooting-tpu-partition-overlap)
  - [**Troubleshoot unresponsive GKE TPU and GPU nodes (`NodeStatusUnknown`)**](./skills/cloud/gke-ai-troubleshooting-node-unresponsive-timeout)
- **Databases and analytics**
  - [**AlloyDB Basics**](./skills/cloud/alloydb-basics)
  - [**BigFrames (BigQuery DataFrame) basics**](./skills/cloud/bigquery-bigframes)
  - [**BigQuery Asset Impact Analysis**](./skills/cloud/datalineage-bigquery-asset-impact-analysis)
  - [**BigQuery Basics**](./skills/cloud/bigquery-basics)
  - [**BigQuery Migration Data Exporter**](./skills/cloud/bigquery-migration-data-exporter)
  - [**BigQuery Migration Data Loader**](./skills/cloud/bigquery-migration-data-loader)
  - [**BigQuery Migration Metadata Extraction**](./skills/cloud/bigquery-migration-metadata-extractor)
  - [**BigQuery Migration Service SQL Translator**](./skills/cloud/bigquery-migration-sql-translator)
  - [**BigQuery Migration Validator**](./skills/cloud/bigquery-migration-validator)
  - [**BigQuery Observability**](./skills/cloud/bigquery-observability)
  - [**BigQuery Optimization Workflow**](./skills/cloud/bigquery-optimization)
  - [**BigQuery Search**](./skills/cloud/bigquery-search)
  - [**BigQuery Troubleshooting**](./skills/cloud/bigquery-troubleshooting)
  - [**BigQuery User-Defined Functions (UDFs)**](./skills/cloud/bigquery-udfs)
  - [**Bigtable Basics**](./skills/cloud/bigtable-basics)
  - [**Cloud SQL Basics**](./skills/cloud/cloud-sql-basics)
  - [**Data Lineage Summary**](./skills/cloud/datalineage-summary)
  - [**dbt Snowflake to BigQuery Translator**](./skills/cloud/dbt-sf-to-bq-translator)
  - [**Earth Engine Basics**](./skills/cloud/earth-engine-basics)
  - [**GCP Managed Airflow DAG Authoring Guide**](./skills/cloud/managed-airflow-dag-authoring)
  - [**Google Cloud Database Onboarding Skill**](./skills/cloud/cloud-databases-onboarding)
  - [**Managed Service for Apache Airflow (formerly Cloud Composer) DAG troubleshooting guide**](./skills/cloud/managed-airflow-dag-troubleshooting)
  - [**Managed Service for Apache Airflow (formerly Cloud Composer) Migration Guide**](./skills/cloud/managed-airflow-migrations)
  - [**Managed Service for Apache Airflow (formerly Cloud Composer) recommendations**](./skills/cloud/managed-airflow-recommendations)
  - [**Spanner Basics**](./skills/cloud/spanner-basics)
  - [**Spanner Graph Query Tuning Best Practices**](./skills/cloud/spanner-graph-query-tuning)
  - [**Spanner Graph Schema Design & Topology Best Practices**](./skills/cloud/spanner-graph-schema-best-practices)
  - [**Spanner Relational-to-Property-Graph Schema Conversion**](./skills/cloud/spanner-relational-to-graph)
- **Developer tools**
  - [**Artifact Registry Troubleshooting**](./skills/cloud/artifact-registry-troubleshooting)
  - [**Cloud Build Basics**](./skills/cloud/cloud-build-basics)
  - [**Cloud Deploy Pipelines**](./skills/cloud/google-cicd-release-orchestration)
  - [**Developer Device Platform Device Run**](./skills/cloud/developer-device-platform-device-run)
  - [**Developer Device Platform Device Streaming**](./skills/cloud/developer-device-platform-device-streaming)
  - [**gcloud CLI Skill for AI Agents**](./skills/cloud/gcloud)
  - [**Gerrit Code Review**](./skills/developers/gerrit-code-review)
  - [**Google Agents CLI Onboarding**](./skills/cloud/google-agents-cli-onboarding)
  - [**Google Cloud CI/CD Deployment**](./skills/cloud/google-cicd-deploy)
  - [**Google Cloud CI/CD Pipeline Design**](./skills/cloud/google-cicd-pipeline-design)
  - [**Google Cloud operator**](./skills/cloud/cloud-operator)
  - [**Google Cloud Release Radar**](./skills/cloud/google-cloud-release-radar)
  - [**Google Developer Knowledge**](./skills/developers/retrieving-developer-knowledge)
  - [**Set up Google Cloud operator for an organization**](./skills/cloud/cloud-operator-admin-setup)
  - [**Set up the operator agent**](./skills/cloud/cloud-operator-setup)
  - [**Share existing Google Cloud context with the operator agent**](./skills/cloud/cloud-operator-share-context)
  - [**Terraform GCP Skill**](./skills/cloud/google-cicd-terraform)
- **Application development**
  - [**API Gateway OpenAPI Spec Authoring**](./skills/cloud/api-gateway-openapi-spec-authoring)
  - [**Application Integration Authoring**](./skills/cloud/application-integration-authoring)
  - [**Application Integration Basics**](./skills/cloud/application-integration-basics)
  - [**Application Integration Troubleshooting**](./skills/cloud/application-integration-troubleshooting)
  - [**Integration Connectors Network Troubleshooting**](./skills/cloud/integration-connectors-network-troubleshooting)
  - [**Integration Connectors Troubleshooting**](./skills/cloud/integration-connectors-troubleshooting)
  - [**Migrate Legacy Codebases to Safe Rust**](./skills/developers/migrate-to-rust)
- **Management tools**
  - [**Cloud Logging Finops**](./skills/cloud/cloud-logging-finops)
  - [**Cloud Monitoring Chart Generation Skill (`cloud-monitoring-chart-generation`)**](./skills/cloud/cloud-monitoring-chart-generation)
  - [**Cloud Monitoring ListTimeSeries Request Generator**](./skills/cloud/cloud-monitoring-list-time-series-request)
  - [**Cloud Monitoring Metric Anomaly Detection**](./skills/cloud/cloud-monitoring-metric-anomaly)
  - [**Cloud Monitoring Notification Channels Configuration**](./skills/cloud/cloud-monitoring-notification-channels-configuration)
  - [**Cloud Monitoring PromQL Generator**](./skills/cloud/cloud-monitoring-promql-query)
  - [**Cloud Trace Querying Skill (`cloud-trace-querying`)**](./skills/cloud/cloud-trace-querying)
  - [**Configure Cloud Monitoring Alerts**](./skills/cloud/cloud-monitoring-alert-configuration)
  - [**Configuring Cloud Logging**](./skills/cloud/cloud-logging-configuration-basics)
  - [**Configuring Cross-Project Logging**](./skills/cloud/cloud-logging-cross-project-configuration)
  - [**Generate Logging Query Language queries**](./skills/cloud/cloud-logging-query-generation)
  - [**GKE Cost Analysis**](./skills/cloud/gke-cost-analysis)
  - [**GKE Cost Optimization**](./skills/cloud/gke-cost-optimization)
  - [**GKE Observability**](./skills/cloud/gke-observability)
  - [**Metric Selection (Service Query & Local Keyword Filtering)**](./skills/cloud/cloud-monitoring-metric-selection)
  - [**Personalized Service Health incident correlation**](./skills/cloud/servicehealth-incident-correlation)
  - [**SLO Alert Configuration Setup Wizard**](./skills/cloud/google-cloud-slo-alert-configuration)
  - [**Workload Manager Basics**](./skills/cloud/workload-manager-basics)
- **Well-Architected Framework**
  - [**Google Cloud Well-Architected Framework skill for the Cost Optimization pillar**](./skills/cloud/google-cloud-waf-cost-optimization)
  - [**Google Cloud Well-Architected Framework skill for the Operational Excellence pillar**](./skills/cloud/google-cloud-waf-operational-excellence)
  - [**Google Cloud Well-Architected Framework skill for the Performance Optimization pillar**](./skills/cloud/google-cloud-waf-performance-optimization)
  - [**Google Cloud Well-Architected Framework skill for the Reliability pillar**](./skills/cloud/google-cloud-waf-reliability)
  - [**Google Cloud Well-Architected Framework skill for the Security, Privacy, and Compliance pillar**](./skills/cloud/google-cloud-waf-security)
  - [**Google Cloud Well-Architected Framework skill for the Sustainability pillar**](./skills/cloud/google-cloud-waf-sustainability)
- **Security and identity**
  - [**API Gateway Backend Security and Rate Limiting**](./skills/cloud/api-gateway-backend-security-and-rate-limiting)
  - [**Assured Workloads Violation Assessor**](./skills/cloud/assuredworkloads-violation-assessor)
  - [**Assured Workloads violation remediation**](./skills/cloud/assuredworkloads-violation-remediation)
  - [**Cloud Armor OWASP Rule Upgrader (CRS 3.0/3.3 -> 4.22)**](./skills/cloud/cloud-armor-crs-rule-upgrader)
  - [**Compliance Environment Assessor Skill**](./skills/cloud/assuredworkloads-environment-assessor)
  - [**Custom Resource Authoring & Synthesis Skill (`assuredworkloads-frameworks-author`)**](./skills/cloud/assuredworkloads-frameworks-author)
  - [**Data Boundary Framework Navigator (`assuredworkloads-frameworks-navigator`)**](./skills/cloud/assuredworkloads-frameworks-navigator)
  - [**DPoP Adoption & Identity Security Architecture**](./skills/identity/dpop-adoption)
  - [**GKE Platform Security**](./skills/cloud/gke-platform-security)
  - [**GKE Workload Identity Federation Troubleshooting Skill**](./skills/cloud/gke-workload-identity)
  - [**GKE Workload Security**](./skills/cloud/gke-workload-security)
  - [**Google Cloud Assured Workloads Basics (V1 GA)**](./skills/cloud/assured-workloads-basics)
  - [**Google Cloud Security Command Center Remediation**](./skills/cloud/google-cloud-scc-remediation)
  - [**Google SecOps Case Management Skill for AI Agents**](./skills/cloud/secops-cases)
  - [**Google SecOps Detection Engineering Skill**](./skills/cloud/secops-detection-engineering)
  - [**Google SecOps Incident & Entity Investigation Skill**](./skills/cloud/secops-investigate)
  - [**Google SecOps Logging Best Practices**](./skills/cloud/secops-logging-best-practices)
  - [**Google SecOps Security Alert Triage Specialist**](./skills/cloud/secops-triage)
  - [**Google SecOps SIEM Data Architecture**](./skills/cloud/secops-siem-data-architecture)
  - [**Google SecOps Threat Hunting Skill**](./skills/cloud/secops-hunt)
  - [**IAM Access Troubleshooter & Remediation Orchestrator on Google Cloud**](./skills/cloud/iam-helper-for-troubleshooting)
  - [**IAM Helper for Code Aware Access**](./skills/cloud/iam-helper-for-code-aware-access)
  - [**IAM Helper for Policy Management**](./skills/cloud/iam-helper-for-policy-management)
  - [**IAM Policy Simulator (v1 Allow)**](./skills/cloud/iam-helper-for-policy-simulator)
  - [**IAP troubleshooting for Gemini Enterprise Agent Platform**](./skills/cloud/iap-agent-platform-troubleshooting)
  - [**Privileged Access Manager (PAM)**](./skills/cloud/iam-helper-for-privileged-access-management)
  - [**SecOps Detection Coverage Skill**](./skills/cloud/detection-engineering-coverage-evaluation)
  - [**Security Command Center Query Skill on Google Cloud**](./skills/cloud/google-cloud-scc-query)
  - [**Sign In With Google (SiwG) Integration & Security Architecture**](./skills/identity/sign-in-with-google-web)
- **Web and app hosting**
  - [**API Gateway Troubleshooting**](./skills/cloud/api-gateway-troubleshooting)
  - [**Cloud Run Alert Configuration**](./skills/cloud/cloud-run-alert-configuration)
  - [**Cloud Run Basics**](./skills/cloud/cloud-run-basics)
  - [**Firebase Basics**](./skills/cloud/firebase-basics)
- **Advertising**
  - [**AI Migration Agent Instructions for the Google Mobile Ads SDK**](./skills/ads/google-mobile-ads-android-migrate-to-next-gen)
  - [**Data Manager API Audience Ingestion**](./skills/ads/data-manager-api-audience-ingestion)
  - [**Data Manager API Event Ingestion**](./skills/ads/data-manager-api-event-ingestion)
  - [**Data Manager API Setup**](./skills/ads/data-manager-api-setup)
  - [**Data Manager API Troubleshooting**](./skills/ads/data-manager-api-troubleshooting)
  - [**Google Ads API Account Performance Diagnostics Skill**](./skills/ads/google-ads-api-account-diagnostics)
  - [**Google Ads API MCP Server Installation**](./skills/ads/google-ads-api-mcp-setup)
  - [**Google Ads API Quickstart**](./skills/ads/google-ads-api-quickstart)
  - [**Google Ads iOS App Promotion Developer**](./skills/ads/google-ads-ios-app-promotion-developer)
  - [**Google Mobile Ads SDK - Banner Ads**](./skills/ads/google-mobile-ads-banner)
  - [**Google Mobile Ads SDK - Install**](./skills/ads/google-mobile-ads-get-started)
  - [**Google Mobile Ads SDK - Interstitial Ads**](./skills/ads/google-mobile-ads-interstitial)
  - [**Google Mobile Ads SDK - Rewarded Ads**](./skills/ads/google-mobile-ads-rewarded)
  - [**IMA DAI SDK**](./skills/ads/ima-dai-sdk)
  - [**IMA SDK client-side**](./skills/ads/ima-sdk-client-side)
  - [**Migrate Google Publisher Tag configuration to setConfig and getConfig**](./skills/ads/google-publisher-tag-migrate-to-setconfig)
  - [**Validate Google Mobile Ads SDK Integration**](./skills/ads/google-mobile-ads-validate)
- **Others**
  - [**Getting Started with Google Analytics Admin API**](./skills/analytics/google-analytics-admin-api-basics)
  - [**Getting Started with Google Analytics Data API**](./skills/analytics/google-analytics-data-api-basics)
<!-- END SKILLS -->

## Additional Google skills

-   [**Advanced Google Cloud Storage Skills**](https://github.com/gemini-cli-extensions/google-cloud-storage)
-   [**Agent Development Kit (ADK) Skills**](https://github.com/google/agents-cli)
-   [**Android Skills**](https://github.com/android/skills)
-   [**Dart Skills**](https://github.com/dart-lang/skills)
-   [**Firestore Skills**](https://github.com/firebase/agent-skills/tree/main/skills/firebase-firestore)
-   [**Flutter Skills**](https://github.com/flutter/skills)
-   [**Google Maps Platform Skills**](https://github.com/googlemaps/agent-skills)

## Plugins

This repo also bundles Google product plugins (Skills + MCP servers) for agent harnesses.

| Agent harness | Install |
| :--- | :--- |
| **Claude Code** | `claude plugin marketplace add google/skills`, then `claude plugin install <plugin>@google-plugins` |
| **Codex** | `codex plugin marketplace add google/skills`, then install from the `/plugins` browser |
| **Antigravity CLI** | `agy plugin install https://github.com/google/skills/<plugin-path>` |

## Support

If you need help or encounter issues with these skills, search for existing
issues or open a new one in the
[GitHub Issue Tracker](https://github.com/google/skills/issues).

## Contributing

We welcome contributions to improve our skills. You can help by:

*   [Reporting bugs or inaccuracies](https://github.com/google/skills/issues) in
    the skill Markdown files.
*   Suggesting new skills to add to this repository (for example, Google
    technologies or recipes) by filing a feature request.

## License

You are free to copy, modify, and distribute these skills under the terms of the
Apache 2.0 license. See the `LICENSE` file for details.
