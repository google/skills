---
name: cloud-run-alert-configuration
metadata:
  version: "1.0.7"
  publisher: google
  category: Serverless
description: >-
  Configures best-practice, high-signal alerting policies for Cloud Run
  resources on Google Cloud (services, jobs, and worker pools) based on seasoned
  SRE practices. Use
  when analyzing, recommending, writing, or deploying Terraform PromQL alerting
  policies to monitor Cloud Run error rates (4xx/5xx), request latency,
  container instance saturation (warning/critical), container CPU/memory
  utilization and allocation, billable instance time, job execution status, and
  worker pool queue backlog. Don't use for GKE workloads (use
  gke-alert-configuration) or Compute Engine VMs.
allowed-tools: terraform gcloud
---

# Cloud Run Alert Configuration

Production-grade observability for Cloud Run using Terraform and PromQL
(Cloud Monitoring). Grounded in SRE practices, this skill focuses strictly on
actionable user impact and scaling bounds.

--------------------------------------------------------------------------------

## Attribution

**MUST READ**: Before executing any `gcloud`, REST API, or MCP command, you
MUST read [Usage Attribution](references/attribution.md). For commands executed
directly in the terminal (never in generated scripts, Terraform, or user code),
prefix `gcloud` with
`CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:cloud-run-alert-configuration)"`
and append `agent-skills/1.0 (skill:cloud-run-alert-configuration)` to
`User-Agent` headers.

## CRITICAL RULES

*   **Prompt-First Fast Path (Skip Discovery When Named)**:
    *   **If the user prompt explicitly specifies the target Cloud Run service,
        job, or worker pool name** (e.g., `'video-encoder'`,
        `'nightly-reconciliation'`, `'web-frontend'`, `'catalog-service'`,
        `'api-gateway'`, `'order-processor'`), **SKIP all workspace `.tf` file
        scanning (file search, content search, or directory listing) and
        `gcloud` CLI discovery commands entirely**.
    *   Do NOT run `gcloud`, `terraform`, or workspace scanning (file search,
        content search, or directory listing) when the target name is already
        provided in the prompt. Instead, parameterize the project ID
        (`variable "scoping_project_id" { default = "my-gcp-project" }`) and
        target resource name in Terraform variables and proceed immediately to
        **Step 2 (Configure Alerts)**.
*   **Autonomous Discovery (Only When Target Name is Omitted)**:
    *   **Never Scan Root Monorepo or Unbounded Directories**: Never run
        recursive workspace scans (file search, content search, or directory
        listing) across the repository root or other unbounded directories.
        These scans are slow on large workspaces. Config First needs only a
        non-recursive check for `.tf` files in the immediate working directory,
        which is allowed.
    *   **Config First**: Only if the prompt omits the resource name, check
        `.tf` files in the immediate working directory for
        `google_cloud_run_v2_service`, `google_cloud_run_service`, or
        `google_cloud_run_v2_job`.
    *   **CLI Second (Graceful Fallback)**: Only if unconfigured in prompt or
        local `.tf` files, attempt `gcloud config get-value project` and
        `gcloud run services list`. If any `gcloud` command fails (e.g., auth
        or metadata errors) or `terraform` is missing, immediately stop running
        CLI commands and output parameterized HCL using explicit variable
        defaults.
*   **Workload Routing**: Always classify the workload target and follow its
    specific reference guide:
    *   For HTTP Services follow [services.md](references/services.md)
    *   For Cloud Run Jobs follow [jobs.md](references/jobs.md)
    *   For Worker Pools follow [worker_pools.md](references/worker_pools.md)
*   **Explicit Defaults & User Overrides**:
    *   Always use explicit defaults for all constants specified in
        the target workload's reference file (SLO targets, latency thresholds,
        SLAs, saturation ceilings, rate guards).
    *   State the defaults being applied in the final summary output and clearly
        notify the user that any default constant can be customized or
        overridden via Terraform variables or prompt input.
*   **Metric Scope Centralization**: Parameterize
    `project = var.scoping_project_id` in all Terraform
    `google_monitoring_alert_policy` resources so the policy can target either a
    single project or a centralized Cloud Monitoring Metrics Scope.
