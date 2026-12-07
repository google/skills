# APIs, IAM Roles, VPC-SC, and Observability Analytics

## Table of Contents

-   [1. Required and Optional Google Cloud APIs](#1-required-and-optional-google-cloud-apis) (lines 10–33)
-   [2. VPC Service Controls and Firewall Egress](#2-vpc-service-controls-and-firewall-egress) (lines 35–81)
-   [3. Least-Privilege IAM Roles](#3-least-privilege-iam-roles) (lines 83–166)
-   [4. Cloud Logging `_Default` Observability Analytics (Log Analytics)](#4-cloud-logging-_default-observability-analytics-log-analytics) (lines 168–193)

## 1. Required and Optional Google Cloud APIs

| API Service Name | Product Name | Requirement | Purpose |
| :--- | :--- | :--- | :--- |
| `hypercomputecluster.googleapis.com` | **Cluster Director API** | **Required** | `MachineLearningRuns`, `ProfilerTargets`, `ProfilerSessions`, `MonitoredEvents`, and daemon control plane |
| `logging.googleapis.com` | Cloud Logging API | **Required** | Workload metric ingestion and console charts |
| `storage.googleapis.com` | Cloud Storage API | **Required** | Storing and reading `.xplane.pb` profile artifacts |
| `aiplatform.googleapis.com` | Gemini platform API | Optional | AI Profile Analysis (Preview) only |
| `osconfig.googleapis.com` | OS Config API | Optional | Compute Engine OS Policy Assignment deployment only |

**Important (`agentcommunication.googleapis.com`):** Do **not** enable
`agentcommunication.googleapis.com` on your project. Enabling
`hypercomputecluster.googleapis.com` is sufficient.

Enable required APIs only after user confirmation:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud services enable \
  hypercomputecluster.googleapis.com \
  logging.googleapis.com \
  storage.googleapis.com \
  --project={project_id}
```

## 2. VPC Service Controls and Firewall Egress

If compute nodes run inside a restricted VPC or a **VPC Service Controls
(VPC-SC)** perimeter, then configure these network and perimeter rules:

1.  **Outbound HTTPS firewall / Private Google Access:** Allow outbound TCP
    port `443` from GPU/TPU nodes to:
    -   `*.agentcommunication.googleapis.com` (specifically `{region}-agentcommunication.googleapis.com:443`)
    -   `hypercomputecluster.googleapis.com`
    -   `us-central1-docker.pkg.dev` / `us-central1-apt.pkg.dev` (daemon image/package pulls)
    -   `metadata.google.internal` (link-local `169.254.169.254:80` for VM instance identity tokens)
2.  **VPC Service Controls perimeter:** Restrict only VPC-SC-supported APIs
    (`hypercomputecluster.googleapis.com`, `logging.googleapis.com`,
    `storage.googleapis.com`, and `artifactregistry.googleapis.com` as needed).
    Do **not** add `agentcommunication.googleapis.com` to the perimeter's
    restricted services list; route
    `{region}-agentcommunication.googleapis.com` over standard Private Google
    Access (`private.googleapis.com`, not `restricted.googleapis.com`) and
    inspect VPC-SC audit logs if daemon registration is denied.

### Verify Node Egress, Metadata Reachability, and VPC-SC Logs

Run these read-only probes if daemon registration fails or heartbeats stop:

```bash
# 1. On a compute node (or hostNetwork debug pod): confirm metadata.google.internal
#    reachability and https://www.googleapis.com/auth/cloud-platform scope:
curl -fsS -H "Metadata-Flavor: Google" \
  http://metadata.google.internal/computeMetadata/v1/instance/id
curl -fsS -H "Metadata-Flavor: Google" \
  http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/scopes

# 2. On a compute node: confirm TCP/TLS port 443 egress to Agent Communication Service
#    (exit 0 with any HTTP status such as 404 confirms TLS reachability; timeouts
#    or connection/TLS errors indicate firewall, proxy, or Private Google Access blocks):
curl -sS -o /dev/null -w "http_code=%{http_code} remote_ip=%{remote_ip}\n" \
  --max-time 5 "https://{region}-agentcommunication.googleapis.com"

# 3. From an operator workstation: check Cloud Audit Logs for VPC-SC denials on
#    daemon registration:
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud logging read \
  'protoPayload.metadata."@type"="type.googleapis.com/google.cloud.audit.VpcServiceControlAuditMetadata" AND protoPayload.serviceName="agentcommunication.googleapis.com"' \
  --project={project_id} \
  --limit=10 \
  --freshness=1d
```

## 3. Least-Privilege IAM Roles

Grant exact least-privilege roles to the workload Google Service Account
(`{gsa_email}`), and to the underlying **node service account** only on Slurm
compute nodes, standalone Compute Engine VMs, or GKE node pools running
`hostNetwork: true` **workload pods** (do **not** grant these write roles to a
GKE node pool SA solely for `diagon-daemon`, which needs only
`--scopes=cloud-platform` on the node):

| IAM Role | Principal | Purpose & Availability |
| :--- | :--- | :--- |
| `roles/hypercomputecluster.editor` | Operator, workload GSA (and node SA on Slurm/GCE or `hostNetwork: true` GKE workloads) | Create, list, describe runs, targets, and sessions (**publicly available default**). |
| `roles/logging.logWriter` | Workload GSA (and node SA on Slurm/GCE or `hostNetwork: true` GKE workloads) | Write ML Diagnostics workload and system metrics to Cloud Logging. |
| `roles/storage.objectUser` | Workload GSA, Cluster Director service agent (and node SA on Slurm/GCE or `hostNetwork: true` GKE workloads) | Write and read `.xplane.pb` profile artifacts in `{gcs_bucket}`. |
| `roles/storage.bucketViewer` | Workload GSA, Cluster Director service agent (and node SA on Slurm/GCE or `hostNetwork: true` GKE workloads) | Inspect target GCS bucket metadata (`storage.buckets.get`, required when XProf creates new GCS prefixes during profile save because `roles/storage.objectUser` omits it). |
| `roles/iam.workloadIdentityUser` | GKE KSA → GSA binding | Allow Kubernetes Service Accounts (`serviceAccount:{project_id}.svc.id.goog[{namespace}/{ksa}]`) to impersonate `{gsa_email}`. |
| `roles/logging.configWriter` | Project admin (one-time) | Required only for upgrading `_Default` to Observability Analytics (`logging.buckets.update`). |

**Artifact Registry pull access:** Do **not** grant a custom Artifact Registry
IAM role to pull `mldiagnostics-daemon`. Both public release repositories
(`us-central1-docker.pkg.dev/hypercomputediagon-release/daemon-docker` and
`us-central1-apt.pkg.dev/projects/hypercomputediagon-release`) are readable by
authenticated Google Cloud VMs; compute nodes need only the `cloud-platform`
OAuth access scope (`--scopes=cloud-platform`).

**Inherited IAM caveat:** `gcloud projects get-iam-policy` inspects only
direct project-level bindings. Roles inherited from an organization, folder,
basic/custom role, or bucket-level IAM policy on `{gcs_bucket}` will not appear
in project-level checks; verify effective permissions before adding duplicate
project roles:

```bash
# Preferred (evaluates inherited org/folder/project, custom/basic, and deny policies;
# requires policytroubleshooter.googleapis.com, roles/iam.securityReviewer,
# roles/iam.denyReviewer for deny policies, and roles/serviceusage.serviceUsageConsumer):
for perm in \
  hypercomputecluster.machineLearningRuns.create \
  logging.logEntries.create \
  storage.objects.create \
  storage.buckets.get; do
  CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
  gcloud policy-intelligence troubleshoot-policy iam \
    "//cloudresourcemanager.googleapis.com/projects/{project_id}" \
    --principal-email="{gsa_email}" \
    --permission="${perm}" \
    --project={project_id} \
    --format="value(overallAccessState)"
done

# For bucket-level GCS grants, check against the bucket resource directly:
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud policy-intelligence troubleshoot-policy iam \
  "//storage.googleapis.com/projects/_/buckets/{gcs_bucket}" \
  --principal-email="{gsa_email}" \
  --permission="storage.objects.create" \
  --project={project_id} \
  --format="value(overallAccessState)"

# Fallback when Policy Troubleshooter is not enabled (inspect ancestor + bucket policies):
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud projects get-ancestors-iam-policy {project_id}

CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud storage buckets get-iam-policy "gs://{gcs_bucket}"
```

*(Or inspect inherited grants in Cloud Console under **IAM & Admin > IAM** with
**Include inherited role grants** enabled.)*

Grant missing project roles after explicit user confirmation:

```bash
for role in \
  roles/hypercomputecluster.editor \
  roles/logging.logWriter \
  roles/storage.objectUser \
  roles/storage.bucketViewer; do
  CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
  gcloud projects add-iam-policy-binding {project_id} \
    --member="serviceAccount:{gsa_email}" \
    --role="${role}" \
    --condition=None
done
```

## 4. Cloud Logging `_Default` Observability Analytics (Log Analytics)

ML Diagnostics console metric charts query Cloud Logging through **Observability
Analytics** (also called *Log Analytics*, enabled with `--enable-analytics`).
When disabled on the `_Default` bucket, the ML Diagnostics console displays
`"Something went wrong in the backend"` or `"0 time series"` even when workloads
write metrics cleanly.

Warn the user about all three behaviors before running the upgrade:
1.  **Irreversible:** Upgrading `_Default` to Observability Analytics cannot be
    undone.
2.  **No extra fee:** Enabling Observability Analytics on `_Default` incurs no
    additional charge beyond standard Cloud Logging ingestion/storage (refer to
    [Cloud Observability pricing](https://cloud.google.com/stackdriver/pricing)).
3.  **No historical backfill:** Only new runs logged after enablement appear in
    analytics-backed charts.

Upgrade after explicit user confirmation:

```bash
CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="agent-skills/1.0 (skill:mldiagnostics-infra-setup)" \
gcloud logging buckets update _Default \
  --location=global \
  --enable-analytics \
  --project={project_id}
```