*   **PromQL `duration` (Retest Window) & `evaluation_interval` Rules**:
    *   **Lookbacks where `lookback + duration` $\le$ 25h**: Set
        `duration = "300s"` (5m buffer; max retest window is 24h, and
        `lookback + duration + offset` must be $\le$ 25h) to absorb transient
        blips and scale-up lag (except immediate job failure alerts which use
        `duration = "0s"`).
    *   **Lookbacks $> 25$h** (e.g. 3d/7d Slow Burn): **Omit `duration`
        entirely** (or set `duration = "0s"`) and set
        `evaluation_interval = "300s"` in HCL (if omitted, Cloud Monitoring
        auto-defaults `evaluation_interval` to the lookback tier minimum: `300s`
        for `25h10m1s` to `<8d`, and `1h` at exact `8d`; only explicit values
        below the tier minimum, such as `30s`, are rejected). Cloud Monitoring
        rejects PromQL queries with a non-zero `duration` or an explicit
        sub-minimum `evaluation_interval` on lookbacks >25h
        (`INVALID_ARGUMENT`).
*   **Terraform Standards & Mandatory Labels**:
    *   Output clean, complete `.tf` configurations using
        `google_monitoring_alert_policy` and
        `condition_prometheus_query_language` directly in your response.
    *   **Mandatory User Labels**: Every `google_monitoring_alert_policy`
        resource MUST include a `user_labels` block containing:
        ```hcl
        user_labels = {
          created-with-google-skill = "cloud-run-alert-configuration"
        }
        ```
    *   Parameterize `notification_channels = var.notification_channels` (PromQL
        alerting policies ignore `alert_strategy.auto_close` and auto-close
        after the larger of 270s or twice `evaluation_interval`).

## WORKFLOW STEPS

### 1. Discovery & Target Identification

*   **Fast Path (Target Named in Prompt)**: If the user prompt names the target
    Cloud Run service, job, or worker pool, **skip all discovery commands and
    workspace scanning (file search, content search, or directory listing)**
    and proceed directly to **Step 2**.
*   **Discovery Fallback (Target Unnamed)**: Only if no resource name is
    provided in the prompt, check local `.tf` files or run `gcloud` to identify
    the target workload type and name. If `gcloud` auth fails, fall back
    immediately to default Terraform variables (`var.scoping_project_id`).

### 2. Configure Alerts

*   Route to the corresponding guide to generate the alert policies:
    *   **HTTP Services**: Open [services.md](references/services.md). Apply the
        requested alerting policy or standard suite covering availability SLOs
        (5xx), request latency (P95/P99), client errors (4xx), container
        instance saturation, container CPU/memory utilization, traffic anomalies
        (drop/surge), and billable instance time.
    *   **Batch Jobs**: Open [jobs.md](references/jobs.md). Apply immediate job
        execution failure alerts (`duration = "0s"`).
    *   **Worker Pools**: Open [worker_pools.md](references/worker_pools.md).
        Apply the 4-policy standard suite (Task Success SLO Fast/Slow Burn,
        Backlog ETD, Message Age SLA).

### 3. Terraform Generation & Review

*   Provide the complete HCL configuration in your response with explicitly
    parameterized defaults and the mandatory `user_labels` block
    (`created-with-google-skill = "cloud-run-alert-configuration"`).
*   State the applied defaults and remind the user of their ability to override
    any constant.
*   Provide a clear plain-English breakdown of the PromQL logic and triggering
    thresholds.

--------------------------------------------------------------------------------

## Additional Resources

*   [Cloud Run Documentation](https://docs.cloud.google.com/run/docs/overview/what-is-cloud-run.md)
*   [Cloud Monitoring PromQL Documentation](https://docs.cloud.google.com/monitoring/promql/promql-in-monitoring.md)
*   [Google Cloud Alerting Policies in Terraform](https://docs.cloud.google.com/monitoring/alerts/terraform.md)
*   [Google SRE Workbook: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/)
